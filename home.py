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


# ------------------------------------------------------------------ Minecraft worlds (the Hub plugin)
# One server, several worlds side by side: the lobby everyone arrives in, the survival world (the
# server's main world, with its nether and end), the PvP arena and any world made here. The Hub
# plugin owns them: each world group has its own inventories, each world an access list and an
# "always on". The plugin writes its state to plugins/Hub/*.json; changes go to it over RCON.
MC_DIR = os.path.join(APPS_ROOT, "minecraft")
MC_DATA = os.path.join(MC_DIR, "data")
HUB_DIR = os.path.join(MC_DATA, "plugins", "Hub")
MC_DIMS = os.path.join(MC_DATA, "world", "dimensions", "minecraft")   # Paper 26 keeps every world here
MC_WORLD_TYPES = ("normal", "flat", "large_biomes", "amplified", "void")
MC_MODES = ("survival", "creative", "adventure")
MC_WORLD_NAME = re.compile(r"[A-Za-z0-9_-]{1,32}")
MC_NAME = re.compile(r"\.?\w{3,16}")                     # Java names; Bedrock ones get a "." in front
MC_SKINS_FILE = os.path.join(DATA, "mc-skins.json")
MC_HEADS = os.path.join(DATA, "mc-heads")
MC_MAPS = os.path.join(DATA, "mc-maps")                  # pictures of the arena maps (the plugin's renderer)
KIND_ORDER = {"lobby": 0, "survival": 1, "arena": 2, "custom": 3}


def compose_env(path, key, value):
    """Set (or with value None, remove) one environment variable in a compose file."""
    with open(path) as f:
        s = f.read()
    line = re.compile(rf"^[ \t]*{key}:.*\n", re.M)
    if value is None:
        s = line.sub("", s)
    else:
        v = json.dumps(str(value))
        if line.search(s):
            s = line.sub(lambda m: re.match(r"[ \t]*", m.group(0)).group(0) + f"{key}: {v}\n", s, count=1)
        else:
            m = re.search(r"^([ \t]*)EULA:.*\n", s, re.M)
            if not m:
                raise RuntimeError("compose.yml has no environment block")
            s = s[:m.end()] + f"{m.group(1)}{key}: {v}\n" + s[m.end():]
    with open(path, "w") as f:
        f.write(s)


def _dir_size(p):
    n = 0
    for root, _, files in os.walk(p):
        for f in files:
            try:
                n += os.lstat(os.path.join(root, f)).st_size
            except OSError:
                pass
    return n


def hub_cfg():
    return read_json_file(os.path.join(HUB_DIR, "worlds.json"), {}) or {}


def hub_live():
    live = read_json_file(os.path.join(HUB_DIR, "hub.json"), None)
    return live if live and time.time() - live.get("t", 0) < 30 else None


def mc_world_dirs(name, kind):
    return [os.path.join(MC_DIMS, d) for d in (("overworld", "the_nether", "the_end") if kind == "survival" else (name.lower(),))]


def mc_sizes(cfg):
    def get():
        return {n: sum(_dir_size(d) for d in mc_world_dirs(n, c.get("kind"))) for n, c in cfg.items()}
    return cached("mc_sizes", 300, get)


def hubctl(*args):
    out = ANSI_RE.sub("", rcon("hubctl", *args)).strip()
    if out.lower().startswith("error") or "Unknown or incomplete" in out or "Incorrect argument" in out:
        raise RuntimeError(out.split(":", 1)[-1].strip() or out)
    _CACHE.pop("mc_sizes", None)
    return out


def mc_hub():
    """Worlds, who's where, server tick health and the arena, for the Minecraft card."""
    cfg, live = hub_cfg(), hub_live()
    if not cfg:
        return None
    lw = {w["name"]: w for w in (live or {}).get("worlds", [])}
    sizes = mc_sizes(cfg)
    worlds = []
    for n, c in cfg.items():
        w = {k: c.get(k) for k in ("name", "title", "kind", "mode", "type", "seed", "hardcore", "restricted", "alwaysOn", "created")}
        w["allowed"] = list((c.get("allowed") or {}).values())
        w["size"] = sizes.get(n)
        l = lw.get(n) or {}
        for k in ("loaded", "players", "chunks", "entities", "time", "storm", "thunder", "difficulty"):
            if k in l:
                w[k] = l[k]
        worlds.append(w)
    worlds = [w for w in worlds if w["kind"] != "duel"]
    worlds.sort(key=lambda w: (KIND_ORDER.get(w["kind"], 9), w.get("created") or 0))
    players = (live or {}).get("players", [])
    skins = read_json_file(MC_SKINS_FILE, {})
    changed = False
    for p in players:
        if p.get("skin") and skins.get(p["uuid"]) != p["skin"]:
            skins[p["uuid"]] = p["skin"]
            changed = True
    if changed:
        write_json_file(MC_SKINS_FILE, skins)
    names = {}   # name -> uuid, for heads of people who aren't online
    for p in players:
        names[p["name"]] = p["uuid"]
    for st in (read_json_file(os.path.join(HUB_DIR, "stats.json"), {}) or {}).get("players", {}).items():
        names.setdefault(st[1].get("name"), st[0])
    return {"live": bool(live), "tps": (live or {}).get("tps"), "mspt": (live or {}).get("mspt"),
            "players": [{k: p.get(k) for k in ("name", "uuid", "world", "health")} for p in players],
            "uuids": {n: u for n, u in names.items() if n and u in skins}, "worlds": worlds, "arena": mc_arena(),
            "maps": mc_maps()}


def mc_maps():
    """The arena's maps with pictures: maps.json (written with them by the plugin's renderer)."""
    if not os.path.isdir(MC_MAPS):
        return []
    have = {f[:-4] for f in os.listdir(MC_MAPS) if f.endswith(".png")}
    listed = read_json_file(os.path.join(MC_MAPS, "maps.json"), None) or [{"id": i, "title": i.title()} for i in sorted(have)]
    return [m for m in listed if m.get("id") in have]


def mc_head(uuid):
    """A player's face (with the hat layer) as a 64 x 64 PNG, from their skin; cached on disk."""
    if not re.fullmatch(r"[0-9a-f-]{36}", uuid or ""):
        raise ValueError("bad id")
    url = read_json_file(MC_SKINS_FILE, {}).get(uuid)
    if not url or not url.startswith(("http://textures.minecraft.net/", "https://textures.minecraft.net/")):
        raise ValueError("no skin known")
    os.makedirs(MC_HEADS, exist_ok=True)
    key = re.sub(r"\W", "", url.rsplit("/", 1)[-1])[:80]
    out = os.path.join(MC_HEADS, key + ".png")
    if not os.path.exists(out):
        import io, urllib.request
        with urllib.request.urlopen(url.replace("http://", "https://"), timeout=10) as r:
            skin = Image.open(io.BytesIO(r.read())).convert("RGBA")
        face = skin.crop((8, 8, 16, 16))
        if skin.size[1] >= 64 or skin.size[0] >= 64:
            hat = skin.crop((40, 8, 48, 16))
            face.alpha_composite(hat)
        face.resize((64, 64), Image.NEAREST).save(out + ".part", "PNG")
        os.replace(out + ".part", out)
    with open(out, "rb") as f:
        return f.read()


def mc_world_delete(name):
    """Unload it in the game, then copy its folder to nas:/Backups/Apps/minecraft/deleted-worlds and remove it."""
    c = hub_cfg().get(name)
    if not c or c.get("kind") != "custom":
        raise ValueError("only worlds made here can be deleted")
    hubctl("delete", name)
    folder = os.path.join(share_root("nas"), APP_BACKUP_DIR, "minecraft", "deleted-worlds")
    os.makedirs(folder, exist_ok=True)
    out = os.path.join(folder, f"{name}-{datetime.now():%Y-%m-%d-%H%M}.tar.gz")
    for d in mc_world_dirs(name, "custom"):
        if os.path.isdir(d):
            with tarfile.open(out + ".part", "w:gz") as t:
                t.add(d, arcname=name)
            os.replace(out + ".part", out)
            shutil.rmtree(d)
    USAGE_CACHE.pop("nas", None)
    return out


def mc_arena():
    """The arena's leaderboard and live round state (the plugin's own JSON files), or None."""
    st = read_json_file(os.path.join(HUB_DIR, "stats.json"), None)
    live = read_json_file(os.path.join(HUB_DIR, "live.json"), None)
    if not st and not live:
        return None
    players = sorted((st or {}).get("players", {}).values(), key=lambda p: (-p.get("wins", 0), -(p.get("kills", 0) / max(1, p.get("deaths", 0)))))
    fresh = live if live and time.time() - live.get("t", 0) < 30 else None
    duel = read_json_file(os.path.join(HUB_DIR, "duel.json"), None)
    duel = duel if duel and time.time() - duel.get("t", 0) < 30 and duel.get("duelists") else None
    pk = sorted((p for p in (st or {}).get("players", {}).values() if p.get("parkourMs")), key=lambda p: p["parkourMs"])
    return {"rounds": (st or {}).get("rounds", 0), "live": fresh, "duel": duel,
            "top": [dict({k: p.get(k, 0) for k in ("name", "wins", "losses", "kills", "deaths", "streak", "best", "rounds", "killStreak",
                                                   "bestKillStreak", "duelWins", "duelLosses")}, rank=mc_rank(p.get("wins", 0))) for p in players[:10]],
            "kits": (st or {}).get("kits", {}),
            "parkour": [{"name": p["name"], "ms": p["parkourMs"]} for p in pk[:5]]}


MC_RANKS = ((100, "Netherite"), (60, "Diamond"), (30, "Platinum"), (15, "Gold"), (5, "Silver"), (1, "Bronze"), (0, "Unranked"))


def mc_rank(wins):
    return next(r for at, r in MC_RANKS if wins >= at)


# ------------------------------------------------------------------ Minecraft phone alerts
# The Hub plugin appends notable moments to plugins/Hub/events.jsonl; this turns the new ones into
# alerts (ntfy / e-mail, whatever the Alerts settings use).
MC_EVENTS = os.path.join(HUB_DIR, "events.jsonl")


def mc_event_text(e):
    n = e.get("name", "?")
    return {
        "join": (f"{n} joined Minecraft", f"{e.get('online', 1)} online now"),
        "rankup": (f"{n} reached {e.get('rank')}", f"PvP arena · {e.get('wins')} wins"),
        "lead": (f"{n} took the lead in the arena", f"{e.get('wins')} wins, the most of anyone"),
        "streak": (f"{n} set a kill-streak record", f"{e.get('n')} kills in a row") if e.get("record") else None,
        "duel": (f"{e.get('winner')} beat {e.get('loser')} in a duel", f"on {e.get('map')}"),
        "parkour": (f"{n} set the parkour record", f"{e.get('ms', 0) / 1000:.2f} s"),
    }.get(e.get("type"))


def mc_events_loop():
    pos, ino = None, None
    last_join = {}
    while True:
        try:
            st = os.stat(MC_EVENTS)
            if pos is None or st.st_ino != ino or st.st_size < pos:
                # first look (or the file was rotated): start at the end, nothing old gets sent
                pos = st.st_size if pos is None or st.st_ino == ino else 0
                ino = st.st_ino
            if st.st_size > pos:
                with open(MC_EVENTS, "rb") as f:
                    f.seek(pos)
                    chunk = f.read()
                pos += len(chunk)
                cfg = SETTINGS["mc_alerts"]
                for line in chunk.decode(errors="replace").splitlines():
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    kind = e.get("type")
                    if kind == "join":
                        n = e.get("name", "")
                        if not cfg.get("joins") or n.lower() in {x.lower() for x in cfg.get("ignore", [])} or time.time() - last_join.get(n, 0) < 1200:
                            continue
                        last_join[n] = time.time()
                    elif not cfg.get("highlights"):
                        continue
                    text = mc_event_text(e)
                    if text:
                        send_alert(*text, "ok", tags="video_game")
        except FileNotFoundError:
            pos, ino = 0, None
        except Exception as e:  # noqa
            print(f"[nas-web] minecraft events: {e}", flush=True)
        time.sleep(15)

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
                it["whitelist_on"] = mc_whitelist_on()
                try:
                    wl = rcon("whitelist", "list")
                    names = wl.split(":", 1)[1] if ":" in wl else ""
                    it["whitelist"] = [n.strip() for n in re.split(r",|\band\b", names) if n.strip()]
                except Exception:  # noqa
                    it["whitelist"] = None
        if key == "minecraft" and detail:
            it["hub"] = mc_hub()
            it["mc_alerts"] = SETTINGS["mc_alerts"]
            it["world_types"] = list(MC_WORLD_TYPES)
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


# "Always on" keeps an app's container running (and starting with the Pi). For Minecraft that's on
# when any world is "always on"; which chunks stay loaded is the Hub plugin's business, per world.
def set_always_on(app, on):
    running = (containers().get(app) or {}).get("state") == "running"
    if on:
        SETTINGS["always_on"][app] = {"on": True}
        save_settings()
        docker("update", "--restart", "always", app, timeout=30)
        if not running:
            docker("start", app, timeout=120)
    else:
        SETTINGS["always_on"].pop(app, None)
        save_settings()
        docker("update", "--restart", "unless-stopped", app, timeout=30)


def mc_sync_always_on():
    """Minecraft's container is "always on" exactly when some world is."""
    want = any(c.get("alwaysOn") for c in hub_cfg().values())
    if want != bool(SETTINGS["always_on"].get("minecraft")):
        set_always_on("minecraft", want)


def keeper_loop():
    """Apps marked "always on": put back the restart policy (a `docker compose up` resets it to the
    compose file's) and start the container if it stopped."""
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

    def send_png(self, data, max_age=3600):
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", f"private, max-age={max_age}")
        self.end_headers()
        self.wfile.write(data)

    def get_admin_mc_head(self):
        try:
            self.send_png(mc_head(self.query().get("u", "")), 86400)
        except Exception as e:  # noqa
            self.err(404, str(e)[:100])

    def get_admin_mc_mapimg(self):
        mid = self.query().get("id", "")
        p = os.path.join(MC_MAPS, mid + ".png")
        if not re.fullmatch(r"[a-z0-9_-]{1,32}", mid) or not os.path.isfile(p):
            return self.err(404, "no such map")
        with open(p, "rb") as f:
            self.send_png(f.read(), 86400)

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
            elif op == "mc_alerts" and app == "minecraft":
                cfg = SETTINGS["mc_alerts"]
                for k in ("joins", "highlights"):
                    if k in d:
                        cfg[k] = bool(d[k])
                if "ignore" in d:
                    names = [str(n).strip() for n in (d.get("ignore") or []) if MC_NAME.fullmatch(str(n).strip())]
                    cfg["ignore"] = names[:20]
                save_settings()
            elif op == "arena_map" and app == "minecraft":
                mid = str(d.get("map") or "")
                if not re.fullmatch(r"[a-z0-9_-]{1,32}", mid):
                    return self.err(400, "unknown map")
                out = ANSI_RE.sub("", rcon("pvp", "map", mid))
                if "next map" not in out:
                    return self.err(400, out.strip() or "unknown map")
                log(self.user, self.ip, "minecraft-arena", f"next map {mid}")
            elif op.startswith("world_") and app == "minecraft":
                name = str(d.get("name") or "")
                cfg = hub_cfg()
                if op != "world_create" and name not in cfg:
                    return self.err(404, "no such world")
                if op == "world_access":
                    hubctl("access", name, "invite" if d.get("invite") else "open")
                elif op in ("world_allow", "world_disallow"):
                    who = str(d.get("player") or "").strip()
                    if not MC_NAME.fullmatch(who):
                        return self.err(400, "Minecraft names are 3–16 letters, digits or _")
                    hubctl("allow" if op == "world_allow" else "disallow", name, who)
                elif op == "world_alwayson":
                    hubctl("alwayson", name, "on" if d.get("on") else "off")
                    mc_sync_always_on()
                elif op == "world_title":
                    title = " ".join(str(d.get("title") or "").split())[:32]
                    if not title:
                        return self.err(400, "give it a name")
                    hubctl("title", name, title)
                elif op == "world_create":
                    name = name.strip()
                    typ, mode, seed = str(d.get("type") or "normal"), str(d.get("mode") or "survival"), str(d.get("seed") or "").strip()
                    if not MC_WORLD_NAME.fullmatch(name) or name.lower() in {k.lower() for k in cfg} | {"world", "world_nether", "world_the_end"}:
                        return self.err(400, "Pick another name: 1–32 letters, digits, - or _")
                    if typ not in MC_WORLD_TYPES or mode not in MC_MODES or len(seed) > 64 or any(ch in seed for ch in "\r\n\0"):
                        return self.err(400, "unknown world type or game mode")
                    hubctl("create", name, typ, mode, *(["hardcore"] if d.get("hardcore") else []), *([seed] if seed else []))
                    title = " ".join(str(d.get("title") or "").split())[:32]
                    if title and title != name:
                        hubctl("title", name, title)
                elif op == "world_delete":
                    try:
                        out = mc_world_delete(name)
                    except ValueError as e:
                        return self.err(400, str(e))
                    log(self.user, self.ip, "minecraft-world", f"delete {name} (copy in {os.path.basename(out)})")
                else:
                    return self.err(400, "unknown op")
                if op != "world_delete":
                    log(self.user, self.ip, "minecraft-world", f"{op[6:]} {name} {d.get('player') or d.get('on', '') or ''}".strip())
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
