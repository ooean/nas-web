#!/usr/bin/env python3
"""Shared foundation of the NAS web app: configuration, JSON storage, settings, users, guest keys,
sessions, the activity log and share paths. Every other module does `from core import *`."""
import base64
import email.utils
import xml.etree.ElementTree as ET
import fcntl
import pty
import pwd
import select
import signal
import socket
import struct
import termios
import collections
import hashlib
import ipaddress
import re
import hmac
import http.server
import json
import mimetypes
import os
import secrets
import shutil
import stat
import socketserver
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timedelta

import psutil

import metrics as metrics_mod
import notify
import stream as stream_mod
import docview
import library as library_mod
import totp

try:
    import webauthn  # needs python3-cryptography
except ImportError:
    webauthn = None

try:
    from PIL import Image, ImageOps  # python3-pil, for thumbnails
except ImportError:
    Image = None

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
DATA = os.environ.get("NAS_WEB_DATA", os.path.join(HERE, "data"))
PORT = int(os.environ.get("NAS_WEB_PORT", "8080"))
HELPER = "/usr/local/sbin/nas-web-helper"

SHARES = {
    "nas": {"name": "NAS", "path": "/srv/nas", "desc": "NVMe storage"},
    "usb": {"name": "USB Archive", "path": "/srv/usb", "desc": "Rarely-opened archive"},
    "sd": {"name": "SD Card", "path": "/srv/sd", "desc": "microSD card in the Pi"},
}
if os.environ.get("NAS_WEB_TEST_ROOT"):  # for testing a second copy without touching the real shares
    for _sid, _s in SHARES.items():
        _s["path"] = os.path.join(os.environ["NAS_WEB_TEST_ROOT"], _sid)
SERVICES = ["smbd", "nmbd", "ssh", "nas-web", "tailscaled", "fail2ban", "NetworkManager", "cron"]
WATCH_SERVICES = ["smbd", "nmbd", "ssh", "tailscaled"]  # alert when these stop
TRASH = ".trash"
BACKUP_ROOT = "nas-backup"  # inside the USB share
SESSION_TTL = 7 * 24 * 3600
CHUNK = 1024 * 1024

os.makedirs(DATA, exist_ok=True)
USERS_FILE = os.path.join(DATA, "users.json")
LOG_FILE = os.path.join(DATA, "activity.log")
lock = threading.Lock()


def read_json_file(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except (OSError, ValueError):
        # damaged (e.g. a power cut mid-write on an older version): fall back to the copy
        # kept from the save before, rather than silently starting from defaults
        try:
            with open(path + ".bak") as f:
                v = json.load(f)
            print(f"[nas-web] {os.path.basename(path)} was damaged; using the previous copy", flush=True)
            return v
        except (OSError, ValueError):
            return default


_WRITE_LOCK = threading.RLock()


def write_json_file(path, obj, backup=False, indent=1):
    """Save atomically and durably. Writers are serialized, so the newest state always lands
    last; another thread changing `obj` mid-save just means trying again. backup=True keeps the
    previous version as <file>.bak (read_json_file falls back to it)."""
    with _WRITE_LOCK:
        for attempt in range(20):
            try:
                data = json.dumps(obj, indent=indent, ensure_ascii=False)
                break
            except RuntimeError:   # "dictionary changed size during iteration"
                if attempt == 19:
                    raise
                time.sleep(0.005)
        tmp = f"{path}.{threading.get_ident()}.tmp"
        with open(tmp, "w") as f:
            os.chmod(tmp, 0o600)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if backup and os.path.exists(path):
            try:
                with open(path) as f:
                    json.load(f)            # only keep a .bak that is itself valid
                shutil.copy2(path, path + ".bak")
            except (OSError, ValueError):
                pass
        os.replace(tmp, path)


# ---------------------------------------------------------------- settings

SETTINGS_FILE = os.path.join(DATA, "settings.json")
DEFAULT_SETTINGS = {
    "backup": {"enabled": True, "hour": 3, "keep_days": 30, "overdue_days": 3},
    "alerts": {"ntfy_url": "", "disk_pct": 90, "temp_c": 80,
               "email": {"host": "", "port": 587, "security": "starttls", "username": "", "password": "",
                         "from": "", "to": ""}},
    "trash_days": 30,
    # video conversions: freeze ffmpeg above max_temp until the CPU is back under resume_temp;
    # with night_only, conversions only run between start_hour and end_hour
    "streams": {"max_temp": 75, "resume_temp": 68, "night_only": False, "start_hour": 1, "end_hour": 8},
    "offsite": {"enabled": False, "host": "", "user": "", "port": 22, "path": "", "hour": 4, "bwlimit_mb": 0},
    "quotas": {},  # "share:/folder" -> bytes; web + WebDAV uploads into it stop at the limit
    # passkey_only_internet: from the public (Funnel) address, only passkeys sign in or confirm
    # sensitive changes; passwords still work at home and over Tailscale.
    # terminal_passkey: opening the web terminal needs its own passkey check, every time.
    # pi_passkey: so does every Pi control (power, services, hostname, updates, ...).
    # admin_passkey: every admin change (settings, users, backups, quotas, ...) needs a passkey
    # check from the last 10 minutes, and admins without a passkey can't make them at all.
    "security": {"passkey_only_internet": True, "terminal_passkey": True, "pi_passkey": True, "admin_passkey": True},
    "pi": {"act_led": True},  # re-applied at boot, since the LED setting doesn't survive a reboot
    # archive suggestions: NAS files/folders older than `months` (by their own date and the last time
    # they were opened here) and at least min_mb big are offered for moving to the archive drive
    "archive": {"months": 12, "min_mb": 100},
    # weekly summary over ntfy / e-mail (weekday 0 = Monday ... 6 = Sunday)
    "summary": {"enabled": True, "weekday": 6, "hour": 10},
    # home network: scan the LAN every few minutes, alert on devices never seen before, check the
    # internet every 30 s and run a speed test every `speed_hours` hours (0 = never)
    "network": {"scan": True, "alert_new": True, "outage_alert": True, "speed_hours": 1},
    # download queue: at most `parallel` at once; "night" downloads only run between the two hours
    "downloads": {"parallel": 2, "night_start": 1, "night_end": 7},
    # containers in /srv/apps: a daily copy of each app's data into nas:/Backups/Apps
    "apps": {"backup": True, "hour": 2, "keep": 14},
    # apps kept running no matter what (app -> True): restart policy "always", and a check every
    # minute starts the container again if it isn't running
    "always_on": {},
    # Minecraft phone alerts (from the Hub plugin's events): someone joins / arena highlights;
    # "ignore": players whose joins don't alert (usually yourself)
    "mc_alerts": {"joins": True, "highlights": True, "ignore": []},
}


def _merge(default, cur):
    if isinstance(default, dict):
        cur = cur if isinstance(cur, dict) else {}
        if not default:  # free-form maps (e.g. quotas): keep what was saved
            return cur
        return {k: _merge(v, cur[k]) if k in cur else v for k, v in default.items()}
    if isinstance(default, bool):
        return cur if isinstance(cur, bool) else default
    if isinstance(default, (int, float)):
        return cur if isinstance(cur, (int, float)) and not isinstance(cur, bool) else default
    return cur if isinstance(cur, type(default)) else default


SETTINGS = _merge(DEFAULT_SETTINGS, read_json_file(SETTINGS_FILE, {}))


def save_settings():
    write_json_file(SETTINGS_FILE, SETTINGS, backup=True)


def stream_temp_top():
    """Video conversions must freeze below the overheating alert, or they'd keep the Pi in alert."""
    return max(55, min(85, SETTINGS["alerts"]["temp_c"] - 2))


def clamp_stream_temps(reset=75):
    """Keep the conversion limits under the alert; a limit above it goes back to `reset` (the default)."""
    c, top = SETTINGS["streams"], stream_temp_top()
    changed = False
    if c["max_temp"] > top:
        c["max_temp"], changed = min(reset, top) if reset else top, True
    if c["resume_temp"] > c["max_temp"] - 3:
        c["resume_temp"], changed = max(45, c["max_temp"] - 7), True
    return changed


if clamp_stream_temps():
    save_settings()


# ---------------------------------------------------------------- users

def hash_pw(pw, salt=None):
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 200_000)
    return base64.b64encode(salt).decode() + "$" + base64.b64encode(dk).decode()


def check_pw(pw, stored):
    try:
        salt_b64, _ = stored.split("$", 1)
        return hmac.compare_digest(hash_pw(pw, base64.b64decode(salt_b64)), stored)
    except Exception:
        return False


def load_users():
    if not os.path.exists(USERS_FILE):
        pw = secrets.token_urlsafe(9)
        users = {"admin": {"hash": hash_pw(pw), "role": "admin"}}
        save_users(users)
        with open(os.path.join(DATA, "initial-admin-password.txt"), "w") as f:
            f.write(f"username: admin\npassword: {pw}\n")
        os.chmod(os.path.join(DATA, "initial-admin-password.txt"), 0o600)
        print(f"[nas-web] created admin user, password in {DATA}/initial-admin-password.txt", flush=True)
    users = read_json_file(USERS_FILE, None)
    if not isinstance(users, dict) or not users:
        # never start with a fresh admin over a damaged file: that would hand out a new login
        raise SystemExit(f"[nas-web] {USERS_FILE} is damaged and there's no good {USERS_FILE}.bak; fix it by hand")
    return users


def save_users(users):
    # one shared .tmp name used to be written by several threads at once (WebDAV sign-ins
    # save too), which could mix two saves into one broken file
    write_json_file(USERS_FILE, users, backup=True, indent=2)


USERS = load_users()


def access(user, share):
    """'rw', 'ro' or 'none'. Admins always get rw; users default to rw for shares not set.
    Guests (guest keys) get 'ro' on the one share their key is for, nothing else."""
    if user and user.startswith("guest:"):
        g = live_guest(user[6:])
        return "ro" if g and g["share"] == share else "none"
    u = USERS.get(user) or {}
    if u.get("role") == "admin":
        return "rw"
    # regular users only ever get the one folder an admin gave them (see user_folder)
    f = user_folder(user)
    return f["mode"] if f and f["share"] == share else "none"


def user_folder(user):
    """The folder a regular user is limited to: {"share", "path", "mode"}, or None (no access yet).
    Admins aren't limited (None too). path "" means the whole drive."""
    u = USERS.get(user) or {}
    f = u.get("folder")
    if u.get("role") == "admin" or not isinstance(f, dict) or f.get("share") not in SHARES:
        return None
    return {"share": f["share"], "path": str(f.get("path") or "").strip("/"),
            "mode": f.get("mode") if f.get("mode") in ("rw", "ro") else "ro"}


def sharer_access(user, share):
    """Access that keeps a creator's shared links, guest keys and drop boxes alive. Only admins
    can make those, so a link made by someone who is (or became) a regular user stops working."""
    u = USERS.get(user)
    return access(user, share) if u and u.get("role") == "admin" else "none"


def in_folder(rel, base):
    """Whether share-relative path `rel` is `base` or inside it ("" = the whole drive). Case-sensitive."""
    rel, base = str(rel or "").strip("/"), str(base or "").strip("/")
    return not base or rel == base or rel.startswith(base + "/")


# ---------------------------------------------------------------- guest keys
# A temporary, read-only pass for friends: a code (or /g/<code> link) that opens one share or
# folder for a few hours or days. No account; it stops working when it expires or is revoked.

GUESTS_FILE = os.path.join(DATA, "guests.json")
GUESTS = read_json_file(GUESTS_FILE, {})  # id -> {code, label, share, path, user, created, exp, uses, last}
GUEST_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L


def save_guests():
    write_json_file(GUESTS_FILE, GUESTS, backup=True)


def guest_code():
    raw = "".join(secrets.choice(GUEST_ALPHABET) for _ in range(12))
    return f"{raw[:4]}-{raw[4:8]}-{raw[8:]}"


def norm_code(code):
    return "".join(c for c in str(code).upper() if c.isalnum())


def live_guest(gid):
    g = GUESTS.get(gid) if isinstance(gid, str) else None
    if not g or g["exp"] < time.time():
        return None
    if sharer_access(g["user"], g["share"]) == "none":  # creator lost access (or isn't an admin)
        return None
    return g


SESSIONS_FILE = os.path.join(DATA, "sessions.json")


def tok_key(tok):
    """Sessions are stored by SHA-256 of the cookie token, so a leaked sessions.json can't be
    replayed as cookies (the same idea as storing password hashes, not passwords)."""
    return hashlib.sha256(tok.encode()).hexdigest()


def load_sessions():
    try:
        with open(SESSIONS_FILE) as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return {}
    # Files written before hashing hold raw 43-char tokens; hash those so nobody is signed out.
    return {(k if re.fullmatch(r"[0-9a-f]{64}", k) else tok_key(k)): v
            for k, v in raw.items() if v["exp"] > time.time()}


def save_sessions():
    try:
        now = time.time()
        write_json_file(SESSIONS_FILE, {k: v for k, v in list(SESSIONS.items()) if v["exp"] > now}, indent=None)
    except (OSError, RuntimeError):
        pass


SESSIONS = load_sessions()  # token -> {user, exp}; persisted so restarts don't sign people out
FAILED = collections.defaultdict(list)  # ip -> [timestamps]
# Per-account failed sign-ins (wrong password or code), so guessing from many IPs is limited too.
# Passkeys and remembered devices still get in while an account is locked.
ACCT_FAILED = collections.defaultdict(list)  # user -> [timestamps]
ACCT_WINDOW, ACCT_MAX = 15 * 60, 10
# Changing sign-in methods, users, sharing or the offsite backup needs a password typed in the
# last 10 minutes, so someone using a signed-in browser can't give themselves a way back in.
FRESH_AUTH = 10 * 60
ONCE_TTL = 2 * 60  # a confirmation for the terminal / Pi controls is good for one action within this time
CHALLENGES = {}  # WebAuthn challenge -> {kind, user, exp}


# ---------------------------------------------------------------- activity log

ACTIVITY = collections.deque(maxlen=300)


def log(user, ip, action, detail=""):
    entry = {"t": time.time(), "user": user, "ip": ip, "action": action, "detail": detail}
    ACTIVITY.appendleft(entry)
    try:
        with open(LOG_FILE, "a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            big = f.tell() > 5 * 1024 * 1024
        if big:   # keep the log from growing forever: the previous 5 MB stays as activity.log.1
            with lock_log:
                if os.path.exists(LOG_FILE) and os.path.getsize(LOG_FILE) > 5 * 1024 * 1024:
                    os.replace(LOG_FILE, LOG_FILE + ".1")
    except OSError:
        pass


lock_log = threading.Lock()


def load_activity():
    try:
        with open(LOG_FILE, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 256 * 1024))   # only the end is needed
            lines = f.read().decode("utf-8", "replace").splitlines()[-300:]
    except OSError:
        return
    for line in lines:
        try:   # one damaged line (e.g. cut off by a power loss) must not hide the rest
            ACTIVITY.appendleft(json.loads(line))
        except ValueError:
            pass


load_activity()


_CACHE = {}


def cached(key, ttl, fn):
    """Results of slower helpers (they start a subprocess) for the 1-second dashboard."""
    hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    v = fn()
    _CACHE[key] = (time.time(), v)
    return v

# ---------------------------------------------------------------- paths

class BadPath(Exception):
    pass


def resolve(share, rel):
    if share not in SHARES:
        raise BadPath("unknown share")
    root = os.path.realpath(SHARES[share]["path"])
    rel = (rel or "").replace("\\", "/").lstrip("/")
    full = os.path.realpath(os.path.join(root, rel))
    if full != root and not full.startswith(root + os.sep):
        raise BadPath("path outside share")
    if os.path.relpath(full, root).split(os.sep)[0] == TRASH:
        raise BadPath("that's in the trash; restore it first")
    return root, full


def share_root(sid):
    return os.path.realpath(SHARES[sid]["path"])


def mounted(sid):
    return sid == "nas" or os.path.ismount(SHARES[sid]["path"]) or bool(os.environ.get("NAS_WEB_TEST_ROOT"))


def hidden_name(name, at_root):
    return (at_root and name == TRASH) or (name.startswith(".upload-") and name.endswith(".part"))


def tree_size(path):
    """(bytes, files) for a file or folder, without following symlinks."""
    st = os.lstat(path)
    if not os.path.isdir(path) or os.path.islink(path):
        return st.st_size, 1
    total = n = 0
    for dp, _, fs in os.walk(path):
        for f in fs:
            try:
                total += os.lstat(os.path.join(dp, f)).st_size
                n += 1
            except OSError:
                pass
    return total, n


def rm_any(path):
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    elif os.path.lexists(path):
        os.unlink(path)


def free_name(path):
    """path, or 'name (restored 2).ext' style variant that doesn't exist yet."""
    if not os.path.lexists(path):
        return path
    base, ext = os.path.splitext(path)
    if os.path.isdir(path):
        base, ext = path, ""
    for i in range(1, 1000):
        cand = f"{base} (restored{'' if i == 1 else ' ' + str(i)}){ext}"
        if not os.path.lexists(cand):
            return cand
    raise FileExistsError


# ---------------------------------------------------------------- storage breakdown

USAGE_CACHE = {}  # share -> {"t", "dirs": {rel: [bytes, files]}, "kids": {rel: [names]}, "trash"}

def fmt_size(b):
    for u in ("B", "KB", "MB", "GB", "TB"):
        if b < 1024 or u == "TB":
            return f"{b:.0f} {u}" if u == "B" else f"{b:.1f} {u}"
        b /= 1024


def valid_name(name):
    return bool(name) and name not in (".", "..") and "/" not in name and "\0" not in name and len(name) < 256

def http_date(t):
    return email.utils.formatdate(t, usegmt=True)

def html_escape(s):
    import html
    return html.escape(str(s), quote=True)



__all__ = [n for n in dir() if not n.startswith("__")]   # everything, so `from x import *` shares it all
