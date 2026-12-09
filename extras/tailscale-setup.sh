#!/bin/bash
# Install Tailscale on pi5 and log in. Run with: sudo bash tailscale-setup.sh
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Run with: sudo bash $0" >&2
  exit 1
fi

echo "==> Adding Tailscale package repo"
curl -fsSL https://pkgs.tailscale.com/stable/debian/trixie.noarmor.gpg \
  -o /usr/share/keyrings/tailscale-archive-keyring.gpg
curl -fsSL https://pkgs.tailscale.com/stable/debian/trixie.tailscale-keyring.list \
  -o /etc/apt/sources.list.d/tailscale.list

echo "==> Installing tailscale"
apt-get update
apt-get install -y tailscale
systemctl enable --now tailscaled

echo
echo "==> Logging in: open the link below in a browser and sign in"
# --operator lets ooean run 'tailscale' commands later without sudo
tailscale up --hostname=pi5 --operator=ooean

echo
echo "==> Done. Pi's Tailscale address:"
tailscale ip -4
echo "Open http://pi5 or http://$(tailscale ip -4) from any device on your tailnet."
