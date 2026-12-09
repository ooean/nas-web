"""Archive suggestions: big folders and files on the NAS that nobody has changed or opened here in a long
time, offered for moving to the USB archive or the SD card. Nothing moves without a click.

"Old" means the file's own date (kept from the phone or computer it came from) is older than the limit,
and it wasn't opened through this web page, a share link or WebDAV since then. Samba reads can't be seen
(the drive is mounted noatime), which the page says."""
from core import *  # noqa: F401,F403
from system import *  # noqa: F401,F403
from files import *  # noqa: F401,F403

with LIB.lock:
    LIB.db.execute("CREATE TABLE IF NOT EXISTS opened (share TEXT, path TEXT, t REAL, PRIMARY KEY (share, path))")
    LIB.db.commit()
_OPENED = {}   # full path -> last time it was written down (at most hourly per file)
COLD_FILE = os.path.join(DATA, "cold.json")
COLD = {"running": False, "result": read_json_file(COLD_FILE, None)}
COLD_SKIP = {"Inbox"}   # phone import inboxes come and go


def note_opened(full):
    now = time.time()
    if _OPENED.get(full, 0) > now - 3600:
        return
    for sid in SHARES:
        root = share_root(sid)
        if full.startswith(root + os.sep):
            _OPENED[full] = now
            try:
                with LIB.lock:
                    LIB.db.execute("INSERT OR REPLACE INTO opened VALUES (?,?,?)", (sid, os.path.relpath(full, root), now))
                    LIB.db.commit()
            except Exception:  # noqa  never let bookkeeping break a download
                pass
            if len(_OPENED) > 20000:
                _OPENED.clear()
            return


def cold_scan(share="nas"):
    cfg = SETTINGS["archive"]
    now = time.time()
    cutoff = now - cfg["months"] * 30.44 * 86400
    min_size = cfg["min_mb"] * 1024 ** 2
    root = share_root(share)
    with LIB.lock:
        opened = dict(LIB.db.execute("SELECT path, t FROM opened WHERE share=?", (share,)).fetchall())
    stats, kids, files = {}, {}, []   # rel dir -> [bytes, files, newest]; rel dir -> [child dirs]; big old files
    for dp, ds, fs in os.walk(root):
        rel = os.path.relpath(dp, root)
        rel = "" if rel == "." else rel
        ds[:] = [d for d in ds if not d.startswith(".") and not (rel == "" and d in COLD_SKIP)]
        kids[rel] = list(ds)
        size = newest = 0
        n = 0
        for f in fs:
            if f.startswith(".") or f.endswith(".part"):
                continue
            fr = os.path.join(rel, f) if rel else f
            try:
                st = os.lstat(os.path.join(dp, f))
            except OSError:
                continue
            act = max(st.st_mtime, opened.get(fr, 0))
            size += st.st_size
            n += 1
            newest = max(newest, act)
            if act < cutoff and st.st_size >= min_size:
                files.append((fr, st.st_size, act))
        stats[rel] = [size, n, newest]
    for rel in sorted(stats, key=lambda r: r.count(os.sep) + (1 if r else 0), reverse=True):
        if rel:
            par = stats.get(os.path.dirname(rel))
            if par:
                par[0] += stats[rel][0]
                par[1] += stats[rel][1]
                par[2] = max(par[2], stats[rel][2])
    items, covered = [], set()

    def pick(rel):
        for k in kids.get(rel, []):
            kr = os.path.join(rel, k) if rel else k
            s = stats.get(kr)
            if not s or not s[1]:
                continue
            if s[2] < cutoff:          # nothing inside changed or was opened since the cutoff
                covered.add(kr)
                if s[0] >= min_size:
                    items.append({"path": kr, "dir": True, "size": s[0], "files": s[1], "newest": s[2]})
            else:
                pick(kr)

    pick("")
    for fr, size, act in files:
        if not any(fr.startswith(c + os.sep) for c in covered):
            items.append({"path": fr, "dir": False, "size": size, "files": 1, "newest": act})
    items.sort(key=lambda x: -x["size"])
    return {"t": now, "share": share, "months": cfg["months"], "min_mb": cfg["min_mb"], "items": items[:300],
            "total": sum(i["size"] for i in items), "count": len(items)}


def run_cold_scan():
    with lock:
        if COLD["running"]:
            return False
        COLD["running"] = True

    def work():
        try:
            res = cold_scan("nas")
            with lock:
                COLD["result"] = res
                write_json_file(COLD_FILE, res)
        except Exception as e:  # noqa
            print(f"[nas-web] archive suggestions: {e}", flush=True)
        COLD["running"] = False

    threading.Thread(target=work, daemon=True, name="cold-scan").start()
    return True


def cold_loop():
    time.sleep(300)
    while True:
        r = COLD["result"]
        if not r or time.time() - r["t"] > 7 * 86400:
            run_cold_scan()
        time.sleep(3600)


class ArchiveHandler:
    """Mixed into server.Handler."""

    def get_admin_archive(self):
        r = COLD["result"]
        if r:   # drop what was moved or deleted since the scan
            root = share_root(r["share"])
            items = [i for i in r["items"] if os.path.lexists(os.path.join(root, i["path"]))]
            r = {**r, "items": items, "total": sum(i["size"] for i in items), "count": len(items)}
        targets = [{"id": s, "name": SHARES[s]["name"], "free": shutil.disk_usage(share_root(s)).free}
                   for s in SHARES if s != "nas" and mounted(s) and access(self.user, s) == "rw"]
        self.send_json({"running": COLD["running"], "result": r, "settings": SETTINGS["archive"], "targets": targets})

    def post_admin_archive(self):
        d = self.read_json()
        op = d.get("op")
        if op == "scan":
            run_cold_scan()
            return self.send_json({"ok": True})
        if op == "settings":
            with lock:
                c = SETTINGS["archive"]
                c["months"] = max(1, min(120, int(d.get("months", c["months"]))))
                c["min_mb"] = max(1, min(100000, int(d.get("min_mb", c["min_mb"]))))
                save_settings()
            log(self.user, self.ip, "settings", f"archive suggestions: {c['months']} months, {c['min_mb']} MB")
            run_cold_scan()
            return self.send_json({"ok": True})
        if op == "move":
            to = d.get("to")
            if to not in SHARES or to == "nas" or not mounted(to):
                raise BadPath("pick a connected drive to move to")
            paths = [str(p) for p in d.get("paths") or []]
            if not paths:
                raise BadPath("nothing picked")
            groups = {}   # same folder layout on the archive drive: Dump/Videos/x -> <drive>/Dump/Videos/x
            for p in paths:
                parent = os.path.dirname(p.strip("/"))
                groups.setdefault(parent, []).append(p)
            troot, _ = self.res(to, "", write=True)
            jobs = []
            for parent, ps in groups.items():
                if parent:
                    _, tdir = self.res(to, parent, write=True)
                    os.makedirs(tdir, exist_ok=True)
                jobs.append(transfer_public(self.queue_move("nas", to, parent, ps)))
            log(self.user, self.ip, "archive", f"{len(paths)} item(s) → {SHARES[to]['name']}")
            return self.send_json({"ok": True, "jobs": jobs})
        self.err(400, "unknown op")


__all__ = [n for n in dir() if not n.startswith("__")]   # everything, so `from x import *` shares it all
