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
    "minecraft": {"name": "Minecraft", "what": "Java edition server (Paper)", "game_port": 25565, "map_port": 4443, "icon": "cube"},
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


ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*\x07")


RCON_NOISE = re.compile(r"Thread RCON Client \S+ (started|shutting down)$")   # one pair per rcon-cli call (the page polls the whitelist)


def mc_log(tail=300):
    """The server console's last lines as [[unix time, text], ...] (docker keeps the container's output)."""
    # bytes, not text=True: universal newlines would turn the console's \r redraws into extra lines
    p = subprocess.run(["docker", "logs", "--timestamps", "--tail", str(tail), "minecraft"], capture_output=True, timeout=15)
    if p.returncode != 0:
        raise RuntimeError((p.stderr.decode(errors="replace").strip() or "docker logs failed").splitlines()[-1])
    out = []
    for raw in (p.stdout + p.stderr).decode(errors="replace").split("\n"):
        ts, _, text = raw.partition(" ")
        text = ANSI_RE.sub("", text.rstrip("\r").rsplit("\r", 1)[-1]).rstrip()   # the console redraws its "> " prompt with \r
        if not text or text.startswith(">") or RCON_NOISE.search(text):
            continue
        try:
            t = datetime.fromisoformat(ts[:26].rstrip("Z") + "+00:00").timestamp()
        except ValueError:
            t = 0
        out.append([t, text])
    out.sort(key=lambda x: x[0])
    return out[-tail:]


# ------------------------------------------------------------------ console tab-completion
# RCON has no completion, so it's built from `minecraft:help` (every command's usage, plugins
# included) plus player names: literals in the usage are offered as they are, <arguments> get
# players or a known list of values.
MC_ARG_VALUES = {
    "gamemode": ["survival", "creative", "adventure", "spectator"],
    "difficulty": ["peaceful", "easy", "normal", "hard"],
    "weather": ["clear", "rain", "thunder"],
    "time": ["day", "noon", "night", "midnight"],
    "value": ["true", "false"],
}
MC_PLAYER_ARGS = re.compile(r"target|player|victim|destination|name", re.I)
MC_PLAYER_CMDS = {"tpa", "tpahere", "tp", "tphere", "tpo", "tpohere", "tpoffline", "co", "msg", "tell", "w", "kick", "ban", "op", "deop", "pardon"}
MC_GREEDY = re.compile(r"message|reason|args|action", re.I)


def _mc_help(cmd=""):
    def get():
        out = ANSI_RE.sub("", rcon("minecraft:help", cmd) if cmd else rcon("minecraft:help"))
        out = re.sub(r"§.", "", out)
        pat = r"/(?=" + re.escape(cmd) + r"(?: |$))" if cmd else r"/(?=[\w:?.-]+(?: |$|/))"
        return [u.strip() for u in re.split(pat, out) if u.strip()]
    return cached(f"mchelp:{cmd}", 600, get)


def _usage_tokens(u):
    """'time query (time|<timeline>|gametime)' -> [['time'], ['query'], ['time', '<timeline>', 'gametime']]"""
    toks, depth, cur = [], 0, ""
    for ch in u:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        if ch == " " and depth == 0:
            toks.append(cur)
            cur = ""
        else:
            cur += ch
    if cur:
        toks.append(cur)
    return [[a for a in re.sub(r"^[(\[]|[)\]]$", "", t).split("|") if a] or [t] for t in toks]


def _mc_players():
    names = set(mc_status().get("names") or [])
    try:
        with open(os.path.join(APPS_ROOT, "minecraft", "data", "whitelist.json")) as f:
            names |= {p["name"] for p in json.load(f)}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return sorted(names, key=str.lower)


def mc_complete(line):
    """Suggestions for the word being typed, the full line each one makes, and usage hints."""
    line = line.lstrip("/")
    words = line.split(" ")
    part, done = words[-1], words[:-1]
    if not done:
        cmds = sorted({u.split(" ")[0] for u in _mc_help() if " -> " not in u})
        if ":" not in part:
            cmds = [c for c in cmds if ":" not in c]
        sug = [c for c in cmds if c.lower().startswith(part.lower())]
        return {"from": 0, "suggestions": sug[:60], "hints": []}
    cmd = done[0].lower()
    usages = [u for u in _mc_help(cmd) if u.split(" ")[0].lower() == cmd]
    sug, hints = [], []
    for u in usages:
        toks = _usage_tokens(u)[1:]
        ok = True
        for i, w in enumerate(done[1:]):
            if i >= len(toks):
                ok = toks and any(a.startswith("<") and re.search(r"message|reason|args|action", a) for a in toks[-1])
                break
            alts = toks[i]
            if not any(a.startswith("<") or a.lower() == w.lower() for a in alts):
                ok = False
                break
        if not ok:
            continue
        i = len(done) - 1
        if i >= len(toks):
            if toks and any(a.startswith("<") and MC_GREEDY.search(a) for a in toks[-1]):
                hints.append(u)   # free text (say, kick reason, plugin args): nothing to suggest
            continue
        if not any(a.startswith("<") or a.lower().startswith(part.lower()) for a in toks[i]):
            continue
        hints.append(u)
        for a in toks[i]:
            if a.startswith("<"):
                key = a.strip("<>").lower()
                if key == "args":
                    vals = _mc_players() if cmd.split(":")[-1] in MC_PLAYER_CMDS else []
                else:
                    vals = MC_ARG_VALUES.get(key) or (["@a", "@p", "@s", "@r", *_mc_players()] if MC_PLAYER_ARGS.search(key) else [])
                sug += vals
            else:
                sug.append(a)
    seen, out = set(), []
    for x in sug:
        if x.lower().startswith(part.lower()) and x not in seen:
            seen.add(x)
            out.append(x)
    return {"from": len(" ".join(done)) + 1, "suggestions": out[:60], "hints": sorted(set(hints))[:6]}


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


def mc_whitelist_on():
    """Live state from server.properties (the game rewrites it on /whitelist on|off)."""
    try:
        with open(os.path.join(APPS_ROOT, "minecraft", "data", "server.properties")) as f:
            m = re.search(r"^white-list=(\w+)", f.read(), re.M)
        return bool(m) and m.group(1).lower() == "true"
    except OSError:
        return None


def set_mc_whitelist(on):
    """Flip it live over rcon (no restart, friends stay online), and in compose.yml so the image's
    startup script doesn't put it back the next time the container is recreated."""
    rcon("whitelist", "on" if on else "off")
    path = os.path.join(APPS_ROOT, "minecraft", "compose.yml")
    with open(path) as f:
        s = f.read()
    v = "true" if on else "false"
    for key in ("ENABLE_WHITELIST", "ENFORCE_WHITELIST"):
        s = re.sub(rf'^(\s*{key}:\s*)"?\w+"?', rf'\g<1>"{v}"', s, flags=re.M)
    with open(path, "w") as f:
        f.write(s)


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
    if a.get("map_port") and host and os.path.isdir(os.path.join(APPS_ROOT, app, "data", "plugins", "BlueMap")):
        out["map"] = f"https://{host}/map/"   # BlueMap's web map, through proxy.py (also still on :{map_port})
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
              "backup": APP_STATE["last"].get(key), "always_on": bool(SETTINGS["always_on"].get(key)) if key == "minecraft" else None}
        if key == "minecraft" and it["state"] == "running":
            it["mc"] = mc_status()
            if detail:
                try:
                    it["forceloaded"] = len(mc_forceloaded())
                    cfg = SETTINGS["always_on"].get("minecraft")
                    it["keep_area"] = cfg.get("area") if isinstance(cfg, dict) else None
                except Exception:  # noqa
                    pass
                it["whitelist_on"] = mc_whitelist_on()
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


# Minecraft "always on": the container is kept running, and since 1.21.9 the world loads no chunks
# at all while nobody is online, so a square around world spawn is force-loaded (as spawn chunks used
# to be). Chunks force-loaded by hand in the game stay loaded as they always do.
KEEP_RADIUS = 2   # chunks around the spawn chunk: 5 x 5, the old default spawn chunk area


def mc_spawn():
    """World spawn (x, z) from level.dat: the "spawn" compound's "pos" int array (1.21.9+), else
    the older SpawnX / SpawnZ ints."""
    import gzip
    with gzip.open(os.path.join(APPS_ROOT, "minecraft", "data", "world", "level.dat")) as f:
        d = f.read()
    i = d.find(b"\x0a\x00\x05spawn")
    j = d.find(b"\x0b\x00\x03pos", i) if i >= 0 else -1
    if j >= 0 and struct.unpack(">i", d[j + 6:j + 10])[0] == 3:
        x, _, z = struct.unpack(">3i", d[j + 10:j + 22])
        return x, z
    out = []
    for k in (b"SpawnX", b"SpawnZ"):
        j = d.find(b"\x03\x00\x06" + k)
        out.append(struct.unpack(">i", d[j + 9:j + 13])[0] if j >= 0 else 0)
    return tuple(out)


def keep_area():
    x, z = mc_spawn()
    cx, cz, r = x >> 4, z >> 4, KEEP_RADIUS
    return [(cx - r) * 16, (cz - r) * 16, (cx + r) * 16 + 15, (cz + r) * 16 + 15]


def mc_forceloaded():
    """Chunks force-loaded in the overworld, as [x, z] chunk coordinates."""
    out = ANSI_RE.sub("", rcon("forceload", "query"))
    return [[int(a), int(b)] for a, b in re.findall(r"\[(-?\d+),\s*(-?\d+)\]", out.split(":", 1)[-1])]


def mc_keep_loaded():
    """Make sure the spawn square is force-loaded (and move it if the world spawn moved)."""
    cfg = SETTINGS["always_on"].get("minecraft")
    cfg = cfg if isinstance(cfg, dict) else {"on": True}   # older settings stored plain True
    area = keep_area()
    old = cfg.get("area")
    if old and old != area:
        rcon("forceload remove " + " ".join(map(str, old)))
    if "is not marked" in ANSI_RE.sub("", rcon(f"forceload query {area[0] + 8 + KEEP_RADIUS * 16} {area[1] + 8 + KEEP_RADIUS * 16}")) or old != area:
        rcon("forceload add " + " ".join(map(str, area)))
    if old != area:
        cfg["area"] = area
        SETTINGS["always_on"]["minecraft"] = cfg
        save_settings()


def set_always_on(app, on):
    running = (containers().get(app) or {}).get("state") == "running"
    if on:
        SETTINGS["always_on"][app] = {"on": True}
        save_settings()
        docker("update", "--restart", "always", app, timeout=30)
        if not running:
            docker("start", app, timeout=120)
        elif app == "minecraft":
            try:
                mc_keep_loaded()
            except (RuntimeError, subprocess.SubprocessError, OSError):
                pass   # still starting up: the keeper does it within a minute
    else:
        cfg = SETTINGS["always_on"].pop(app, None) or {}
        save_settings()
        docker("update", "--restart", "unless-stopped", app, timeout=30)
        if app == "minecraft" and running and isinstance(cfg, dict) and cfg.get("area"):
            try:
                rcon("forceload remove " + " ".join(map(str, cfg["area"])))
            except (RuntimeError, subprocess.SubprocessError, OSError):
                pass


def keeper_loop():
    """Apps marked "always on": put back the restart policy (a `docker compose up` resets it to the
    compose file's), start the container if it stopped, and keep Minecraft's spawn square loaded."""
    time.sleep(60)
    while True:
        try:
            want = [a for a, on in SETTINGS["always_on"].items() if on and a in APPS]
            if want:
                _CACHE.pop("containers", None)
                cs = containers()
                for app in want:
                    c = cs.get(app)
                    if not c:
                        continue
                    try:
                        if docker("inspect", "--format", "{{.HostConfig.RestartPolicy.Name}}", app, timeout=10).strip() != "always":
                            docker("update", "--restart", "always", app, timeout=30)
                        if c["state"] in ("exited", "created", "dead"):
                            docker("start", app, timeout=120)
                            _CACHE.pop("containers", None)
                            log("system", "", "app-keeper", f"{app} was {c['state']}, started it")
                        elif app == "minecraft" and c["state"] == "running" and (mc_status() or {}).get("up"):
                            mc_keep_loaded()
                    except (RuntimeError, subprocess.SubprocessError, OSError) as e:
                        print(f"[nas-web] keeper {app}: {e}", flush=True)
        except Exception as e:  # noqa
            print(f"[nas-web] keeper: {e}", flush=True)
        time.sleep(60)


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

    # The Minecraft console is unlocked once per sign-in session with a passkey; after that it stays
    # open (no more prompts) until the session ends: sign-out, expiry, or "sign out everywhere".
    def mc_console_ok(self):
        if self.sess and self.sess.get("mc_console"):
            return True
        self.send_json({"error": "unlock the console with your passkey", "mc_locked": True}, 403)
        return False

    def post_admin_mc_unlock(self):
        if self.sess and self.sess.get("mc_console"):
            return self.send_json({"ok": True})
        if not self.has_passkeys():
            return self.err(403, "The console needs a passkey. Add one in Settings → Passkeys (on the https address) first.")
        if not self.https:
            return self.err(403, "Passkeys only work on the secure https address. Open the NAS that way to unlock the console.")
        if not (self.sess and time.time() - self.sess.get("pk", 0) < ONCE_TTL):
            return self.send_json({"error": "confirm with a passkey to unlock the console", "reauth": True, "passkey": True, "password": False}, 403)
        self.sess["mc_console"] = time.time()
        save_sessions()
        log(self.user, self.ip, "minecraft-console-unlock")
        self.send_json({"ok": True})

    def get_admin_mc_console(self):
        if not self.mc_console_ok():
            return
        c = containers().get("minecraft") or {}
        try:
            lines = mc_log(int(self.query().get("tail", 300)) if self.query().get("tail", "").isdigit() else 300)
        except (RuntimeError, subprocess.SubprocessError, OSError) as e:
            return self.err(500, str(e))
        self.send_json({"state": c.get("state") or "missing", "lines": lines, "now": time.time()})

    def post_admin_mc_console(self):
        """A console command. Exempt from the every-10-minutes admin passkey check: the unlock above covers it."""
        if not self.mc_console_ok():
            return
        cmd = str(self.read_json().get("cmd") or "").strip().lstrip("/").strip()
        if not cmd or len(cmd) > 256 or any(c in cmd for c in "\r\n\x00"):
            return self.err(400, "type one command, up to 256 characters")
        t = time.time()
        try:
            reply = ANSI_RE.sub("", rcon(cmd))
        except (RuntimeError, subprocess.SubprocessError, OSError) as e:
            return self.err(500, str(e))
        log(self.user, self.ip, "minecraft-console", cmd[:120])
        _CACHE.pop("mc", None)
        self.send_json({"t": t, "cmd": cmd, "reply": reply})

    def get_admin_mc_complete(self):
        if not self.mc_console_ok():
            return
        try:
            self.send_json(mc_complete(self.query().get("line", "")[:300]))
        except (RuntimeError, subprocess.SubprocessError, OSError) as e:
            self.err(500, str(e))

    def get_admin_apps(self):
        self.send_json({**apps_status(detail=True), "mc_unlocked": bool(self.sess and self.sess.get("mc_console"))})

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
            if op == "always_on" and app == "minecraft":
                on = bool(d.get("on"))
                set_always_on(app, on)
                log(self.user, self.ip, "app-settings", f"{app} always on {'on' if on else 'off'}")
            elif op in ("start", "stop", "restart"):
                if op == "stop" and SETTINGS["always_on"].get(app):
                    set_always_on(app, False)   # a deliberate stop wins; otherwise the keeper restarts it
                docker(op, app, timeout=120)
                _CACHE.pop("containers", None)
                log(self.user, self.ip, f"app-{op}", app)
            elif op == "signups" and app == "vaultwarden":
                set_vault_signups(bool(d.get("on")))
                log(self.user, self.ip, "app-settings", f"vaultwarden signups {'on' if d.get('on') else 'off'}")
            elif op == "whitelist" and app == "minecraft":
                on = bool(d.get("on"))
                set_mc_whitelist(on)
                log(self.user, self.ip, "app-settings", f"minecraft whitelist {'on' if on else 'off'}")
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
