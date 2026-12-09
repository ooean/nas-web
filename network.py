"""The home network: devices on the LAN (names, vendors, new-device alerts, Wake-on-LAN), internet
health (a check every 30 s, outages, regular speed tests) and the ad blocker's numbers.

Devices live in DATA/devices.json (MAC -> record); connectivity samples, outages and speed tests
in DATA/network.db. Nothing here needs root: the scan pings every address on the LAN (which also
fills the kernel's neighbour table with MAC addresses) and reads `ip neigh`."""
from core import *  # noqa: F401,F403
from system import *  # noqa: F401,F403
from alerts import *  # noqa: F401,F403
import concurrent.futures
import http.client
import sqlite3
import statistics

DEVICES_FILE = os.path.join(DATA, "devices.json")
DEVICES = read_json_file(DEVICES_FILE, {})   # mac -> {mac, ip, name, auto, vendor, kind, first, last, online, known, sessions, aliases}
NET_DB = os.path.join(DATA, "network.db")
NET = {"scan_t": 0, "scanning": False, "now": None, "speed_running": False, "speed_next": 0, "outage": None,
       "iface": None, "gateway": None}
NET_LOCK = threading.Lock()
SCAN_EVERY = 300
CHECK_EVERY = 30
KEEP_NET = 90 * 86400
SPEED_HOST = "speed.cloudflare.com"
ADGUARD_CREDS = os.path.expanduser("~/.config/adguard-admin.txt")


def save_devices():
    write_json_file(DEVICES_FILE, DEVICES)


def net_db():
    db = sqlite3.connect(NET_DB, timeout=10)
    return db


def init_net_db():
    with net_db() as db:
        db.execute("PRAGMA journal_mode=WAL")
        # one row per minute: share of checks that reached the internet, median latency, router reachable
        db.execute("CREATE TABLE IF NOT EXISTS checks (t INTEGER PRIMARY KEY, up REAL, ms REAL, gw REAL, n INTEGER)")
        db.execute("CREATE TABLE IF NOT EXISTS outages (start REAL PRIMARY KEY, end REAL, cause TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS speed (t REAL PRIMARY KEY, down REAL, up REAL, ping REAL, "
                   "jitter REAL, colo TEXT, err TEXT, trigger TEXT)")
    try:
        os.chmod(NET_DB, 0o600)
    except OSError:
        pass


init_net_db()


# ------------------------------------------------------------------ the LAN
def lan_info():
    """(interface, gateway, local address, prefix length) of the preferred default route."""
    try:
        routes = json.loads(subprocess.run(["ip", "-j", "-4", "route", "show", "default"], capture_output=True,
                                           text=True, timeout=5).stdout or "[]")
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    routes = [r for r in routes if r.get("dev") and r.get("gateway") and not r["dev"].startswith(("tailscale", "docker", "br-", "veth"))]
    if not routes:
        return None
    r = min(routes, key=lambda r: r.get("metric", 0))
    try:
        addrs = json.loads(subprocess.run(["ip", "-j", "-4", "addr", "show", "dev", r["dev"]], capture_output=True,
                                          text=True, timeout=5).stdout or "[]")
        a = next(ai for x in addrs for ai in x.get("addr_info", []) if ai.get("family") == "inet")
    except (OSError, ValueError, StopIteration, subprocess.SubprocessError):
        return None
    return r["dev"], r["gateway"], a["local"], a["prefixlen"]


def ping(ip, timeout=1, dev=None, count=1):
    """Round-trip time in ms, or None. Uses the system ping (allowed for normal users)."""
    cmd = ["ping", "-n", "-q", "-c", str(count), "-W", str(timeout)]
    if count > 1:
        cmd += ["-i", "0.2"]
    if dev:
        cmd += ["-I", dev]
    try:
        p = subprocess.run(cmd + [ip], capture_output=True, text=True, timeout=timeout * count + 3)
    except (OSError, subprocess.SubprocessError):
        return None
    if p.returncode != 0:
        return None
    m = re.search(r"= ([\d.]+)/([\d.]+)/([\d.]+)/([\d.]+)", p.stdout)
    return float(m.group(2)) if m else 0.0


def ping_stats(ip, count=5):
    """(median ms, jitter ms) from `count` pings."""
    try:
        p = subprocess.run(["ping", "-n", "-c", str(count), "-i", "0.2", "-W", "2", ip], capture_output=True, text=True, timeout=count + 5)
    except (OSError, subprocess.SubprocessError):
        return None, None
    ms = [float(x) for x in re.findall(r"time=([\d.]+)", p.stdout)]
    if not ms:
        return None, None
    jit = statistics.mean(abs(a - b) for a, b in zip(ms, ms[1:])) if len(ms) > 1 else 0.0
    return statistics.median(ms), jit


_OUI = {}


def vendor_of(mac):
    if not mac:
        return ""
    if int(mac[1], 16) & 2:   # locally administered: a phone or laptop's private Wi-Fi address
        return "Private address"
    if not _OUI:
        for path in ("/usr/share/ieee-data/oui.txt", "/usr/share/arp-scan/ieee-oui.txt"):
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    for line in f:
                        m = re.match(r"^([0-9A-F]{2})-([0-9A-F]{2})-([0-9A-F]{2})\s+\(hex\)\s+(.+)$", line.strip())
                        if m:
                            _OUI[(m.group(1) + m.group(2) + m.group(3)).lower()] = m.group(4).strip()
            except OSError:
                continue
            if _OUI:
                break
        _OUI.setdefault("", "")
    v = _OUI.get(mac.replace(":", "")[:6].lower(), "")
    # "Apple, Inc." -> "Apple"; "Samsung Electronics Co.,Ltd" -> "Samsung Electronics"
    return re.sub(r"[ ,]*(Co\.?,? ?Ltd\.?|Inc\.?|Corporation|Corp\.?|Limited|LLC|GmbH|Technologies|Technology|International|Electronics Co)\b.*$", "", v, flags=re.I).strip(" ,") or v


KIND_RULES = [
    ("phone", r"iphone|android|galaxy|pixel|phone|xiaomi|oneplus|huawei|oppo|vivo"),
    ("tablet", r"ipad|tab\b|tablet"),
    ("tv", r"\btv\b|bravia|webos|roku|chromecast|fire.?tv|apple.?tv|lg ?electronics|tizen|shield"),
    ("speaker", r"homepod|echo|sonos|nest|google ?home|alexa"),
    ("console", r"nintendo|playstation|xbox|sony interactive|switch"),
    ("printer", r"printer|canon|epson|brother|hewlett|\bhp\b|kyocera|xerox"),
    ("pi", r"raspberry"),
    ("iot", r"dyson|lg innotek|appliance|washer|aircon|fridge|espressif|tuya|shelly|sonoff|tp-?link.*(plug|bulb)|ezviz|xiaomi.*iot|wiz|philips lighting|signify|ring|wyze"),
    ("computer", r"macbook|imac|mac-?mini|desktop|laptop|\bpc\b|windows|intel|realtek|msi|asus|dell|lenovo|gigabyte|micro-star|asrock|framework"),
    ("router", r"router|gateway|iptime|tp-?link|netgear|asus.*rt|ubiquiti|mikrotik|zyxel|efm|kt|skb|lg ?u\+"),
]


def guess_kind(d, gateway):
    if d.get("ip") == gateway:
        return "router"
    text = f"{d.get('name') or ''} {d.get('auto') or ''} {d.get('vendor') or ''}".lower()
    if "private address" in text and not (d.get("name") or d.get("auto")):
        return "phone"
    for kind, rx in KIND_RULES:
        if re.search(rx, text):
            return kind
    if "apple" in text:
        return "phone" if "private" in text else "computer"
    return "device"


def adguard_creds():
    try:
        with open(ADGUARD_CREDS, encoding="utf-8") as f:
            txt = f.read()
    except OSError:
        return None
    u = re.search(r"^user:\s*(\S+)", txt, re.M)
    p = re.search(r"^password:\s*(.+)$", txt, re.M)
    url = re.search(r"^URL:\s*(\S+)", txt, re.M)
    if not (u and p):
        return None
    return {"user": u.group(1), "pw": p.group(1).strip(), "url": "http://127.0.0.1:" + (re.search(r":(\d+)", url.group(1)).group(1) if url and re.search(r":(\d+)", url.group(1)) else "3000")}


def adguard(path, timeout=5):
    c = adguard_creds()
    if not c:
        return None
    req = urllib.request.Request(c["url"] + path, headers={
        "Authorization": "Basic " + base64.b64encode(f"{c['user']}:{c['pw']}".encode()).decode()})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except Exception:  # noqa
        return None


def adguard_names():
    """ip -> name AdGuard knows (its own client list, rDNS from the router, /etc/hosts...)."""
    d = adguard("/control/clients") or {}
    names = {}
    for c in d.get("auto_clients") or []:
        if c.get("ip") and c.get("name"):
            names[c["ip"]] = c["name"]
    for c in d.get("clients") or []:   # clients named by hand in AdGuard win
        for i in c.get("ids") or []:
            names[i.lower() if ":" in i else i] = c.get("name")
    return names


def _dns_name(buf, off):
    labels, jumped, end = [], False, None
    for _ in range(64):
        if off >= len(buf):
            return None, len(buf)
        n = buf[off]
        if n == 0:
            off += 1
            break
        if n & 0xC0 == 0xC0:
            if not jumped:
                end = off + 2
            off = ((n & 0x3F) << 8) | buf[off + 1]
            jumped = True
            continue
        labels.append(buf[off + 1:off + 1 + n].decode("utf-8", "replace"))
        off += 1 + n
    return ".".join(labels), (end if jumped else off)


def mdns_name(ip, timeout=0.8):
    """Ask the device itself (mDNS, unicast): iPhones, Macs, printers and many TVs answer with
    their own name, e.g. "Minjis-iPhone.local"."""
    rev = ".".join(reversed(ip.split("."))) + ".in-addr.arpa"
    q = struct.pack(">HHHHHH", 0, 0, 1, 0, 0, 0) + b"".join(bytes([len(p)]) + p.encode() for p in rev.split(".")) + b"\0" + struct.pack(">HH", 12, 1)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        s.sendto(q, (ip, 5353))
        buf, _ = s.recvfrom(2048)
        qd, an = struct.unpack(">HH", buf[4:8])
        off = 12
        for _ in range(qd):
            _, off = _dns_name(buf, off)
            off += 4
        for _ in range(an):
            _, off = _dns_name(buf, off)
            typ, _, _, rdlen = struct.unpack(">HHIH", buf[off:off + 10])
            off += 10
            if typ == 12:
                name, _ = _dns_name(buf, off)
                return re.sub(r"\.local\.?$", "", name or "") or None
            off += rdlen
    except (OSError, struct.error, IndexError):
        return None
    finally:
        s.close()
    return None


def rdns_name(ip):
    try:
        n = socket.gethostbyaddr(ip)[0]
    except (OSError, UnicodeError):
        return None
    if not n or n == ip or re.match(r"^[\d.-]+$", n.split(".")[0]):
        return None
    return re.sub(r"\.(local|lan|home|localdomain)$", "", n)


def netbios_name(ip):
    if not shutil.which("nmblookup"):
        return None
    try:
        out = subprocess.run(["nmblookup", "-A", ip], capture_output=True, text=True, timeout=4).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"^\s+(\S+)\s+<00>\s+-\s+[BHMP]", out, re.M)
    return m.group(1) if m else None


def find_names(ips, ag):
    """ip -> best automatic name, looked up in parallel."""
    def one(ip):
        return ip, ag.get(ip) or mdns_name(ip) or rdns_name(ip) or netbios_name(ip)
    out = {}
    with concurrent.futures.ThreadPoolExecutor(16) as ex:
        for ip, n in ex.map(one, ips):
            if n:
                out[ip] = n
    return out


def scan(alert=True):
    """Find every device on the LAN. Returns the number online."""
    info = lan_info()
    if not info:
        return 0
    dev, gw, local, plen = info
    with NET_LOCK:
        if NET["scanning"]:
            return None
        NET["scanning"] = True
    try:
        NET["iface"], NET["gateway"] = dev, gw
        net = ipaddress.ip_network(f"{local}/{plen}", strict=False)
        if net.num_addresses > 1024:
            net = ipaddress.ip_network(f"{local}/24", strict=False)
        hosts = [str(h) for h in net.hosts() if str(h) != local]
        with concurrent.futures.ThreadPoolExecutor(64) as ex:
            alive = {ip for ip, ms in zip(hosts, ex.map(lambda ip: ping(ip, 1, dev), hosts)) if ms is not None}
        try:
            neigh = json.loads(subprocess.run(["ip", "-j", "-4", "neigh", "show", "dev", dev], capture_output=True,
                                              text=True, timeout=5).stdout or "[]")
        except (OSError, ValueError, subprocess.SubprocessError):
            neigh = []
        seen = {}   # mac -> ip
        for n in neigh:
            mac, ip, st = (n.get("lladdr") or "").lower(), n.get("dst"), n.get("state") or []
            if mac and ip and (ip in alive or "REACHABLE" in st):
                seen[mac] = ip
        # this Pi's own interfaces on the LAN (wired and Wi-Fi) aren't in the neighbour table
        own = {}
        for ifname, addrs in psutil.net_if_addrs().items():
            v4 = [a.address for a in addrs if a.family == socket.AF_INET]
            mac = [a.address for a in addrs if a.family == psutil.AF_LINK]
            if v4 and mac and ipaddress.ip_address(v4[0]) in net:
                own[mac[0].lower()] = (v4[0], ifname)
        for mac, (ip, _) in own.items():
            seen[mac] = ip
        now = time.time()
        first_scan = not DEVICES
        ag = adguard_names()
        names = find_names(list(seen.values()), ag)
        new = []
        with NET_LOCK:
            by_auto = {d["auto"].lower(): m for m, d in DEVICES.items() if d.get("auto")}
            for mac, ip in seen.items():
                auto = names.get(ip) or ag.get(mac)
                if mac not in DEVICES and auto and auto.lower() in by_auto and int(mac[1], 16) & 2:
                    # a phone that changed its private Wi-Fi address: same name, so the same device
                    old = by_auto[auto.lower()]
                    d = DEVICES.pop(old)
                    d.setdefault("aliases", []).append(old)
                    d["mac"] = mac
                    DEVICES[mac] = d
                d = DEVICES.get(mac)
                if not d:
                    d = DEVICES[mac] = {"mac": mac, "first": now, "name": "", "known": first_scan, "sessions": []}
                    if not first_scan:
                        new.append(d)
                d.update(ip=ip, last=now, online=True)
                if auto:
                    d["auto"] = auto
                if mac in own:
                    wifi = own[mac][1].startswith("wl")
                    d["auto"] = f"{socket.gethostname()} (this Pi{', Wi-Fi' if wifi else ''})"
                    d["self"] = True
                    d["known"] = True
                elif ip == gw and (not auto or auto.startswith("_")):
                    d["auto"] = "Router"
                d["vendor"] = vendor_of(mac)
                d["kind"] = guess_kind(d, gw)
                ss = d.setdefault("sessions", [])
                if ss and now - ss[-1][1] <= SCAN_EVERY * 2.5:
                    ss[-1][1] = now
                else:
                    ss.append([now, now])
                del ss[:-60]
            for mac, d in DEVICES.items():
                if mac not in seen:
                    d["online"] = False
            NET["scan_t"] = now
            save_devices()
        if alert and new and SETTINGS["network"]["alert_new"]:
            for d in new[:5]:
                label = d.get("auto") or d.get("vendor") or "Unknown device"
                send_alert(f"New device on your network: {label}",
                           f"{d['ip']} · {d.get('vendor') or 'unknown maker'} · {d['mac']}. If you don't recognise it, "
                           "check Network → Devices (and your Wi-Fi password).", "warn", tags="new,signal_strength",
                           click=(funnel_status()["url"] or "") + "/#network/devices")
        return len(seen)
    finally:
        NET["scanning"] = False


def wake(mac):
    """Wake-on-LAN magic packet, broadcast on the LAN."""
    raw = bytes.fromhex(mac.replace(":", "").replace("-", ""))
    if len(raw) != 6:
        raise BadPath("not a MAC address")
    pkt = b"\xff" * 6 + raw * 16
    info = lan_info()
    targets = ["255.255.255.255"]
    if info:
        targets.insert(0, str(ipaddress.ip_network(f"{info[2]}/{info[3]}", strict=False).broadcast_address))
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    try:
        for t in targets:
            for port in (9, 7):
                s.sendto(pkt, (t, port))
    finally:
        s.close()


def device_list():
    now = time.time()
    out = []
    with NET_LOCK:
        for d in DEVICES.values():
            out.append({k: d.get(k) for k in ("mac", "ip", "name", "auto", "vendor", "kind", "first", "last", "online", "known", "self", "wol")}
                       | {"label": d.get("name") or d.get("auto") or d.get("vendor") or d.get("ip"),
                          "new": not d.get("known") and now - d.get("first", 0) < 7 * 86400,
                          "today": round(sum(max(0, b - max(a, now - 86400)) for a, b in d.get("sessions", []) if b > now - 86400))})
    out.sort(key=lambda d: (not d["online"], not d.get("self"), d["kind"] != "router", (d["label"] or "").lower()))
    return out


# ------------------------------------------------------------------ internet health
def check_once():
    """One connectivity check: (internet ok, latency ms, router ok)."""
    gw = NET.get("gateway") or (lan_info() or [None, None])[1]
    targets = ["1.1.1.1", "8.8.8.8"]
    with concurrent.futures.ThreadPoolExecutor(3) as ex:
        fut_gw = ex.submit(ping, gw, 1) if gw else None
        res = list(ex.map(lambda ip: ping(ip, 2), targets))
        gw_ok = fut_gw.result() is not None if fut_gw else None
    ok = [r for r in res if r is not None]
    if not ok:   # one more try before calling it down: a single lost packet isn't an outage
        r = ping("1.1.1.1", 3) or ping("9.9.9.9", 3)
        if r is not None:
            ok = [r]
    return bool(ok), (min(ok) if ok else None), gw_ok


def outage_cause(gw_ok):
    dev = NET.get("iface") or "eth0"
    try:
        with open(f"/sys/class/net/{dev}/carrier") as f:
            if f.read().strip() != "1":
                return "pi"
    except OSError:
        pass
    return "router" if gw_ok is False else "internet"


CAUSE_TEXT = {"pi": "the Pi's network cable/Wi-Fi", "router": "the router (the Pi couldn't reach it)",
              "internet": "the internet connection (the router was fine)"}


def health_loop():
    time.sleep(20)
    minute, buf = None, []
    down_since, down_n, cause = None, 0, None
    while True:
        t0 = time.time()
        try:
            ok, ms, gw_ok = check_once()
            now = time.time()
            NET["now"] = {"t": now, "up": ok, "ms": ms, "gw": gw_ok}
            m = int(now // 60) * 60
            if minute is not None and m != minute and buf:
                ups = [b[0] for b in buf]
                lat = [b[1] for b in buf if b[1] is not None]
                gws = [b[2] for b in buf if b[2] is not None]
                with net_db() as db:
                    db.execute("INSERT OR REPLACE INTO checks VALUES (?,?,?,?,?)",
                               (minute, sum(ups) / len(ups), statistics.median(lat) if lat else None,
                                (sum(gws) / len(gws)) if gws else None, len(buf)))
                buf = []
            minute = m
            buf.append((1 if ok else 0, ms, (1 if gw_ok else 0) if gw_ok is not None else None))
            if not ok:
                down_n += 1
                if down_since is None:
                    down_since, cause = now, outage_cause(gw_ok)
                if down_n == 2:   # two failed checks in a row (about a minute): an outage
                    NET["outage"] = {"start": down_since, "cause": cause}
                    with net_db() as db:
                        db.execute("INSERT OR REPLACE INTO outages VALUES (?,?,?)", (down_since, None, cause))
            else:
                if down_n >= 2 and down_since:
                    with net_db() as db:
                        db.execute("UPDATE outages SET end=? WHERE start=?", (now, down_since))
                    NET["outage"] = None
                    mins = (now - down_since) / 60
                    if SETTINGS["network"]["outage_alert"]:
                        threading.Thread(target=send_alert, daemon=True, args=(
                            f"Internet was down for {fmt_minutes(mins)}",
                            f"From {time.strftime('%H:%M', time.localtime(down_since))} to {time.strftime('%H:%M', time.localtime(now))}. "
                            f"The problem looked like {CAUSE_TEXT.get(cause, cause)}.", "warn"),
                            kwargs={"tags": "globe_with_meridians"}).start()
                down_since, down_n = None, 0
        except Exception as e:  # noqa
            print(f"[nas-web] network health: {e}", flush=True)
        time.sleep(max(1, CHECK_EVERY - (time.time() - t0)))


def fmt_minutes(m):
    return f"{m:.0f} min" if m < 90 else f"{m / 60:.1f} hours"


def net_busy():
    """True if the NAS is moving lots of data right now (a test would measure that, not the line)."""
    a = psutil.net_io_counters()
    time.sleep(2)
    b = psutil.net_io_counters()
    return (b.bytes_recv - a.bytes_recv + b.bytes_sent - a.bytes_sent) / 2 > 3 * 1024 * 1024


def _speed_down(nbytes, out):
    c = http.client.HTTPSConnection(SPEED_HOST, timeout=30)
    try:
        c.connect()
        c.request("GET", f"/__down?bytes={nbytes}", headers={"User-Agent": "pi5-nas speedtest"})
        r = c.getresponse()
        t0, got = time.perf_counter(), 0
        while True:
            chunk = r.read(256 * 1024)
            if not chunk:
                break
            got += len(chunk)
        out.append((t0, time.perf_counter(), got, r.getheader("cf-ray", "")))
    finally:
        c.close()


def _speed_up(nbytes, out):
    body = os.urandom(nbytes)
    c = http.client.HTTPSConnection(SPEED_HOST, timeout=30)
    try:
        c.connect()
        t0 = time.perf_counter()
        c.request("POST", "/__up", body=body, headers={"User-Agent": "pi5-nas speedtest", "Content-Type": "application/octet-stream"})
        c.getresponse().read()
        out.append((t0, time.perf_counter(), nbytes, ""))
    finally:
        c.close()


def _mbps(parts):
    if not parts:
        return None
    t0, t1 = min(p[0] for p in parts), max(p[1] for p in parts)
    return sum(p[2] for p in parts) * 8 / max(t1 - t0, 1e-3) / 1e6


def speedtest(trigger="auto"):
    """4 parallel 25 MB downloads and 4 parallel 8 MB uploads to Cloudflare (about 130 MB)."""
    with NET_LOCK:
        if NET["speed_running"]:
            return None
        NET["speed_running"] = True
    try:
        res = {"t": time.time(), "down": None, "up": None, "ping": None, "jitter": None, "colo": "", "err": None, "trigger": trigger}
        try:
            res["ping"], res["jitter"] = ping_stats("1.1.1.1", 6)
            for fn, size, key in ((_speed_down, 25_000_000, "down"), (_speed_up, 8_000_000, "up")):
                parts, errs = [], []

                def run(fn=fn, size=size, parts=parts, errs=errs):
                    try:
                        fn(size, parts)
                    except Exception as e:  # noqa
                        errs.append(e)
                ts = [threading.Thread(target=run, daemon=True) for _ in range(4)]
                for t in ts:
                    t.start()
                for t in ts:
                    t.join(60)
                if not parts and errs:
                    raise errs[0]
                res[key] = _mbps(parts)
                ray = next((p[3] for p in parts if p[3]), "")
                if ray and not res["colo"]:
                    res["colo"] = ray.rsplit("-", 1)[-1]
        except Exception as e:  # noqa
            res["err"] = f"{type(e).__name__}: {e}"[:200]
        with net_db() as db:
            db.execute("INSERT OR REPLACE INTO speed VALUES (?,?,?,?,?,?,?,?)",
                       tuple(res[k] for k in ("t", "down", "up", "ping", "jitter", "colo", "err", "trigger")))
        return res
    finally:
        NET["speed_running"] = False


def speed_loop():
    time.sleep(120)
    while True:
        try:
            hrs = SETTINGS["network"]["speed_hours"]
            if hrs and time.time() >= NET["speed_next"]:
                with net_db() as db:
                    last = db.execute("SELECT max(t) FROM speed WHERE trigger='auto'").fetchone()[0] or 0
                due = last + hrs * 3600
                if time.time() >= due:
                    if net_busy():
                        NET["speed_next"] = time.time() + 600   # busy (backup, upload...): try again in 10 min
                    else:
                        speedtest("auto")
                        NET["speed_next"] = 0
                else:
                    NET["speed_next"] = due
        except Exception as e:  # noqa
            print(f"[nas-web] speedtest: {e}", flush=True)
        time.sleep(60)


def scan_loop():
    time.sleep(30)
    while True:
        try:
            if SETTINGS["network"]["scan"]:
                scan()
        except Exception as e:  # noqa
            print(f"[nas-web] network scan: {e}", flush=True)
        time.sleep(SCAN_EVERY)


def net_prune():
    cut = time.time() - KEEP_NET
    with net_db() as db:
        db.execute("DELETE FROM checks WHERE t < ?", (cut,))
        db.execute("DELETE FROM speed WHERE t < ?", (cut,))
        db.execute("DELETE FROM outages WHERE start < ?", (cut,))


def uptime_pct(db, since):
    r = db.execute("SELECT sum(up * n), sum(n) FROM checks WHERE t >= ?", (since,)).fetchone()
    return (100.0 * r[0] / r[1]) if r and r[1] else None


def internet_summary():
    now = time.time()
    with net_db() as db:
        last = db.execute("SELECT t, down, up, ping, jitter, colo, err, trigger FROM speed ORDER BY t DESC LIMIT 1").fetchone()
        last_ok = db.execute("SELECT t, down, up, ping, jitter, colo FROM speed WHERE err IS NULL ORDER BY t DESC LIMIT 1").fetchone()
        outs = db.execute("SELECT start, end, cause FROM outages WHERE start >= ? ORDER BY start DESC LIMIT 50", (now - 30 * 86400,)).fetchall()
        up = {k: uptime_pct(db, now - s) for k, s in (("24h", 86400), ("7d", 7 * 86400), ("30d", 30 * 86400))}
        avg7 = db.execute("SELECT avg(down), avg(up), avg(ping) FROM speed WHERE err IS NULL AND t >= ?", (now - 7 * 86400,)).fetchone()
        lat24 = db.execute("SELECT t, ms FROM checks WHERE t >= ? ORDER BY t", (now - 86400,)).fetchall()
    keys = ("t", "down", "up", "ping", "jitter", "colo")
    o7 = [o for o in outs if o[0] >= now - 7 * 86400]
    return {
        "now": NET["now"], "outage": NET["outage"], "uptime": up,
        "last_speed": dict(zip(keys + ("err", "trigger"), last)) if last else None,
        "last_ok": dict(zip(keys, last_ok)) if last_ok else None,
        "avg7": {"down": avg7[0], "up": avg7[1], "ping": avg7[2]} if avg7 and avg7[0] else None,
        "outages": [{"start": a, "end": b, "cause": c} for a, b, c in outs],
        "week": {"count": len(o7), "secs": sum(((b or now) - a) for a, b, _ in o7)},
        "spark": [[t, ms] for t, ms in lat24[-180:]],
        "speed_running": NET["speed_running"], "speed_next": NET["speed_next"],
    }


def internet_history(rng):
    span = {"24h": 86400, "7d": 7 * 86400, "30d": 30 * 86400, "90d": 90 * 86400}.get(rng, 86400)
    bucket = {86400: 300, 7 * 86400: 1800, 30 * 86400: 7200, 90 * 86400: 21600}[span]
    since = time.time() - span
    with net_db() as db:
        rows = db.execute(f"SELECT (t / {bucket}) * {bucket} AS b, avg(ms), sum(up * n) / sum(n), min(up) FROM checks "
                          "WHERE t >= ? GROUP BY b ORDER BY b", (since,)).fetchall()
        sp = db.execute("SELECT t, down, up, ping FROM speed WHERE t >= ? AND err IS NULL ORDER BY t", (since,)).fetchall()
    pts, prev = [], None
    for b, ms, up, mn in rows:
        if prev is not None and b - prev > bucket * 3:
            pts.append({"t": prev + bucket, "gap": True})
        pts.append({"t": b, "ms": ms, "up": 100 * up if up is not None else None})
        prev = b
    return {"range": rng, "checks": pts, "speed": [{"t": t, "down": d, "up": u, "ping": p} for t, d, u, p in sp]}


# ------------------------------------------------------------------ ad blocker
def adguard_summary():
    def get():
        s = adguard("/control/stats")
        st = adguard("/control/status")
        if not s:
            return None
        q, b = s.get("num_dns_queries") or 0, s.get("num_blocked_filtering") or 0
        top = []
        for item in (s.get("top_blocked_domains") or [])[:6]:
            top += list(item.items())
        clients = []
        for item in (s.get("top_clients") or [])[:5]:
            clients += list(item.items())
        return {"queries": q, "blocked": b, "pct": 100 * b / q if q else 0,
                "avg_ms": (s.get("avg_processing_time") or 0) * 1000,
                "hours": s.get("time_units") == "hours", "per_unit": s.get("dns_queries") or [],
                "blocked_per_unit": s.get("blocked_filtering") or [], "top_blocked": top, "top_clients": clients,
                "enabled": (st or {}).get("protection_enabled"), "running": bool(st),
                "url": (funnel_status()["url"] or "").rstrip("/") + ":3443" if funnel_status()["url"] else None}
    return cached("adguard", 30, get)


class NetworkHandler:
    def get_network(self):
        if not self.is_admin:
            return self.err(403, "admin only")
        self.send_json({"devices": device_list(), "scan_t": NET["scan_t"], "scanning": NET["scanning"],
                        "internet": internet_summary(), "settings": SETTINGS["network"],
                        "iface": NET["iface"], "gateway": NET["gateway"]})

    def get_network_history(self):
        if not self.is_admin:
            return self.err(403, "admin only")
        self.send_json(internet_history(self.query().get("range", "24h")))

    def post_network(self):
        """Everyday actions (scan, wake, rename, speed test). Settings go through /api/admin/network."""
        if not self.is_admin:
            return self.err(403, "admin only")
        d = self.read_json()
        op, mac = d.get("op"), (d.get("mac") or "").lower()
        if op == "scan":
            threading.Thread(target=scan, daemon=True).start()
            time.sleep(0.2)
            return self.send_json({"ok": True, "scanning": True})
        if op == "speedtest":
            if NET["speed_running"]:
                return self.err(409, "a speed test is already running")
            threading.Thread(target=speedtest, args=("manual",), daemon=True).start()
            return self.send_json({"ok": True})
        if op == "wake":
            wake(mac)
            log(self.user, self.ip, "wake-on-lan", mac)
            with NET_LOCK:
                if mac in DEVICES:
                    DEVICES[mac]["wol"] = True
                    save_devices()
            return self.send_json({"ok": True})
        if op == "known_all":
            with NET_LOCK:
                for x in DEVICES.values():
                    x["known"] = True
                save_devices()
            return self.send_json({"ok": True, "devices": device_list()})
        with NET_LOCK:
            dev = DEVICES.get(mac)
            if not dev:
                return self.err(404, "unknown device")
            if op == "rename":
                dev["name"] = str(d.get("name") or "").strip()[:60]
                dev["kind"] = guess_kind(dev, NET["gateway"])
            elif op == "known":
                dev["known"] = bool(d.get("known", True))
            elif op == "forget":
                if dev.get("online"):
                    return self.err(409, "it's online right now; forget it when it's gone")
                DEVICES.pop(mac)
            else:
                return self.err(400, "unknown op")
            save_devices()
        self.send_json({"ok": True, "devices": device_list()})

    def post_admin_network(self):
        d = self.read_json()
        cur = SETTINGS["network"]
        for k in ("scan", "alert_new", "outage_alert"):
            if k in d:
                cur[k] = bool(d[k])
        if "speed_hours" in d:
            cur["speed_hours"] = max(0, min(24, int(d["speed_hours"] or 0)))
            NET["speed_next"] = 0
        save_settings()
        log(self.user, self.ip, "settings", "network")
        self.send_json({"ok": True, "settings": cur})


__all__ = [n for n in dir() if not n.startswith("__")]
