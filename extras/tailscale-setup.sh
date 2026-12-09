#!/bin/bash
# Install Tailscale on this Pi and log in. Run with: sudo bash tailscale-setup.sh
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Run with: sudo bash $0" >&2
  exit 1
fi

. /etc/os-release
CODENAME="${VERSION_CODENAME:-trixie}"
OP="${SUDO_USER:-}"

echo "==> Adding Tailscale package repo"
curl -fsSL https://pkgs.tailscale.com/stable/debian/$CODENAME.noarmor.gpg \
  -o /usr/share/keyrings/tailscale-archive-keyring.gpg
curl -fsSL https://pkgs.tailscale.com/stable/debian/$CODENAME.tailscale-keyring.list \
  -o /etc/apt/sources.list.d/tailscale.list

echo "==> Installing tailscale"
apt-get update
apt-get install -y tailscale
systemctl enable --now tailscaled

echo
echo "==> Logging in: open the link below in a browser and sign in"
# --operator lets your user run 'tailscale' commands later without sudo
tailscale up --hostname="$(hostname)" ${OP:+--operator=$OP}

echo
echo "==> Done. Pi's Tailscale address:"
tailscale ip -4
echo "Open http://$(hostname) or http://$(tailscale ip -4) from any device on your tailnet."
