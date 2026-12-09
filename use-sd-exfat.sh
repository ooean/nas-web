#!/bin/bash
# Point the NAS "SD Card" share (/srv/sd) at the exFAT card currently in the slot,
# WITHOUT erasing it.  Run:  sudo bash use-sd-exfat.sh        (writable)
#                            sudo bash use-sd-exfat.sh ro     (read-only)
# The old card's fstab line is kept, commented out, so it can be switched back.
set -euo pipefail
PART=/dev/mmcblk0p1
MNT=/srv/sd
[ "$(id -u)" = 0 ] || { echo "Run with sudo."; exit 1; }
[ -b "$PART" ] || { echo "No SD card partition found."; exit 1; }
[ "$(blkid -p -s TYPE -o value "$PART")" = exfat ] || { echo "$PART is not exFAT. Stopping."; exit 1; }
UUID=$(blkid -p -s UUID -o value "$PART")
RW=rw; [ "${1:-}" = ro ] && RW=ro

echo "==> Card: $(lsblk -no LABEL,SIZE "$PART" | xargs) (UUID $UUID), mounting $RW at $MNT"
# release the temporary read-only mount if it's still there
mountpoint -q /mnt/sdcard && umount /mnt/sdcard && rmdir /mnt/sdcard 2>/dev/null || true
mountpoint -q "$MNT" && umount "$MNT"

cp -p /etc/fstab /etc/fstab.bak-sd
# comment out the current /srv/sd line (old ext4 card) instead of deleting it
sed -i "\#^[^#].*[[:space:]]$MNT[[:space:]]#s/^/# old card: /" /etc/fstab
echo "UUID=$UUID $MNT exfat $RW,noatime,nofail,x-systemd.device-timeout=10s,nosuid,nodev,noexec,uid=1000,gid=1000,umask=002,x-systemd.device-bound=yes,x-systemd.wanted-by=dev-mmcblk0p1.device 0 0" >> /etc/fstab

systemctl daemon-reload
mount "$MNT"
mountpoint -q "$MNT" || { echo "Mount failed; restoring fstab."; cp -p /etc/fstab.bak-sd /etc/fstab; systemctl daemon-reload; exit 1; }
systemctl restart nas-web
df -h "$MNT"
echo "Done. The card is the \"SD Card\" share: in the web UI, and at \\\\pi5\\sd over Samba."
