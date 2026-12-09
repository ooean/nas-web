"""Phone photo import: each phone gets its own WebDAV folder (Inbox/<phone>). Whatever a phone uploads
there (PhotoSync, FolderSync, the Files app, Samba...) is filed by the date it was taken, by default into
Dump/Photos/<year>/<month> or Dump/Videos/<year>/<month>. Exact duplicates of a file that's already
filed go to the Trash instead of becoming a second copy."""
from core import *  # noqa: F401,F403
from system import *  # noqa: F401,F403
from files import *  # noqa: F401,F403

IMPORTS_FILE = os.path.join(DATA, "imports.json")
ISTATE = read_json_file(IMPORTS_FILE, {})
ISTATE.setdefault("devices", {})   # id -> {name, share, inbox, pattern, enabled, created, count, bytes, last, recent, error}
IMPORT_DEFAULT = "Dump/{type}/{yyyy}/{mm}"
IMPORT_TYPE_DIR = {"image": "Photos", "video": "Videos"}   # anything else: Documents
IMPORT_JUNK = (".DS_Store", "._", "Thumbs.db", "desktop.ini", "~$")
SETTLE = int(os.environ.get("NAS_WEB_IMPORT_SETTLE", "60"))   # seconds a file must sit unchanged before it is filed (Samba copies grow)
IMPORT_SEEN = {}     # full path -> (size, mtime_ns, first seen)
IMPORT_STATE = {"running": False, "last": None}


def save_imports():
    write_json_file(IMPORTS_FILE, ISTATE, backup=True)


def import_dest(pattern, kind, when, device):
    """The folder (relative to the share) a file goes to; raises BadPath for a bad pattern."""
    d = datetime.fromtimestamp(when)
    try:
        rel = pattern.format(type=IMPORT_TYPE_DIR.get(kind, "Documents"), yyyy=f"{d.year:04d}", mm=f"{d.month:02d}",
                             dd=f"{d.day:02d}", device=device)
    except (KeyError, IndexError, ValueError):
        raise BadPath("the folder pattern can use {type}, {yyyy}, {mm}, {dd} and {device}")
    parts = [p for p in rel.replace("\\", "/").split("/") if p]
    if not parts or any(not valid_name(p) or p.startswith(".") for p in parts):
        raise BadPath("the folder pattern makes a bad folder name")
    return "/".join(parts)


def same_file(a, b):
    try:
        if os.path.getsize(a) != os.path.getsize(b):
            return False
    except OSError:
        return False
    import filecmp
    return filecmp.cmp(a, b, shallow=False)


def import_one(did, dv, root, full):
    st = os.lstat(full)
    kind = library_mod.kind_of(full)
    taken, _ = library_mod.capture_time(full) if kind in ("image", "video") else (None, "mtime")
    rel_dir = import_dest(dv["pattern"], kind, taken or st.st_mtime, dv["name"])
    dest_dir = os.path.realpath(os.path.join(root, rel_dir))
    inbox = os.path.realpath(os.path.join(root, dv["inbox"]))
    if not dest_dir.startswith(root + os.sep) or dest_dir == inbox or dest_dir.startswith(inbox + os.sep):
        raise BadPath("the destination can't be inside the inbox")
    name = os.path.basename(full)
    target = os.path.join(dest_dir, name)
    if os.path.lexists(target):
        if same_file(full, target):    # already filed (the phone sent it again): keep one copy
            trash_put(dv["share"], root, full, "import:" + dv["name"])
            return "duplicate", os.path.relpath(target, root), st.st_size
        base, ext = os.path.splitext(name)
        n = 2
        while os.path.lexists(target):
            target = os.path.join(dest_dir, f"{base} ({n}){ext}")
            n += 1
    quota_check(dv["share"], target, st.st_size, exclude_from=full)
    os.makedirs(dest_dir, exist_ok=True)
    os.rename(full, target)
    return "filed", os.path.relpath(target, root), st.st_size


def import_pass():
    now = time.time()
    touched = set()
    live = set()
    for did, dv in list(ISTATE["devices"].items()):
        if not dv.get("enabled", True) or not mounted(dv["share"]):
            continue
        root = share_root(dv["share"])
        inbox = os.path.join(root, dv["inbox"])
        if not os.path.isdir(inbox):
            try:
                os.makedirs(inbox, exist_ok=True)
            except OSError:
                pass
            continue
        done = 0
        for dp, ds, fs in os.walk(inbox):
            ds[:] = [d for d in ds if not d.startswith(".")]
            for f in fs:
                if f.startswith(".") or f.endswith(".part") or f.startswith(IMPORT_JUNK):
                    continue
                full = os.path.join(dp, f)
                live.add(full)
                try:
                    st = os.lstat(full)
                except OSError:
                    continue
                if not stat.S_ISREG(st.st_mode) or st.st_size == 0:
                    continue
                seen = IMPORT_SEEN.get(full)
                if not seen or seen[:2] != (st.st_size, st.st_mtime_ns):
                    IMPORT_SEEN[full] = (st.st_size, st.st_mtime_ns, now)
                    continue
                if now - seen[2] < SETTLE:
                    continue
                try:
                    what, rel, size = import_one(did, dv, root, full)
                except (OSError, BadPath, QuotaExceeded) as e:
                    dv["error"] = f"{f}: {e.strerror if isinstance(e, OSError) and e.strerror else e}"
                    continue
                IMPORT_SEEN.pop(full, None)
                dv["error"] = None
                dv["recent"] = ([{"t": now, "name": f, "to": rel, "dup": what == "duplicate"}] + dv.get("recent", []))[:20]
                if what == "filed":
                    dv["count"] = dv.get("count", 0) + 1
                    dv["bytes"] = dv.get("bytes", 0) + size
                else:
                    dv["dups"] = dv.get("dups", 0) + 1
                dv["last"] = now
                done += 1
                log("import:" + dv["name"], "-", "import", ("duplicate, to Trash: " if what == "duplicate" else "") + f"{f} → /{rel}")
        # drop empty sub-folders the phone app left behind (never the inbox itself)
        for dp, ds, fs in os.walk(inbox, topdown=False):
            if dp != inbox and not os.listdir(dp):
                try:
                    if now - os.stat(dp).st_mtime > 600:
                        os.rmdir(dp)
                except OSError:
                    pass
        if done:
            touched.add(dv["share"])
    for p in [p for p in IMPORT_SEEN if p not in live]:
        IMPORT_SEEN.pop(p, None)
    if touched:
        with lock:
            save_imports()
        for sh in touched:
            USAGE_CACHE.pop(sh, None)
        LIB.wake.set()
        STREAMS.wake.set()


def import_loop():
    time.sleep(45)
    while True:
        IMPORT_STATE["running"] = True
        try:
            import_pass()
        except Exception as e:  # noqa
            print(f"[nas-web] import: {e}", flush=True)
        IMPORT_STATE.update(running=False, last=time.time())
        IMPORT_WAKE.wait(30)
        IMPORT_WAKE.clear()


class ImportsHandler:
    """Mixed into server.Handler."""

    def imports_public(self):
        out = []
        for did, dv in sorted(ISTATE["devices"].items(), key=lambda kv: kv[1]["created"]):
            waiting = 0
            if mounted(dv["share"]):
                for dp, ds, fs in os.walk(os.path.join(share_root(dv["share"]), dv["inbox"])):
                    ds[:] = [d for d in ds if not d.startswith(".")]
                    waiting += sum(1 for f in fs if not f.startswith(".") and not f.endswith(".part"))
            out.append({"id": did, **{k: dv.get(k) for k in ("name", "share", "inbox", "pattern", "enabled", "created", "count",
                                                                 "bytes", "dups", "last", "recent", "error")}, "waiting": waiting})
        ips = sorted(host_ips(), key=lambda i: (not i["iface"].startswith("eth"), i["ip"].startswith("100.")))
        base = funnel_status()["url"] or f"http://{(ips or [{'ip': 'pi5'}])[0]['ip']}"
        return {"devices": out, "dav": base.rstrip("/") + "/dav/", "lan": [f"http://{i['ip']}/dav/" for i in ips],
                "user": self.user, "default": IMPORT_DEFAULT, "last_pass": IMPORT_STATE["last"]}

    def get_admin_imports(self):
        self.send_json(self.imports_public())

    def post_admin_imports(self):
        d = self.read_json()
        op = d.get("op")
        if op == "add":
            name = str(d.get("name", "")).strip()[:40]
            if not valid_name(name) or name.startswith("."):
                raise BadPath("give the phone a name (letters, digits, spaces)")
            if any(v["name"].lower() == name.lower() for v in ISTATE["devices"].values()):
                raise FileExistsError
            share = d.get("share") or "nas"
            pattern = str(d.get("pattern") or IMPORT_DEFAULT).strip()
            import_dest(pattern, "image", time.time(), name)   # validates the pattern
            root, _ = self.res(share, "", write=True)
            inbox = f"Inbox/{name}"
            os.makedirs(os.path.join(root, inbox), exist_ok=True)
            did = secrets.token_hex(4)
            with lock:
                ISTATE["devices"][did] = {"name": name, "share": share, "inbox": inbox, "pattern": pattern, "enabled": True,
                                          "created": time.time(), "count": 0, "bytes": 0, "recent": []}
                save_imports()
            log(self.user, self.ip, "import-add", f"{name}: {share}:/{inbox} → {pattern}")
            return self.send_json(self.imports_public())
        dv = ISTATE["devices"].get(d.get("id"))
        if not dv:
            return self.err(404, "not found")
        if op == "update":
            with lock:
                if "pattern" in d:
                    pattern = str(d["pattern"]).strip() or IMPORT_DEFAULT
                    import_dest(pattern, "image", time.time(), dv["name"])
                    dv["pattern"] = pattern
                if "enabled" in d:
                    dv["enabled"] = bool(d["enabled"])
                save_imports()
            log(self.user, self.ip, "import-update", f"{dv['name']}: {dv['pattern']}" + ("" if dv["enabled"] else " (paused)"))
        elif op == "remove":
            with lock:
                ISTATE["devices"].pop(d["id"], None)
                save_imports()
            log(self.user, self.ip, "import-remove", f"{dv['name']} (the inbox folder stays)")
        elif op == "run":
            IMPORT_WAKE.set()
        else:
            return self.err(400, "unknown op")
        self.send_json(self.imports_public())


__all__ = [n for n in dir() if not n.startswith("__")]   # everything, so `from x import *` shares it all
