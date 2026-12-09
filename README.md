# nas-web

Web interface and install scripts for a Raspberry Pi 5 home NAS (Samba + web UI).
Python stdlib + psutil, vanilla JS, no build step.

## Install

On Raspberry Pi OS (64-bit), signed in as your normal user (not root):

```sh
sudo apt install -y git
git clone https://github.com/ooean/nas-web.git ~/nas-web
cd ~/nas-web
sudo bash setup.sh            # or: sudo bash setup.sh --no-update  (skip the full system update)
```

`setup.sh` is safe to re-run. It:
- installs Samba, ffmpeg, fail2ban and the Python packages it needs
- creates `/srv/nas` (the main share) and `/srv/usb` (mount point for an optional USB drive),
  adds a `[nas]` Samba share and asks for a Samba password
- installs the `nas-web` service on port 80 (runs as your user, data in `/var/lib/nas-web`)
- turns on automatic security updates, an SSH fail2ban jail, SSH hardening and a firewall that only
  lets the home network and Tailscale reach SSH/Samba/the web UI

Then open `http://<pi-address>/` and sign in with the printed admin password.

To update later: `cd ~/nas-web && git pull && sudo systemctl restart nas-web`.

The first admin password is printed at the end (also in `/var/lib/nas-web/initial-admin-password.txt`).
App data lives in `/var/lib/nas-web` and is not part of this repo.

Other scripts:
- `setup-sd.sh`, `use-sd-exfat.sh` – add an SD card as a share
- `nas-web-helper` – root helper installed to `/usr/local/sbin` (fixed admin actions only)
- `extras/tailscale-setup.sh` – install Tailscale and log in
- `extras/adguard-passwd.sh` – change the AdGuard Home admin password

## Test copy

```sh
NAS_WEB_TEST_ROOT=/tmp/root NAS_WEB_DATA=/tmp/data NAS_WEB_PORT=8099 python3 server.py
```
(`/tmp/root` holds `nas/` and `usb/`.)
