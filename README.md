# nas-web

Web interface and install scripts for a Raspberry Pi 5 home NAS (Samba + web UI).
Python stdlib + psutil, vanilla JS, no build step.

## Install

```sh
sudo bash setup.sh            # system update, packages, systemd service on :80, helper + sudoers rule
sudo bash setup.sh --no-update
```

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
