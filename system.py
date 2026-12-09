"""The Pi itself: live stats sampler, temperatures, fan, services, updates, the admin helper,
SMART drive health, Tailscale Funnel status and privileged jobs."""
from core import *  # noqa: F401,F403


# ---------------------------------------------------------------- stats sampler

HISTORY = collections.deque(maxlen=360)  # 1s * 360 = 6 minutes
METRICS = metrics_mod.Metrics(os.path.join(DATA, "metrics.db"))


def read_temp():
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            return int(f.read()) / 1000
    except OSError:
        return None


def nvme_temp():
    """NVMe composite temperature from sysfs (no root needed)."""
    import glob
    for p in sorted(glob.glob("/sys/class/nvme/nvme*/hwmon*/temp1_input")) + sorted(glob.glob("/sys/class/nvme/nvme*/device/hwmon/hwmon*/temp1_input")):
        try:
            with open(p) as f:
                return int(f.read()) / 1000
        except (OSError, ValueError):
            continue
    return None


def read_fan():
    """(rpm, power %) of the Pi 5 fan, or (None, None) without one."""
    import glob
    for d in glob.glob("/sys/devices/platform/cooling_fan/hwmon/hwmon*"):
        try:
            with open(d + "/fan1_input") as f:
                rpm = int(f.read())
            try:
                with open(d + "/pwm1") as f:
                    pwm = round(int(f.read()) / 255 * 100)
            except (OSError, ValueError):
                pwm = None
            return rpm, pwm
        except (OSError, ValueError):
            continue
    return None, None



def smb_clients():
    try:
        out = subprocess.run(["ss", "-Htn", "state", "established", "( sport = :445 )"],
                             capture_output=True, text=True, timeout=3).stdout
        ips = set()
        for line in out.splitlines():
            parts = line.split()
            if len(parts) >= 4:
                ips.add(parts[3].rsplit(":", 1)[0].strip("[]"))
        return sorted(ips)
    except Exception:
        return []


def sampler():
    psutil.cpu_percent(None)
    last = psutil.net_io_counters()
    last_disk = psutil.disk_io_counters()
    last_t = time.time()
    while True:
        time.sleep(1)
        now = time.time()
        dt = now - last_t
        net = psutil.net_io_counters()
        disk = psutil.disk_io_counters()
        sample = {
            "t": now,
            "cpu": psutil.cpu_percent(None),
            "mem": psutil.virtual_memory().percent,
            "temp": read_temp(),
            "ntemp": nvme_temp(),
            "fan": read_fan()[0],
            "rx": max(0, (net.bytes_recv - last.bytes_recv) / dt),
            "tx": max(0, (net.bytes_sent - last.bytes_sent) / dt),
            "dr": max(0, (disk.read_bytes - last_disk.read_bytes) / dt) if disk else 0,
            "dw": max(0, (disk.write_bytes - last_disk.write_bytes) / dt) if disk else 0,
        }
        HISTORY.append(sample)
        METRICS.add(sample)
        last, last_disk, last_t = net, disk, now


threading.Thread(target=sampler, daemon=True).start()


def throttled():
    try:
        out = subprocess.run(["vcgencmd", "get_throttled"], capture_output=True, text=True, timeout=3).stdout
        val = int(out.strip().split("=")[1], 16)
        flags = []
        if val & 0x1: flags.append("Under-voltage now")
        if val & 0x4: flags.append("Throttled now")
        if val & 0x8: flags.append("Soft temp limit now")
        if val & 0x10000: flags.append("Under-voltage occurred")
        if val & 0x40000: flags.append("Throttling occurred")
        return {"raw": hex(val), "flags": flags}
    except Exception:
        return None


def host_ips():
    out = []
    for name, addrs in psutil.net_if_addrs().items():
        if name == "lo":
            continue
        st = psutil.net_if_stats().get(name)
        for a in addrs:
            if a.family == socket.AF_INET and st and st.isup:
                out.append({"iface": name, "ip": a.address})
    return out


SSH_USER = pwd.getpwuid(os.getuid()).pw_name


_CONTENT = {}            # sid -> (time, bytes): size of a share's own files, refreshed in the background
_CONTENT_LOCK = threading.Lock()


def share_content(sid):
    """Bytes in a share (trash included). Walked in a thread at most every 2 minutes, so the
    1-second dashboard never waits on it; None until the first walk finishes."""
    with _CONTENT_LOCK:
        hit = _CONTENT.get(sid)
        if hit and (hit[0] is None or time.time() - hit[0] < 120):
            return hit[1]
        _CONTENT[sid] = (None, hit[1] if hit else None)   # time None = walk in progress

    def walk():
        try:
            size = tree_size(share_root(sid))[0]
        except Exception:
            size = None
        with _CONTENT_LOCK:
            _CONTENT[sid] = (time.time(), size)
    threading.Thread(target=walk, daemon=True).start()
    return hit[1] if hit else None


def share_info(sid):
    s = SHARES[sid]
    p = s["path"]
    is_mounted = mounted(sid)
    info = {"id": sid, "name": s["name"], "desc": s["desc"], "path": p, "mounted": is_mounted}
    if is_mounted and os.path.isdir(p):
        u = shutil.disk_usage(p)
        info.update(total=u.total, used=u.used, free=u.free)
        # a share that's just a folder on the system disk: report its own files, not the whole disk
        if os.stat(p).st_dev == os.stat("/").st_dev:
            info.update(on_system_disk=True, content=share_content(sid))
    return info


def services_status():
    return [{"name": svc, "state": services_state(svc)} for svc in SERVICES]


UPDATES_CACHE = {"t": 0, "data": None}


def updates():
    if time.time() - UPDATES_CACHE["t"] < 60 and UPDATES_CACHE["data"] is not None:
        return UPDATES_CACHE["data"]
    out = subprocess.run(["apt", "list", "--upgradable"], capture_output=True, text=True,
                         timeout=60, env={**os.environ, "LANG": "C"}).stdout
    pkgs = []
    for line in out.splitlines():
        if "/" not in line or line.startswith("Listing"):
            continue
        name = line.split("/", 1)[0]
        parts = line.split()
        ver = parts[1] if len(parts) > 1 else ""
        old = line.split("upgradable from: ")[-1].rstrip("]") if "upgradable from" in line else ""
        pkgs.append({"name": name, "new": ver, "old": old})
    try:
        last = os.path.getmtime("/var/lib/apt/lists/partial")
    except OSError:
        last = None
    data = {"packages": pkgs, "lists_updated": last,
            "reboot_required": os.path.exists("/var/run/reboot-required")}
    UPDATES_CACHE.update(t=time.time(), data=data)
    return data


def helper_available():
    if not os.path.exists(HELPER):
        return False
    r = subprocess.run(["sudo", "-n", HELPER, "check"], capture_output=True, timeout=5)
    return r.returncode == 0


def helper_run(action, timeout=60, any_rc=False):
    """Run a read-only helper action; returns stdout or None if unavailable."""
    if not os.path.exists(HELPER):
        return None
    try:
        r = subprocess.run(["sudo", "-n", HELPER, action], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 or (any_rc and r.returncode != 2) else None


def helper_cmd(*args, timeout=30):
    """Run a helper action with arguments; returns (ok, output)."""
    try:
        r = subprocess.run(["sudo", "-n", HELPER, *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    return r.returncode == 0, (r.stdout + r.stderr).strip()


# name -> (group, label). Services are always on: the dashboard can only (re)start them, never stop or disable.
# Add more groups (e.g. "Apps") by giving entries another group name; the Services card shows one section per group.
PI_SERVICES = {
    "smbd": ("System", "Samba file sharing"), "nmbd": ("System", "Samba name service"), "ssh": ("System", "SSH"),
    "tailscaled": ("System", "Tailscale"), "fail2ban": ("System", "Fail2ban"), "cron": ("System", "Cron"),
    "unattended-upgrades": ("System", "Automatic updates"), "nas-web": ("System", "This dashboard"),
    "NetworkManager": ("System", "Network"),
}
TZ_CACHE = {"list": None}
EEPROM_CACHE = {"t": 0, "data": None}


def eeprom_status():
    if time.time() - EEPROM_CACHE["t"] < 3600 and EEPROM_CACHE["data"]:
        return EEPROM_CACHE["data"]
    try:
        out = subprocess.run(["rpi-eeprom-update"], capture_output=True, text=True, timeout=20, env={**os.environ, "LANG": "C"}).stdout
    except Exception:
        return None
    d = {"update": "UPDATE AVAILABLE" in out}
    for line in out.splitlines():
        line = line.strip()
        for k in ("CURRENT", "LATEST"):
            if line.startswith(k + ":"):
                d.setdefault(k.lower(), line.split(":", 1)[1].split("(")[0].strip())
    EEPROM_CACHE.update(t=time.time(), data=d)
    return d


def act_led_on():
    try:
        with open("/sys/class/leds/ACT/trigger") as f:
            return "[none]" not in f.read()
    except OSError:
        return None


def auto_updates_on():
    try:
        with open("/etc/apt/apt.conf.d/20auto-upgrades") as f:
            return 'Unattended-Upgrade "1"' in f.read()
    except OSError:
        return False


def top_processes(n=15):
    out = subprocess.run(["ps", "-eo", "pid=,user=,pcpu=,rss=,etimes=,comm=", "--sort=-pcpu"], capture_output=True, text=True, timeout=5).stdout
    procs = []
    for line in out.splitlines():
        f = line.split(None, 5)
        if len(f) < 6 or f[5] == "ps":
            continue
        procs.append({"pid": int(f[0]), "user": f[1], "cpu": float(f[2]), "mem": int(f[3]) * 1024, "age": int(f[4]), "name": f[5],
                      "self": int(f[0]) == os.getpid()})
        if len(procs) >= n:
            break
    return procs


def pi_state():
    def svc(name):
        return {"name": name, "group": PI_SERVICES[name][0], "label": PI_SERVICES[name][1], "state": services_state(name)}
    tz = subprocess.run(["timedatectl", "show", "-p", "Timezone", "-p", "NTPSynchronized"], capture_output=True, text=True, timeout=5).stdout
    tzd = dict(line.split("=", 1) for line in tz.splitlines() if "=" in line)
    if TZ_CACHE["list"] is None:
        TZ_CACHE["list"] = subprocess.run(["timedatectl", "list-timezones"], capture_output=True, text=True, timeout=10).stdout.split()
    return {"hostname": socket.gethostname(), "timezone": tzd.get("Timezone", ""), "ntp": tzd.get("NTPSynchronized") == "yes",
            "timezones": TZ_CACHE["list"], "auto_updates": auto_updates_on(), "act_led": act_led_on(),
            "eeprom": eeprom_status(), "processes": top_processes(), "services": [svc(n) for n in PI_SERVICES],
            "helper": helper_version()}


def apply_pi_settings_at_boot():
    if not SETTINGS["pi"]["act_led"] and helper_version() >= 3:
        helper_cmd("led", "ACT", "off")


HELPER_CACHE = {"t": 0, "v": 0}


def helper_version():
    """1 = original helper; 2 = has smart/eject/security actions. 0 = not installed."""
    # re-check every minute until the new helper is installed, then hourly (each check is a logged sudo call)
    if time.time() - HELPER_CACHE["t"] > (3600 if HELPER_CACHE["v"] >= 4 else 60):
        out = helper_run("version", 5)
        HELPER_CACHE.update(t=time.time(), v=int(out.strip()) if out and out.strip().isdigit() else (1 if helper_available() else 0))
    return HELPER_CACHE["v"]


def helper_current():
    return helper_version() >= 3


SMART_CACHE = {"t": 0, "data": None}


def _smart_drive(d):
    dev = (d.get("device") or {}).get("name", "?")
    out = {"device": dev, "model": d.get("model_name") or d.get("model_family") or "",
           "serial": d.get("serial_number", ""), "capacity": (d.get("user_capacity") or {}).get("bytes"),
           "passed": (d.get("smart_status") or {}).get("passed"),
           "temp": (d.get("temperature") or {}).get("current"),
           "hours": (d.get("power_on_time") or {}).get("hours"),
           "protocol": (d.get("device") or {}).get("protocol", ""), "problems": []}
    msgs = [m.get("string", "") for m in (d.get("smartctl") or {}).get("messages", []) if m.get("severity") == "error"]
    nv = d.get("nvme_smart_health_information_log")
    if nv:
        out.update(used_pct=nv.get("percentage_used"), spare=nv.get("available_spare"),
                   spare_threshold=nv.get("available_spare_threshold"), media_errors=nv.get("media_errors"),
                   critical_warning=nv.get("critical_warning"), unsafe_shutdowns=nv.get("unsafe_shutdowns"),
                   written=(nv.get("data_units_written") or 0) * 512000,
                   read=(nv.get("data_units_read") or 0) * 512000)
        if nv.get("critical_warning"):
            out["problems"].append(f"critical warning flag {nv['critical_warning']:#x}")
        if nv.get("media_errors"):
            out["problems"].append(f"{nv['media_errors']} media errors")
        if (nv.get("percentage_used") or 0) >= 90:
            out["problems"].append(f"{nv['percentage_used']}% of rated life used")
        if nv.get("available_spare") is not None and nv.get("available_spare_threshold") is not None \
                and nv["available_spare"] <= nv["available_spare_threshold"]:
            out["problems"].append("spare blocks below threshold")
    for a in (d.get("ata_smart_attributes") or {}).get("table", []):
        if a.get("id") in (5, 197, 198) and (a.get("raw") or {}).get("value"):
            out["problems"].append(f"{a.get('name')}: {a['raw']['value']}")
    if out["passed"] is False:
        out["problems"].insert(0, "SMART self-assessment FAILED")
    if out["passed"] is None and not nv:
        out["unsupported"] = "; ".join(msgs) or "this drive doesn't report health data"
    return out


def smart_info(force=False):
    if not force and time.time() - SMART_CACHE["t"] < 1800 and SMART_CACHE["data"] is not None:
        return SMART_CACHE["data"]
    if helper_version() < 2:
        data = {"error": "helper", "drives": []}
    else:
        out = helper_run("smart", 60)
        drives, err = [], None
        for line in (out or "").splitlines():
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if "error" in d and "device" not in d:
                err = d["error"]
                continue
            drives.append(_smart_drive(d))
        data = {"error": err if out is not None else "helper failed", "drives": drives}
    SMART_CACHE.update(t=time.time(), data=data)
    return data


def security_status():
    out = helper_run("security-status", 15, any_rc=True) if helper_version() >= 2 else None
    kv = {}
    for line in (out or "").splitlines():
        k, _, v = line.partition("=")
        kv[k.strip()] = v.strip()
    auto = {}
    for f in ("/etc/apt/apt.conf.d/20auto-upgrades",):
        try:
            txt = open(f).read()
            auto["lists"] = 'Update-Package-Lists "1"' in txt
            auto["upgrade"] = 'Unattended-Upgrade "1"' in txt
        except OSError:
            pass
    return {
        "fail2ban": {"installed": os.path.exists("/usr/bin/fail2ban-client"),
                     "active": services_state("fail2ban") == "active",
                     "banned": int(kv["f2b_current"]) if kv.get("f2b_current", "").isdigit() else None,
                     "total": int(kv["f2b_total"]) if kv.get("f2b_total", "").isdigit() else None,
                     "ips": kv.get("f2b_ips", "").split()},
        "auto_updates": {"installed": os.path.exists("/usr/bin/unattended-upgrade"),
                         "enabled": bool(auto.get("lists") and auto.get("upgrade")),
                         "timer": services_state("apt-daily-upgrade.timer") == "active",
                         "last": kv.get("uu_last", "")},
        "funnel": funnel_status(),
        "twofa": {"admins": sum(1 for u in USERS.values() if u["role"] == "admin"),
                  "admins_with_2fa": sum(1 for u in USERS.values() if u["role"] == "admin" and u.get("totp"))},
    }


def services_state(name):
    try:
        return subprocess.run(["systemctl", "is-active", name], capture_output=True, text=True, timeout=3).stdout.strip()
    except Exception:
        return "unknown"


FUNNEL_CACHE = {"t": 0, "data": None}


TAILNET_NETS = [ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48")]


def in_tailnet(ip):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(a.version == n.version and a in n for n in TAILNET_NETS)


def funnel_status():
    """Public HTTPS URL if Tailscale Funnel proxies to this server."""
    if time.time() - FUNNEL_CACHE["t"] < 300 and FUNNEL_CACHE["data"] is not None:
        return FUNNEL_CACHE["data"]
    data = {"public": False, "url": None, "tailnet_url": None}
    try:
        st = json.loads(subprocess.run(["tailscale", "serve", "status", "--json"], capture_output=True,
                                       text=True, timeout=5).stdout or "{}")
        for hostport, web in (st.get("Web") or {}).items():
            for h in (web.get("Handlers") or {}).values():
                if h.get("Proxy", "").rstrip("/").endswith(f":{PORT}"):
                    host, _, port = hostport.rpartition(":")
                    url = f"https://{host}" + ("" if port == "443" else f":{port}")
                    data["tailnet_url"] = url
                    if (st.get("AllowFunnel") or {}).get(hostport):
                        data.update(public=True, url=url)
    except Exception:
        pass
    FUNNEL_CACHE.update(t=time.time(), data=data)
    return data


# ---------------------------------------------------------------- privileged jobs

JOB = {"id": 0, "action": None, "running": False, "output": "", "rc": None, "started": None}
ACTIONS = {"update": "Update system packages", "restart-smb": "Restart Samba",
           "reboot": "Reboot the Pi", "mount-usb": "Mount USB archive", "eject-usb": "Eject USB archive",
           "mount-sd": "Mount SD card", "eject-sd": "Eject SD card",
           "shutdown": "Shut down the Pi", "eeprom-update": "Update the bootloader firmware"}
NO_PASSKEY_ACTIONS = ("mount-usb", "eject-usb", "mount-sd", "eject-sd")  # everyday storage actions; everything else is a Pi control
HELPER_ACTIONS_V3 = ("shutdown", "eeprom-update")
HELPER_ACTIONS_V4 = ("mount-sd", "eject-sd")


def run_job(action, user, ip):
    with lock:
        if JOB["running"]:
            return False
        JOB.update(id=JOB["id"] + 1, action=action, running=True, output="", rc=None, started=time.time())
    log(user, ip, "admin-action", ACTIONS[action])

    def work():
        try:
            p = subprocess.Popen(["sudo", "-n", HELPER, action], stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True, bufsize=1)
            for line in p.stdout:
                JOB["output"] = (JOB["output"] + line)[-60000:]
            JOB["rc"] = p.wait()
        except Exception as e:
            JOB["output"] += f"\nerror: {e}\n"
            JOB["rc"] = -1
        JOB["running"] = False
        UPDATES_CACHE["t"] = 0
        if action in ("mount-usb", "eject-usb", "mount-sd", "eject-sd"):
            SMART_CACHE["t"] = 0
            USAGE_CACHE.pop(action.split("-")[1], None)
            _CACHE.pop("shares", None)

    threading.Thread(target=work, daemon=True).start()
    return True




__all__ = [n for n in dir() if not n.startswith("__")]   # everything, so `from x import *` shares it all
