#!/bin/bash
# Change the AdGuard Home admin password (it has no option for this in its web UI).
# Also updates ~/.config/adguard-admin.txt, which the NAS Home page uses to read AdGuard's stats.
set -euo pipefail
CONF=/opt/AdGuardHome/AdGuardHome.yaml
CREDS=$HOME/.config/adguard-admin.txt

read -rsp "New AdGuard password: " P1; echo
read -rsp "Type it again: " P2; echo
[ "$P1" = "$P2" ] || { echo "They don't match. Nothing changed."; exit 1; }
[ ${#P1} -ge 8 ] || { echo "Use at least 8 characters. Nothing changed."; exit 1; }

HASH=$(P="$P1" python3 -c 'import bcrypt,os; print(bcrypt.hashpw(os.environ["P"].encode(), bcrypt.gensalt(10)).decode())')

sudo cp -a "$CONF" "$CONF.bak-$(date +%F-%H%M%S)"
sudo systemctl stop AdGuardHome
# replace the password line of the first user (admin)
sudo HASH="$HASH" python3 - "$CONF" <<'EOF'
import os, re, sys
p = sys.argv[1]; s = open(p).read()
s, n = re.subn(r"(users:\n\s*- name: \S+\n\s*password: ).*", lambda m: m.group(1) + os.environ["HASH"], s, count=1)
if n != 1:
    sys.exit("couldn't find the admin user in the config")
open(p, "w").write(s)
EOF
sudo systemctl start AdGuardHome

if [ -f "$CREDS" ]; then
  P="$P1" python3 - "$CREDS" <<'EOF'
import os, re, sys
p = sys.argv[1]; s = open(p).read()
s = re.sub(r"(?m)^password:.*$", lambda m: "password: " + os.environ["P"], s)
open(p, "w").write(s)
EOF
  chmod 600 "$CREDS"
fi

sleep 2
code=$(curl -s -o /dev/null -w '%{http_code}' -u "admin:$P1" http://127.0.0.1:3000/control/status || true)
[ "$code" = 200 ] && echo "Done. AdGuard accepts the new password." || echo "AdGuard answered $code — check: sudo systemctl status AdGuardHome (a backup of the old config is next to it)."
