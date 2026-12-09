"""Home: one page that pulls everything together (server, internet, devices, ad blocker, backups,
apps, tools), and the self-hosted apps in /srv/apps (Docker): status, start/stop, the Minecraft
server's players and whitelist, Vaultwarden sign-ups, and a daily copy of each app's data into
nas:/Backups/Apps/<app>/."""
from core import *  # noqa: F401,F403
from system import *  # noqa: F401,F403
from backup import *  # noqa: F401,F403
from alerts import *  # noqa: F401,F403
from network import *  # noqa: F401,F403
from watch import *  # noqa: F401,F403
from clip import *  # noqa: F401,F403
from reading import *  # noqa: F401,F403
from downloads import *  # noqa: F401,F403
import tarfile

APPS_ROOT = "/srv/apps"
APP_BACKUP_DIR = "Backups/Apps"   # inside the NAS share
APPS = {
    "vaultwarden": {"name": "Passwords", "what": "Vaultwarden · works with the Bitwarden apps", "port": 5443, "icon": "lock"},
    "homeassistant": {"name": "Home Assistant", "what": "Smart-home hub", "port": 9443, "lan_port": 8123, "icon": "home"},
    "minecraft": {"name": "Minecraft", "what": "Java edition server (Paper)", "game_port": 25565, "icon": "cube"},
}
APP_STATE = {"backup_running": False, "last": {}}   # last: app -> {t, ok, size, msg}
APP_STATE_FILE = os.path.join(DATA, "apps.json")
APP_STATE["last"] = read_json_file(APP_STATE_FILE, {}).get("last", {})


def docker(*args, timeout=30):
    p = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout).strip().splitlines()[-1] if (p.stderr or p.stdout).strip() else "docker failed")
    return p.stdout


def containers():
    def get():
        out = {}
        try:
            for line in docker("ps", "-a", "--format", "{{json .}}", timeout=10).splitlines():
                c = json.loads(line)
                out[c["Names"]] = {"state": c["State"], "status": c["Status"], "image": c["Image"]}
        except Exception as e:  # noqa
            return {"_error": str(e)}
        try:
            for line in docker("stats", "--no-stream", "--format", "{{json .}}", timeout=15).splitlines():
                c = json.loads(line)
                if c["Name"] in out:
                    out[c["Name"]].update(cpu=float(c["CPUPerc"].rstrip("%") or 0), mem=c["MemUsage"].split("/")[0].strip())
        except Exception:  # noqa
            pass
        return out
    return cached("containers", 15, get)


def _varint(n):
    out = b""
    n &= 0xFFFFFFFF
    while True:
        b = n & 0x7F
        n >>= 7
        out += bytes([b | (0x80 if n else 0)])
        if not n:
            return out


def _read_varint(s):
    n = shift = 0
    for _ in range(5):
        b = s.recv(1)
        if not b:
            raise OSError("closed")
        n |= (b[0] & 0x7F) << shift
        if not b[0] & 0x80:
            return n
        shift += 7
    raise OSError("bad varint")


def mc_status(host="127.0.0.1", port=25565):
    """Minecraft "server list ping": version, players online, their names."""
    def get():
        try:
            with socket.create_connection((host, port), timeout=3) as s:
                hs = _varint(0) + _varint(767) + _varint(len(host)) + host.encode() + struct.pack(">H", port) + _varint(1)
                s.sendall(_varint(len(hs)) + hs + _varint(1) + _varint(0))
                _read_varint(s)
                _read_varint(s)
                ln = _read_varint(s)
                data = b""
                while len(data) < ln:
                    chunk = s.recv(ln - len(data))
                    if not chunk:
                        break
                    data += chunk
            d = json.loads(data)
            pl = d.get("players") or {}
            desc = d.get("description")
            if isinstance(desc, dict):
                desc = desc.get("text") or "".join(x.get("text", "") for x in desc.get("extra", []) if isinstance(x, dict))
            return {"up": True, "version": (d.get("version") or {}).get("name"), "online": pl.get("online", 0), "max": pl.get("max", 0),
                    "names": [p.get("name") for p in pl.get("sample") or []], "motd": desc}
        except (OSError, ValueError):
            return {"up": False}
    return cached("mc", 10, get)


def rcon(*cmd):
    return docker("exec", "minecraft", "rcon-cli", *cmd, timeout=20).strip()


def vault_signups():
    try:
        with open(os.path.join(APPS_ROOT, "vaultwarden", "compose.yml")) as f:
            m = re.search(r'SIGNUPS_ALLOWED:\s*"?(\w+)"?', f.read())
        return bool(m) and m.group(1).lower() == "true"
    except OSError:
        return None


def set_vault_signups(on):
    path = os.path.join(APPS_ROOT, "vaultwarden", "compose.yml")
    with open(path) as f:
        s = f.read()
    s = re.sub(r'SIGNUPS_ALLOWED:\s*"?\w+"?(.*)', f'SIGNUPS_ALLOWED: "{"true" if on else "false"}"' +
               ("      # turn off after creating your account" if on else "      # new accounts: turn on in the NAS (Apps)"), s)
    with open(path, "w") as f:
        f.write(s)
    p = subprocess.run(["docker", "compose", "up", "-d"], cwd=os.path.dirname(path), capture_output=True, text=True, timeout=120)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.strip()[-300:])


def tailnet_host():
    """This Pi's name on the tailnet, e.g. pi5.example-tailnet.ts.net."""
    def get():
        try:
            st = json.loads(subprocess.run(["tailscale", "status", "--self", "--peers=false", "--json"], capture_output=True,
                                           text=True, timeout=5).stdout or "{}")
            return (st.get("Self") or {}).get("DNSName", "").rstrip(".")
        except (OSError, ValueError, subprocess.SubprocessError):
            return ""
    return cached("tailnet_host", 600, get)


def app_urls(app):
    a = APPS[app]
    host = tailnet_host()
    out = {}
    if a.get("port") and host:
        out["url"] = f"https://{host}:{a['port']}"
    if a.get("lan_port"):
        info = lan_info()
        if info:
            out["lan"] = f"http://{info[2]}:{a['lan_port']}"
    if a.get("game_port"):
        info = lan_info()
        out["address"] = host or ""
        out["lan_address"] = info[2] if info else ""
    return out


def apps_status(detail=False):
    cs = containers()
    out = []
    for key, a in APPS.items():
        if not os.path.isdir(os.path.join(APPS_ROOT, key)):
            continue
        c = cs.get(key) or {}
        it = {"id": key, "name": a["name"], "what": a["what"], "icon": a["icon"], "state": c.get("state") or "missing",
              "status": c.get("status"), "cpu": c.get("cpu"), "mem": c.get("mem"), **app_urls(key),
              "backup": APP_STATE["last"].get(key)}
        if key == "minecraft" and it["state"] == "running":
            it["mc"] = mc_status()
            if detail:
                try:
                    wl = rcon("whitelist", "list")
                    names = wl.split(":", 1)[1] if ":" in wl else ""
                    it["whitelist"] = [n.strip() for n in re.split(r",|\band\b", names) if n.strip()]
                except Exception:  # noqa
                    it["whitelist"] = None
        if key == "vaultwarden":
            it["signups"] = vault_signups()
        out.append(it)
    return {"apps": out, "error": cs.get("_error"), "backup_running": APP_STATE["backup_running"], "settings": SETTINGS["apps"],
            "backup_dir": f"{SHARES['nas']['name']} › /{APP_BACKUP_DIR}"}


# ------------------------------------------------------------------ app backups
def _tar_filter(skip):
    def f(ti):
        parts = ti.name.split("/")
        if any(p in skip for p in parts) or ti.name.endswith((".jar", ".log", ".log.gz", ".lck")):
            return None
        return ti
    return f


def backup_app(app):
    """One .tar.gz of the app's data. Returns (path, size)."""
    root = share_root("nas")
    folder = os.path.join(root, APP_BACKUP_DIR, app)
    os.makedirs(folder, exist_ok=True)
    out = os.path.join(folder, f"{app}-{datetime.now():%Y-%m-%d}.tar.gz")
    tmp = out + ".part"
    try:
        if app == "vaultwarden":
            data = os.path.join(APPS_ROOT, app, "data")
            docker("exec", app, "/vaultwarden", "backup", timeout=60)   # a consistent copy of the live database
            snaps = sorted(f for f in os.listdir(data) if re.match(r"db_\d+_\d+\.sqlite3$", f))
            with tarfile.open(tmp, "w:gz") as t:
                for name in os.listdir(data):
                    if name.startswith("db.sqlite3") or name == "icon_cache" or (name in snaps and name != snaps[-1]) or name.startswith("tmp"):
                        continue
                    t.add(os.path.join(data, name), arcname=name)
            for s_ in snaps:
                os.remove(os.path.join(data, s_))
        elif app == "minecraft":
            saved = False
            try:
                rcon("save-off")
                rcon("save-all", "flush")
                saved = True
                time.sleep(2)
            except Exception:  # noqa
                pass
            try:
                with tarfile.open(tmp, "w:gz") as t:
                    t.add(os.path.join(APPS_ROOT, app, "data"), arcname="data",
                          filter=_tar_filter({"libraries", "versions", "cache", "logs", ".cache", "bundler", "crash-reports"}))
            finally:
                if saved:
                    rcon("save-on")
        elif app == "homeassistant":
            # its files belong to root inside the container: let the container pack them
            with open(tmp, "wb") as f:
                p = subprocess.run(["docker", "exec", app, "tar", "czf", "-", "-C", "/config", "--exclude=./backups",
                                    "--exclude=./home-assistant_v2.db*", "--exclude=./*.log*", "--exclude=./tts", "--exclude=./deps", "."],
                                   stdout=f, stderr=subprocess.PIPE, timeout=600)
            if p.returncode not in (0, 1):   # 1 = "file changed as we read it", fine
                raise RuntimeError(p.stderr.decode(errors="replace").strip()[-200:])
        if app == "vaultwarden":
            os.chmod(tmp, 0o600)   # holds the server's signing key
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    keep = SETTINGS["apps"]["keep"]
    olds = sorted(f for f in os.listdir(folder) if f.startswith(app + "-") and f.endswith(".tar.gz"))
    for f in olds[:-keep]:
        os.remove(os.path.join(folder, f))
    return out, os.path.getsize(out)


def backup_apps(trigger="auto"):
    if APP_STATE["backup_running"]:
        return
    APP_STATE["backup_running"] = True
    failed = []
    try:
        for app in APPS:
            if not os.path.isdir(os.path.join(APPS_ROOT, app)) or (containers().get(app) or {}).get("state") != "running":
                continue
            try:
                path, size = backup_app(app)
                APP_STATE["last"][app] = {"t": time.time(), "ok": True, "size": size, "file": os.path.basename(path)}
            except Exception as e:  # noqa
                APP_STATE["last"][app] = {"t": time.time(), "ok": False, "msg": str(e)[:200]}
                failed.append(f"{APPS[app]['name']}: {str(e)[:100]}")
        write_json_file(APP_STATE_FILE, {"last": APP_STATE["last"]})
        USAGE_CACHE.pop("nas", None)
    finally:
        APP_STATE["backup_running"] = False
    if failed:
        send_alert("An app backup failed", "\n".join(failed), "warn")


def apps_loop():
    time.sleep(90)
    while True:
        try:
            cfg = SETTINGS["apps"]
            today = datetime.now().strftime("%Y-%m-%d")
            if APP_STATE.get("pruned") != today:   # once a day: old network samples, expired clipboard items
                net_prune()
                clip_prune()
                APP_STATE["pruned"] = today
            if cfg["backup"] and datetime.now().hour >= cfg["hour"] and APP_STATE.get("day") != today:
                done_today = all(time.strftime("%Y-%m-%d", time.localtime((APP_STATE["last"].get(a) or {}).get("t", 0))) == today
                                 for a in APPS if os.path.isdir(os.path.join(APPS_ROOT, a)))
                if not done_today:
                    backup_apps()
                APP_STATE["day"] = today
        except Exception as e:  # noqa
            print(f"[nas-web] apps: {e}", flush=True)
        time.sleep(300)


# ------------------------------------------------------------------ the Home page
def home_data(user, is_admin):
    now = time.time()
    out = {"t": now, "admin": is_admin}
    if is_admin:
        last = HISTORY[-1] if HISTORY else {}
        mem = psutil.virtual_memory()
        nas = share_info("nas")
        out["server"] = {"cpu": last.get("cpu"), "temp": last.get("temp"), "mem": mem.percent, "uptime": now - psutil.boot_time(),
                         "nas_free": nas.get("free"), "nas_used": nas.get("content") if nas.get("on_system_disk") else nas.get("used"),
                         "alerts": [{"title": a["title"], "level": a["level"], "t": a["t"]} for a in ASTATE["active"].values()],
                         "spark": [[s["t"], s["cpu"]] for s in list(HISTORY)[-120::4]]}
        out["backup"] = {"last_ok": BSTATE.get("last_ok"), "usb": mounted("usb"), "enabled": SETTINGS["backup"]["enabled"]}
        inet = internet_summary()
        out["internet"] = {k: inet[k] for k in ("now", "outage", "uptime", "last_ok", "week", "spark", "speed_running", "avg7")}
        devs = device_list()
        on = [d for d in devs if d["online"]]
        out["devices"] = {"online": len(on), "total": len(devs), "new": [d for d in devs if d["new"]][:5],
                          "list": [{k: d[k] for k in ("label", "kind", "ip", "mac", "self")} for d in on][:24], "scan_t": NET["scan_t"]}
        out["adguard"] = adguard_summary()
        out["apps"] = apps_status()["apps"]
    with CLIP_COND:
        box = clip_box(user)
        out["clip"] = {"count": len(box["items"]), "last": box["items"][0] if box["items"] else None,
                       "note": len(box["note"].get("text") or "")}
    with read_db() as db:
        r = db.execute("SELECT count(*) FROM items WHERE user=? AND read_at IS NULL", (user,)).fetchone()
        latest = db.execute("SELECT id, title, site, image FROM items WHERE user=? AND read_at IS NULL AND status='ok' "
                            "ORDER BY added DESC LIMIT 3", (user,)).fetchall()
    out["reading"] = {"unread": r[0], "latest": [dict(x) for x in latest]}
    with DL_LOCK:
        mine = [dl_public(j) for j in DL["jobs"] if j["user"] == user]
    out["downloads"] = {"active": [j for j in mine if j["status"] in LIVE][:4],
                        "done24": sum(1 for j in mine if j["status"] == "done" and (j.get("finished") or 0) > now - 86400)}
    ws = [w for w in WATCHES.values() if w["user"] == user]
    out["watch"] = {"count": len(ws), "errors": sum(1 for w in ws if w.get("status") == "error"),
                    "recent": sorted(({"id": w["id"], "name": w["name"], "changed": w["changed"]} for w in ws if (w.get("changed") or 0) > now - 3 * 86400),
                                     key=lambda x: -x["changed"])[:4]}
    return out


class HomeHandler:
    def get_home(self):
        if self.guest:
            return self.err(403, "not for guests")
        self.send_json(home_data(self.user, self.is_admin))

    def get_admin_apps(self):
        self.send_json(apps_status(detail=True))

    def post_admin_apps(self):
        d = self.read_json()
        op, app = d.get("op"), d.get("app")
        if op == "backup":
            threading.Thread(target=backup_apps, args=("manual",), daemon=True).start()
            time.sleep(0.3)
            return self.send_json(apps_status(detail=True))
        if op == "settings":
            cfg = SETTINGS["apps"]
            if "backup" in d:
                cfg["backup"] = bool(d["backup"])
            if "keep" in d:
                cfg["keep"] = max(1, min(90, int(d["keep"])))
            save_settings()
            return self.send_json(apps_status(detail=True))
        if app not in APPS:
            return self.err(404, "unknown app")
        try:
            if op in ("start", "stop", "restart"):
                docker(op, app, timeout=120)
                _CACHE.pop("containers", None)
                log(self.user, self.ip, f"app-{op}", app)
            elif op == "signups" and app == "vaultwarden":
                set_vault_signups(bool(d.get("on")))
                log(self.user, self.ip, "app-settings", f"vaultwarden signups {'on' if d.get('on') else 'off'}")
            elif op in ("whitelist_add", "whitelist_remove") and app == "minecraft":
                name = str(d.get("name") or "").strip()
                if not re.fullmatch(r"\w{3,16}", name):
                    return self.err(400, "Minecraft names are 3–16 letters, digits or _")
                msg = rcon("whitelist", "add" if op == "whitelist_add" else "remove", name)
                log(self.user, self.ip, "minecraft-whitelist", f"{op[10:]} {name}")
                if "not exist" in msg.lower() or "couldn't" in msg.lower():
                    return self.err(400, msg)
            elif op == "op" and app == "minecraft":
                name = str(d.get("name") or "").strip()
                if not re.fullmatch(r"\w{3,16}", name):
                    return self.err(400, "Minecraft names are 3–16 letters, digits or _")
                rcon("op" if d.get("on", True) else "deop", name)
            else:
                return self.err(400, "unknown op")
        except (RuntimeError, subprocess.SubprocessError, OSError) as e:
            return self.err(500, str(e))
        time.sleep(0.5)
        _CACHE.pop("containers", None)
        _CACHE.pop("mc", None)
        self.send_json(apps_status(detail=True))


__all__ = [n for n in dir() if not n.startswith("__")]
