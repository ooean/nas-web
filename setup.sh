#!/bin/bash
# One-time setup (safe to re-run) for the Raspberry Pi NAS web interface. Run with:  sudo bash setup.sh
#   --no-update   skip the full system update
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo: sudo bash $0"; exit 1; }

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_USER="${NAS_USER:-${SUDO_USER:-}}"
[ -n "$APP_USER" ] && [ "$APP_USER" != root ] && id "$APP_USER" >/dev/null 2>&1 || {
  echo "Run this with sudo from your normal user account (or set NAS_USER=<user>)."; exit 1; }
PORT=80
USB=/srv/usb
SMB_CONF=/etc/samba/smb.conf

if [ "${1:-}" != "--no-update" ]; then
  echo "==> Updating the system (apt update + full-upgrade)"
  export DEBIAN_FRONTEND=noninteractive
  apt-get update
  apt-get -y -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold full-upgrade
  apt-get -y autoremove --purge
fi

echo "==> Installing dependencies"
export DEBIAN_FRONTEND=noninteractive
apt-get install -y python3-psutil python3-pil python3-cryptography rsync smartmontools fail2ban python3-systemd unattended-upgrades ffmpeg samba

echo "==> NAS folders and Samba shares"
# /srv/nas is the main share. /srv/usb is where a USB drive gets mounted (optional).
for d in /srv/nas "$USB"; do
  [ -d "$d" ] || { mkdir -p "$d"; echo "   made $d"; }
done
if ! mountpoint -q /srv/nas && [ "$(stat -c %U /srv/nas)" != "$APP_USER" ]; then
  chown "$APP_USER:$APP_USER" /srv/nas; chmod 2775 /srv/nas
fi
add_share() {  # name path  (only if no share has this path yet)
  grep -qE "^[[:space:]]*path[[:space:]]*=[[:space:]]*$2/?[[:space:]]*$" "$SMB_CONF" && return
  grep -qi "^\[$1\]" "$SMB_CONF" && return
  [ -f "$SMB_CONF.before-nas-web" ] || cp -p "$SMB_CONF" "$SMB_CONF.before-nas-web"
  printf '\n[%s]\n   path = %s\n   valid users = %s\n   read only = no\n   create mask = 0664\n   directory mask = 2775\n' \
    "$1" "$2" "$APP_USER" >> "$SMB_CONF"
  echo "   added Samba share [$1] -> $2"
}
add_share nas /srv/nas
mountpoint -q "$USB" && add_share usb "$USB"
systemctl enable --now smbd >/dev/null 2>&1 || true
if ! pdbedit -L 2>/dev/null | cut -d: -f1 | grep -qx "$APP_USER"; then
  echo "   Choose a Samba password for $APP_USER (used to open the shares from other computers):"
  smbpasswd -a "$APP_USER" || echo "   skipped; run later: sudo smbpasswd -a $APP_USER"
fi

echo "==> Installing privileged helper"
install -o root -g root -m 0755 "$APP_DIR/nas-web-helper" /usr/local/sbin/nas-web-helper
cat > /etc/sudoers.d/nas-web <<EOF
# pi5 NAS web dashboard: fixed admin actions only (see /usr/local/sbin/nas-web-helper)
$APP_USER ALL=(root) NOPASSWD: /usr/local/sbin/nas-web-helper
EOF
chmod 0440 /etc/sudoers.d/nas-web
visudo -cf /etc/sudoers.d/nas-web

echo "==> Automatic security updates"
cat > /etc/apt/apt.conf.d/20auto-upgrades <<EOF
// pi5 NAS: install security updates daily (other updates wait for the dashboard)
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF
systemctl unmask apt-daily.timer apt-daily-upgrade.timer >/dev/null 2>&1 || true
systemctl enable --now apt-daily.timer apt-daily-upgrade.timer

echo "==> fail2ban for SSH"
cat > /etc/fail2ban/jail.d/pi5-nas.local <<EOF
# pi5 NAS: block an address after 5 failed SSH logins in 10 minutes, for 1 hour.
# The web terminal connects from 127.0.0.1, which is never blocked.
[DEFAULT]
ignoreip = 127.0.0.1/8 ::1
bantime = 1h
findtime = 10m
maxretry = 5
backend = systemd

[sshd]
enabled = true
EOF
systemctl enable fail2ban >/dev/null 2>&1
systemctl restart fail2ban

echo "==> SSH hardening"
# sshd keeps the FIRST value it reads, so this file must sort before 50-cloud-init.conf.
# Passwords stay on: the LAN devices and the web terminal sign in with one.
SSHD_DROPIN=/etc/ssh/sshd_config.d/10-pi5-nas.conf
cat > "$SSHD_DROPIN" <<EOF
# pi5 NAS (managed by nas-web/setup.sh)
PermitRootLogin no
MaxAuthTries 3
LoginGraceTime 30
X11Forwarding no
EOF
if sshd -t; then
  systemctl reload ssh && echo "   root login off, 3 tries per connection, 30 s to sign in."
else
  echo "   sshd rejected the settings; removing them."
  rm -f "$SSHD_DROPIN"
fi

echo "==> Firewall: SSH, Samba and the web port only from the home network and Tailscale"
# Its own nftables table, so fail2ban's and Tailscale's tables are left alone.
# Funnel arrives over loopback, so the public HTTPS address keeps working.
LANS=$(ip -4 route show scope link proto kernel | awk '$3 != "tailscale0" {print $1}' | sort -u | paste -sd, -)
if [ -z "$LANS" ]; then
  echo "   could not find the home network's address range; skipping the firewall."
else
  mkdir -p /etc/nas-web
  cat > /etc/nas-web/firewall.nft <<EOF
#!/usr/sbin/nft -f
# pi5 NAS (managed by nas-web/setup.sh). Home network: $LANS
table inet nas_guard
delete table inet nas_guard
table inet nas_guard {
  chain input {
    type filter hook input priority -10; policy accept;
    iif "lo" accept
    iifname "tailscale0" accept
    ct state established,related accept
    ip saddr { $LANS } accept
    ip6 saddr fe80::/10 accept
    tcp dport { 22, 80, 139, 445 } drop
    udp dport { 137, 138 } drop
  }
}
EOF
  cat > /etc/systemd/system/nas-firewall.service <<EOF
[Unit]
Description=pi5 NAS firewall (nftables table nas_guard)
Before=network-pre.target
Wants=network-pre.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/sbin/nft -f /etc/nas-web/firewall.nft
ExecStop=/usr/sbin/nft delete table inet nas_guard

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
  systemctl enable nas-firewall >/dev/null 2>&1
  if systemctl restart nas-firewall; then
    echo "   allowed: $LANS, Tailscale, this Pi. Undo: sudo systemctl disable --now nas-firewall"
  else
    echo "   the firewall rules failed to load; nothing was changed."
  fi
fi

echo "==> Protecting the USB and SD card mount points"
# Make the empty /srv/usb and /srv/sd folders on the NVMe immutable, so nothing can be written into
# them while the drive / card is out (mounting over them still works). A mounted folder is reached
# through a bind mount of / to get at the real (empty) folder underneath.
for MP in "$USB" /srv/sd; do
  [ -d "$MP" ] || continue
  if mountpoint -q "$MP"; then
    tmp=$(mktemp -d)
    mount --bind / "$tmp"
    under="$tmp$MP"
  else
    tmp=""
    under="$MP"
  fi
  if lsattr -d "$under" 2>/dev/null | cut -d' ' -f1 | grep -q i; then
    echo "   $MP was already protected."
  elif [ -d "$under" ] && [ -z "$(ls -A "$under")" ]; then
    chattr +i "$under" && echo "   $MP is now read-only while its drive is out."
  else
    echo "   NOTE: the folder under $MP isn't empty; not locking it. Move its contents away and re-run."
  fi
  if [ -n "$tmp" ]; then umount "$tmp"; rmdir "$tmp"; fi
done

echo "==> Samba: recycle bin and USB guard"
[ -f "$SMB_CONF.before-nas-web" ] || cp -p "$SMB_CONF" "$SMB_CONF.before-nas-web"
cp -p "$SMB_CONF" "$SMB_CONF.bak"
python3 - "$SMB_CONF" <<'PY'
import re, sys
path = sys.argv[1]
lines = open(path).read().split("\n")
BEGIN, END = "   # >>> nas-web (managed by setup.sh)", "   # <<< nas-web"
common = [
    # keep the Apple (macOS / iPadOS) modules from [global]; a share-level line replaces them
    "   vfs objects = catia fruit streams_xattr recycle",
    "   recycle:repository = .trash/samba",
    "   recycle:keeptree = yes",
    "   recycle:versions = yes",
    "   recycle:touch = yes",
    "   recycle:directory_mode = 0775",
    "   recycle:exclude = *.tmp,~$*,.~lock*,.upload-*.part",
    "   recycle:exclude_dir = .trash",
    "   hide files = /.trash/",
]
blocks = {
    "global": [
        "   # encrypt file traffic when the client supports it (all current macOS/Windows/iPadOS do)",
        "   server smb encrypt = desired",
        "   # a wrong user name is refused instead of silently becoming a guest",
        "   map to guest = never",
        "   usershare allow guests = no",
    ],
    "pi5": common,
    "nas": common,
    "sd": common + [
        "   # refuse connections while the SD card is out",
        "   root preexec = /usr/local/sbin/nas-web-helper samba-sd-check",
        "   root preexec close = yes",
    ],
    "usb": common + [
        "   # refuse connections while the USB drive is unplugged",
        "   root preexec = /usr/local/sbin/nas-web-helper samba-usb-check",
        "   root preexec close = yes",
        "   # the nightly backup can't be seen or changed over Samba, so ransomware on a",
        "   # computer that has this share open can't encrypt it (restore it from the web UI)",
        "   veto files = /nas-backup/",
        "   delete veto files = no",
    ],
}
# drop any previous managed blocks
out, skip = [], False
for l in lines:
    if l.strip() == BEGIN.strip():
        skip = True
        continue
    if skip and l.strip() == END.strip():
        skip = False
        continue
    if not skip:
        out.append(l)
lines = out
for name, block in blocks.items():
    start = next((i for i, l in enumerate(lines) if l.strip().lower() == f"[{name}]"), None)
    if start is None:
        print(f"   (no [{name}] share in smb.conf; skipped)")
        continue
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"^\s*\[", lines[i])), len(lines))
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    body = lines[start + 1:end]
    if name != "global" and any(re.match(r"^\s*vfs objects\s*=", l) for l in body):
        print(f"   [{name}] already has 'vfs objects'; leaving it alone")
        continue
    lines[end:end] = [BEGIN] + block + [END]
open(path, "w").write("\n".join(lines))
PY
if testparm -s "$SMB_CONF" >/dev/null 2>&1; then
  smbcontrol smbd reload-config >/dev/null 2>&1 || systemctl reload smbd
  echo "   Samba deletes now go to .trash/samba in each share; the web Trash shows them."
else
  echo "   testparm rejected the new smb.conf; restoring the previous one."
  cp -p "$SMB_CONF.bak" "$SMB_CONF"
fi

if grep -qE '^[^#[:space:]]+[[:space:]]+/srv/sd[[:space:]]' /etc/fstab; then
  echo "==> SD card: mount when inserted, let go cleanly when pulled out"
  # wanted-by the card's device: mounts whenever the card appears (boot or re-insert);
  # device-bound + lazy unmount: released at once when it's pulled, even if something had it open
  sed -i -E '/[[:space:]]\/srv\/sd[[:space:]]/{/x-systemd\.wanted-by/!s#^([^[:space:]]+[[:space:]]+/srv/sd[[:space:]]+[^[:space:]]+[[:space:]]+)([^[:space:]]+)#\1\2,x-systemd.device-bound=yes,x-systemd.wanted-by=dev-mmcblk0p1.device#}' /etc/fstab
  mkdir -p /etc/systemd/system/srv-sd.mount.d
  printf '[Mount]\nLazyUnmount=yes\n' > /etc/systemd/system/srv-sd.mount.d/nas-web.conf
  systemctl daemon-reload
  mountpoint -q /srv/sd || systemctl start srv-sd.mount 2>/dev/null || true
  grep /srv/sd /etc/fstab | sed 's/^/   /'
fi

echo "==> Installing systemd service (port $PORT)"
cat > /etc/systemd/system/nas-web.service <<EOF
[Unit]
Description=pi5 NAS web interface
After=network-online.target smbd.service
Wants=network-online.target

[Service]
User=$APP_USER
Group=$APP_USER
WorkingDirectory=$APP_DIR
Environment=NAS_WEB_PORT=$PORT
Environment=NAS_WEB_DATA=/var/lib/nas-web
StateDirectory=nas-web
StateDirectoryMode=0700
UMask=0002
AmbientCapabilities=CAP_NET_BIND_SERVICE
ExecStart=/usr/bin/python3 $APP_DIR/server.py
Restart=on-failure
RestartSec=3
# Only the server itself gets the stop signal: it ends its own helpers, but a video conversion keeps
# running through a restart and the next start picks it up (see stream.py).
KillMode=process
TimeoutStopSec=20

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable nas-web
systemctl restart nas-web

for i in $(seq 1 20); do
  [ -f /var/lib/nas-web/initial-admin-password.txt ] || [ -f /var/lib/nas-web/users.json ] && break
  sleep 0.5
done

echo
echo "============================================================"
echo " NAS web interface:  http://$(hostname -I | awk '{print $1}')/"
if [ -f /var/lib/nas-web/initial-admin-password.txt ]; then
  echo " First sign-in:"
  sed 's/^/   /' /var/lib/nas-web/initial-admin-password.txt
  echo " (change it after signing in: key icon, bottom left)"
fi
[ -f /var/run/reboot-required ] && echo " NOTE: a reboot is required to finish the update (sudo reboot)."
echo "============================================================"
