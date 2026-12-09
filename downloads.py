"""Download queue: paste a link (web, FTP, magnet/torrent) and the Pi fetches it into a NAS folder,
optionally only at night, then sends a phone alert. aria2 does the downloading (resumable,
several connections, torrents); it runs as a child process reachable only on localhost.

DATA/downloads.json: {"jobs": [{id, user, url, share, path, name, night, status, gid, added, started,
finished, total, done, speed, error, files}]}. Files land in DATA/dl/<id>/ while downloading."""
from core import *  # noqa: F401,F403
from system import *  # noqa: F401,F403
from files import *  # noqa: F401,F403
from alerts import *  # noqa: F401,F403

DL_FILE = os.path.join(DATA, "downloads.json")
DL_DIR = os.path.join(DATA, "dl")
DL = read_json_file(DL_FILE, {"jobs": []})
DL_LOCK = threading.RLock()
ARIA = {"proc": None, "port": 6899, "secret": secrets.token_hex(16)}
SCHEMES = ("http://", "https://", "ftp://", "sftp://", "magnet:")
LIVE = ("queued", "running", "night", "paused", "moving")
os.makedirs(DL_DIR, exist_ok=True)


def save_dl():
    write_json_file(DL_FILE, DL)


def aria_start():
    p = ARIA["proc"]
    if p and p.poll() is None:
        return True
    if not shutil.which("aria2c"):
        return False
    cfg = SETTINGS["downloads"]
    ARIA["proc"] = subprocess.Popen(
        ["aria2c", "--enable-rpc", "--rpc-listen-all=false", f"--rpc-listen-port={ARIA['port']}", f"--rpc-secret={ARIA['secret']}",
         f"--dir={DL_DIR}", "--continue=true", f"--max-concurrent-downloads={max(1, cfg['parallel'])}", "--split=4",
         "--max-connection-per-server=4", "--min-split-size=5M", "--seed-time=0", "--follow-torrent=mem", "--follow-metalink=mem",
         "--file-allocation=none", "--auto-file-renaming=false", "--allow-overwrite=true", "--quiet=true",
         "--bt-save-metadata=false", "--max-tries=5", "--retry-wait=10", "--timeout=60", "--connect-timeout=30",
         "--user-agent=Wget/1.21 (pi5-nas)", "--stop-with-process=" + str(os.getpid())],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(30):
        time.sleep(0.2)
        try:
            aria("aria2.getVersion")
            return True
        except Exception:  # noqa
            continue
    return False


def aria(method, *params):
    body = json.dumps({"jsonrpc": "2.0", "id": "n", "method": method, "params": [f"token:{ARIA['secret']}", *params]}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{ARIA['port']}/jsonrpc", data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            out = json.loads(r.read())
    except urllib.error.HTTPError as e:
        out = json.loads(e.read() or b"{}")
    if "error" in out:
        raise RuntimeError(out["error"].get("message", "aria2 error"))
    return out.get("result")


def in_night(cfg=None):
    cfg = cfg or SETTINGS["downloads"]
    h, a, b = datetime.now().hour, cfg["night_start"], cfg["night_end"]
    return (a <= h < b) if a <= b else (h >= a or h < b)


def job_dir(j):
    return os.path.join(DL_DIR, j["id"])


def dl_start(j):
    """Hand a job to aria2 (again, after a restart: it continues where it stopped)."""
    if not aria_start():
        j["status"], j["error"] = "failed", "aria2 isn't installed"
        return
    os.makedirs(job_dir(j), exist_ok=True)
    opts = {"dir": job_dir(j)}
    if j.get("name") and not j["url"].startswith("magnet:"):
        opts["out"] = j["name"]
    j["gid"] = aria("aria2.addUri", [j["url"]], opts)
    j["status"], j["error"] = "running", None
    j.setdefault("started", time.time())


def dl_finish(j):
    """Move what was downloaded into the NAS folder."""
    src = job_dir(j)
    items = [n for n in os.listdir(src) if not n.endswith(".aria2") and not n.endswith(".torrent")] if os.path.isdir(src) else []
    if not items:
        j["status"], j["error"] = "failed", "nothing was downloaded"
        return
    root, dest = resolve(j["share"], j["path"])
    if not mounted(j["share"]):
        j["status"], j["error"] = "failed", f"{SHARES[j['share']]['name']} isn't connected; the file waits on the Pi — retry when it's back"
        return
    size = sum(tree_size(os.path.join(src, n))[0] for n in items)
    try:
        os.makedirs(dest, exist_ok=True)
        quota_check(j["share"], dest, size)
    except QuotaExceeded as e:
        j["status"], j["error"] = "failed", str(e)
        return
    moved = []
    for n in items:
        target = free_name(os.path.join(dest, n))
        shutil.move(os.path.join(src, n), target)
        moved.append(os.path.relpath(target, root))
    shutil.rmtree(src, ignore_errors=True)
    j.update(status="done", finished=time.time(), files=moved, total=size, done=size, speed=0)
    USAGE_CACHE.pop(j["share"], None)
    log(j["user"], "-", "download", f"{j['share']}:/{moved[0]}" + (f" (+{len(moved) - 1})" if len(moved) > 1 else ""))
    label = os.path.basename(moved[0]) + (f" and {len(moved) - 1} more" if len(moved) > 1 else "")
    threading.Thread(target=send_alert, daemon=True, args=(
        f"Downloaded: {label}", f"{fmt_size(size)} → {SHARES[j['share']]['name']} › /{j['path']}".rstrip("/"), "ok"),
        kwargs={"tags": "inbox_tray", "click": (funnel_status()["url"] or "") + "/#" + j["share"] + "/" + urllib.parse.quote(j["path"])}).start()


def dl_poll(j):
    try:
        st = aria("aria2.tellStatus", j["gid"], ["status", "totalLength", "completedLength", "downloadSpeed", "errorMessage",
                                                 "followedBy", "files", "bittorrent", "numSeeders", "connections"])
    except RuntimeError as e:
        if "not found" in str(e).lower():
            j["gid"] = None
            j["status"] = "queued"   # aria2 restarted and forgot it: add it again (it resumes)
        return
    j["total"], j["done"], j["speed"] = int(st["totalLength"]), int(st["completedLength"]), int(st["downloadSpeed"])
    j["conns"] = int(st.get("connections") or 0)
    bt = st.get("bittorrent") or {}
    if bt.get("info", {}).get("name") and not j.get("name"):
        j["title"] = bt["info"]["name"]
    elif st.get("files") and st["files"][0].get("path") and not j.get("title"):
        j["title"] = os.path.basename(st["files"][0]["path"])
    if st["status"] == "complete":
        if st.get("followedBy"):   # a magnet link: the metadata came first, the real download follows
            j["gid"] = st["followedBy"][0]
            return
        j["status"], j["speed"] = "moving", 0

        def finish(j=j):
            try:
                dl_finish(j)
            except Exception as e:  # noqa
                j["status"], j["error"] = "failed", f"couldn't move it into place: {e}"[:200]
            with DL_LOCK:
                save_dl()
        threading.Thread(target=finish, daemon=True, name="dl-finish").start()
    elif st["status"] == "error":
        j["status"], j["error"] = "failed", st.get("errorMessage") or "download failed"
    elif st["status"] == "removed":
        j["status"] = "canceled"


def dl_loop():
    time.sleep(10)
    with DL_LOCK:
        for j in DL["jobs"]:
            if j["status"] == "running":
                j["status"], j["gid"] = "queued", None   # picked up again below, resuming
            elif j["status"] == "moving":   # cut off while moving into place: finish that
                try:
                    dl_finish(j)
                except Exception as e:  # noqa
                    j["status"], j["error"] = "failed", str(e)[:200]
        save_dl()
    while True:
        try:
            with DL_LOCK:
                night = in_night()
                changed = False
                for j in DL["jobs"]:
                    before = (j["status"], j.get("done"), j.get("gid"))
                    if j["status"] == "running" and j.get("gid"):
                        if j.get("night") and not night:   # the night window ended: wait for the next one
                            try:
                                aria("aria2.remove", j["gid"])
                            except Exception:  # noqa
                                pass
                            j["status"], j["gid"], j["speed"] = "night", None, 0
                        else:
                            dl_poll(j)
                    elif j["status"] in ("queued", "night") and (not j.get("night") or night):
                        try:
                            dl_start(j)
                        except Exception as e:  # noqa
                            j["status"], j["error"] = "failed", str(e)[:200]
                    elif j["status"] == "queued" and j.get("night") and not night:
                        j["status"] = "night"
                    changed |= before != (j["status"], j.get("done"), j.get("gid"))
                if changed:
                    save_dl()
            busy = any(j["status"] == "running" for j in DL["jobs"])
            if not busy and ARIA["proc"] and ARIA["proc"].poll() is None:
                ARIA["proc"].terminate()   # nothing to do: don't keep aria2 around
                ARIA["proc"] = None
        except Exception as e:  # noqa
            print(f"[nas-web] downloads: {e}", flush=True)
        time.sleep(2 if any(j["status"] == "running" for j in DL["jobs"]) else 15)


def dl_public(j):
    return {k: j.get(k) for k in ("id", "url", "share", "path", "name", "title", "night", "status", "added", "started", "finished",
                                  "total", "done", "speed", "error", "files", "conns")} | {"user": j["user"]}


class DownloadsHandler:
    def get_downloads(self):
        with DL_LOCK:
            jobs = [dl_public(j) for j in DL["jobs"] if j["user"] == self.user or self.is_admin]
        jobs.sort(key=lambda j: (j["status"] not in ("running",), j["status"] not in LIVE, -(j.get("added") or 0)))
        cfg = SETTINGS["downloads"]
        self.send_json({"jobs": jobs, "night": in_night(), "night_start": cfg["night_start"], "night_end": cfg["night_end"]})

    def post_downloads(self):
        d = self.read_json()
        op = d.get("op")
        if op == "add":
            urls = [u.strip() for u in re.split(r"[\n\r]+", str(d.get("url") or "")) if u.strip()]
            if not urls:
                return self.err(400, "paste a link")
            bad = [u for u in urls if not u.lower().startswith(SCHEMES)]
            if bad:
                return self.err(400, f"not a download link: {bad[0][:80]}")
            share, path = d.get("share") or "nas", (d.get("path") or "Downloads").strip("/")
            self.res(share, path if os.path.isdir(resolve(share, path)[1]) else "", write=True)   # rw access to that drive
            with DL_LOCK:
                if sum(1 for j in DL["jobs"] if j["status"] in LIVE) + len(urls) > 30:
                    return self.err(400, "the queue is full (30 at a time)")
                name = os.path.basename(str(d.get("name") or "").strip()) if len(urls) == 1 else ""
                if name and not valid_name(name):
                    return self.err(400, "that file name isn't allowed")
                for u in urls:
                    DL["jobs"].append({"id": secrets.token_hex(5), "user": self.user, "url": u[:4000], "share": share, "path": path,
                                       "name": name, "night": bool(d.get("night")), "status": "queued", "added": time.time(),
                                       "total": 0, "done": 0, "speed": 0})
                save_dl()
            return self.get_downloads()
        if op == "clear":
            with DL_LOCK:
                DL["jobs"] = [x for x in DL["jobs"] if not (x["status"] in ("done", "canceled") and (x["user"] == self.user or self.is_admin))]
                save_dl()
            return self.get_downloads()
        with DL_LOCK:
            j = next((x for x in DL["jobs"] if x["id"] == d.get("id") and (x["user"] == self.user or self.is_admin)), None)
            if not j:
                return self.err(404, "not found")
            if op == "pause" and j["status"] in ("running", "queued", "night"):
                if j.get("gid"):
                    try:
                        aria("aria2.remove", j["gid"])   # the partial file and its .aria2 stay: resume continues
                    except Exception:  # noqa
                        pass
                j.update(status="paused", gid=None, speed=0)
            elif op == "resume" and j["status"] in ("paused", "failed", "canceled"):
                j.update(status="queued", error=None)
            elif op == "now" and j["status"] in ("night", "queued", "paused"):
                j.update(night=False, status="queued")
            elif op in ("cancel", "remove"):
                if j.get("gid") and j["status"] == "running":
                    try:
                        aria("aria2.remove", j["gid"])
                    except Exception:  # noqa
                        pass
                shutil.rmtree(job_dir(j), ignore_errors=True)
                DL["jobs"].remove(j)
            else:
                return self.err(400, "can't do that now")
            save_dl()
        self.get_downloads()


__all__ = [n for n in dir() if not n.startswith("__")]
