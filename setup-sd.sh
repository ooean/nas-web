#!/bin/bash
# One-time: wipe the microSD card in the Pi's slot and set it up as the "SD Card"
# NAS share (ext4, mounted at /srv/sd, Samba share [sd]).   Run:  sudo bash setup-sd.sh
set -euo pipefail
DEV=/dev/mmcblk0
MNT=/srv/sd
SMB_CONF=/etc/samba/smb.conf
[ "$(id -u)" = 0 ] || { echo "Run with sudo."; exit 1; }
APP_USER="${NAS_USER:-${SUDO_USER:-}}"
[ -n "$APP_USER" ] && [ "$APP_USER" != root ] || { echo "Run with sudo from your normal user (or set NAS_USER=<user>)."; exit 1; }

# --- make sure this really is the SD card and not the system disk
[ -b "$DEV" ] || { echo "$DEV not found. Is the card in?"; exit 1; }
[ "$(lsblk -dno TRAN "$DEV")" = mmc ] || { echo "$DEV is not an SD card. Stopping."; exit 1; }
if lsblk -nro MOUNTPOINTS "$DEV" | grep -qxE '/|/boot.*'; then echo "$DEV holds the system. Stopping."; exit 1; fi
size=$(lsblk -dbno SIZE "$DEV")
echo "This ERASES everything on $DEV ($(lsblk -dno SIZE "$DEV"), $(lsblk -dno MODEL,SERIAL "$DEV" | xargs)):"
lsblk -o NAME,SIZE,FSTYPE,LABEL,MOUNTPOINTS "$DEV"
read -r -p "Type ERASE to continue: " ok
[ "$ok" = ERASE ] || { echo "Cancelled."; exit 1; }

echo "==> Unmounting"
for p in $(lsblk -nro NAME "$DEV" | tail -n +2); do umount "/dev/$p" 2>/dev/null || true; done
rmdir /mnt/sd 2>/dev/null || true

echo "==> Wiping and partitioning"
wipefs -a -q "$DEV"
parted -s "$DEV" mklabel gpt mkpart sdcard ext4 1MiB 100%
partprobe "$DEV"; udevadm settle
PART=${DEV}p1
echo "==> Formatting ext4"
mkfs.ext4 -q -F -L sdcard -m 0 "$PART"
udevadm trigger --settle "$PART" 2>/dev/null || udevadm settle
# read the new ID from the card itself (lsblk can still report the previous format's)
UUID=$(blkid -p -s UUID -o value "$PART")
[ -n "$UUID" ] || { echo "Couldn't read the new filesystem's UUID."; exit 1; }

echo "==> Mounting at $MNT"
mkdir -p "$MNT"
# the empty mount point can't be written to, so nothing lands on the NVMe
# if the card is ever missing at boot
mountpoint -q "$MNT" || chattr +i "$MNT"
sed -i "\#[[:space:]]$MNT[[:space:]]#d" /etc/fstab
echo "UUID=$UUID $MNT ext4 noatime,nofail,x-systemd.device-timeout=10s,nosuid,nodev,x-systemd.device-bound=yes,x-systemd.wanted-by=dev-mmcblk0p1.device 0 2" >> /etc/fstab
mkdir -p /etc/systemd/system/srv-sd.mount.d
printf '[Mount]\nLazyUnmount=yes\n' > /etc/systemd/system/srv-sd.mount.d/nas-web.conf
systemctl daemon-reload
mount "$MNT"
sleep 1
mountpoint -q "$MNT" || { echo "Mounting $MNT didn't stick (fstab: UUID=$UUID). Stopping."; exit 1; }
chown "$APP_USER:$APP_USER" "$MNT"; chmod 2775 "$MNT"
rmdir "$MNT/lost+found" 2>/dev/null || true

echo "==> Samba share [sd]"
if ! grep -qi '^\[sd\]' "$SMB_CONF"; then
  cp -p "$SMB_CONF" "$SMB_CONF.bak"
  cat >> "$SMB_CONF" <<SMB

[sd]
   path = /srv/sd
   valid users = $APP_USER
   read only = no
   # >>> nas-web (managed by setup.sh)
   vfs objects = catia fruit streams_xattr recycle
   recycle:repository = .trash/samba
   recycle:keeptree = yes
   recycle:versions = yes
   recycle:touch = yes
   recycle:directory_mode = 0775
   recycle:exclude = *.tmp,~\$*,.~lock*,.upload-*.part
   recycle:exclude_dir = .trash
   hide files = /.trash/
   # refuse connections while the SD card is out
   root preexec = /usr/local/sbin/nas-web-helper samba-sd-check
   root preexec close = yes
   # <<< nas-web
SMB
  if testparm -s "$SMB_CONF" >/dev/null 2>&1; then smbcontrol smbd reload-config >/dev/null 2>&1 || systemctl reload smbd
  else echo "   testparm rejected smb.conf; restoring it."; cp -p "$SMB_CONF.bak" "$SMB_CONF"; fi
fi

echo "==> Restarting the web UI"
systemctl restart nas-web
echo
df -h "$MNT"
echo "Done. The card is the \"SD Card\" share: in the web UI, and at \\\\pi5\\sd over Samba."
