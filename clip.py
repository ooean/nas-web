"""Shared clipboard and notepad between your own devices: paste on the phone, it shows up on the
computer a moment later (the page holds a long-poll open while it's visible).

DATA/clips.json: user -> {"ver", "items": [{id, t, text | file, name, size, mime, dev, pin}], "note": {text, t, dev}}
Files and pasted images: DATA/clips/<id>"""
from core import *  # noqa: F401,F403

CLIPS_FILE = os.path.join(DATA, "clips.json")
CLIPS_DIR = os.path.join(DATA, "clips")
CLIPS = read_json_file(CLIPS_FILE, {})
CLIP_COND = threading.Condition()
CLIP_MAX_ITEMS = 200
CLIP_MAX_FILE = 50 * 1024 * 1024
CLIP_KEEP_DAYS = 30
os.makedirs(CLIPS_DIR, exist_ok=True)


def clip_box(user):
    return CLIPS.setdefault(user, {"ver": 0, "items": [], "note": {"text": "", "t": 0, "dev": ""}})


def clip_changed(box):
    """Call with CLIP_COND held."""
    box["ver"] = box.get("ver", 0) + 1
    write_json_file(CLIPS_FILE, CLIPS)
    CLIP_COND.notify_all()


def device_label(ua):
    ua = ua or ""
    dev = ("iPhone" if "iPhone" in ua else "iPad" if "iPad" in ua or ("Macintosh" in ua and "Mobile" in ua) else
           "Android" if "Android" in ua else "Mac" if "Macintosh" in ua else "Windows" if "Windows" in ua else
           "Linux" if "Linux" in ua else "")
    app = ("Edge" if "Edg/" in ua else "Chrome" if ("Chrome/" in ua or "CriOS" in ua) else "Firefox" if ("Firefox/" in ua or "FxiOS" in ua)
           else "Safari" if "Safari/" in ua else "")
    return " · ".join(x for x in (dev, app) if x) or "a browser"


def clip_prune():
    """Drop unpinned items older than CLIP_KEEP_DAYS and files no item points at."""
    cut = time.time() - CLIP_KEEP_DAYS * 86400
    with CLIP_COND:
        keep_files = set()
        for user, box in CLIPS.items():
            before = len(box["items"])
            box["items"] = [i for i in box["items"] if i.get("pin") or i["t"] >= cut]
            keep_files |= {i["id"] for i in box["items"] if i.get("file")}
            if len(box["items"]) != before:
                clip_changed(box)
    try:
        for f in os.listdir(CLIPS_DIR):
            if f not in keep_files and time.time() - os.path.getmtime(os.path.join(CLIPS_DIR, f)) > 3600:
                os.remove(os.path.join(CLIPS_DIR, f))
    except OSError:
        pass


def clip_add(box, item):
    """Call with CLIP_COND held."""
    box["items"].insert(0, item)
    pins = [i for i in box["items"] if i.get("pin")]
    rest = [i for i in box["items"] if not i.get("pin")]
    for gone in rest[CLIP_MAX_ITEMS:]:
        if gone.get("file"):
            try:
                os.remove(os.path.join(CLIPS_DIR, gone["id"]))
            except OSError:
                pass
    keep = {i["id"] for i in pins + rest[:CLIP_MAX_ITEMS]}
    box["items"] = [i for i in box["items"] if i["id"] in keep]
    clip_changed(box)


class ClipHandler:
    def get_clip(self):
        """?since=<ver>&wait=1: hold the request until something changes (up to 25 s)."""
        q = self.query()
        since = int(q.get("since") or -1)
        deadline = time.time() + (25 if q.get("wait") else 0)
        with CLIP_COND:
            box = clip_box(self.user)
            while box["ver"] == since and time.time() < deadline:
                CLIP_COND.wait(max(0.1, deadline - time.time()))
                box = clip_box(self.user)
            out = {"ver": box["ver"], "items": box["items"], "note": box["note"], "me": device_label(self.headers.get("User-Agent"))}
        self.send_json(out)

    def post_clip(self):
        d = self.read_json()
        op = d.get("op")
        dev = device_label(self.headers.get("User-Agent"))
        with CLIP_COND:
            box = clip_box(self.user)
            if op == "add":
                text = str(d.get("text") or "")
                if not text.strip():
                    return self.err(400, "nothing to add")
                if len(text) > 200_000:
                    return self.err(400, "that's too long for the clipboard (200,000 characters)")
                clip_add(box, {"id": secrets.token_hex(6), "t": time.time(), "text": text, "dev": dev})
            elif op == "note":
                text = str(d.get("text") or "")
                if len(text) > 500_000:
                    return self.err(400, "the notepad is full (500,000 characters)")
                box["note"] = {"text": text, "t": time.time(), "dev": dev, "by": d.get("client") or ""}
                clip_changed(box)
            elif op in ("delete", "pin"):
                it = next((i for i in box["items"] if i["id"] == d.get("id")), None)
                if not it:
                    return self.err(404, "not found")
                if op == "pin":
                    it["pin"] = bool(d.get("pin", True))
                else:
                    box["items"].remove(it)
                    if it.get("file"):
                        try:
                            os.remove(os.path.join(CLIPS_DIR, it["id"]))
                        except OSError:
                            pass
                clip_changed(box)
            elif op == "clear":
                for it in box["items"]:
                    if not it.get("pin") and it.get("file"):
                        try:
                            os.remove(os.path.join(CLIPS_DIR, it["id"]))
                        except OSError:
                            pass
                box["items"] = [i for i in box["items"] if i.get("pin")]
                clip_changed(box)
            else:
                return self.err(400, "unknown op")
            self.send_json({"ok": True, "ver": box["ver"]})

    def post_clip_upload(self):
        """Raw body = the file; ?name=…  Images pasted into the page arrive here too."""
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0:
            return self.err(400, "empty file")
        if n > CLIP_MAX_FILE:
            return self.err(413, f"files up to {CLIP_MAX_FILE // 1024 // 1024} MB go through the clipboard; use Files for bigger ones")
        name = os.path.basename(self.query().get("name") or "file").strip()[:120] or "file"
        cid = secrets.token_hex(6)
        path = os.path.join(CLIPS_DIR, cid)
        left = n
        with open(path, "wb") as f:
            while left:
                chunk = self.rfile.read(min(left, 1024 * 1024))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)
        if left:
            os.remove(path)
            return self.err(400, "upload interrupted")
        mime = self.headers.get("Content-Type") or mimetypes.guess_type(name)[0] or "application/octet-stream"
        with CLIP_COND:
            clip_add(clip_box(self.user), {"id": cid, "t": time.time(), "file": True, "name": name, "size": n,
                                           "mime": mime.split(";")[0], "dev": device_label(self.headers.get("User-Agent"))})
        self.send_json({"ok": True, "id": cid})

    def get_clip_file(self):
        q = self.query()
        box = clip_box(self.user)
        it = next((i for i in box["items"] if i["id"] == q.get("id") and i.get("file")), None)
        if not it:
            raise FileNotFoundError
        path = os.path.join(CLIPS_DIR, it["id"])
        size = os.path.getsize(path)
        inline = q.get("inline") and it["mime"].startswith("image/") and it["mime"] != "image/svg+xml"
        self.send_response(200)
        self.send_header("Content-Type", it["mime"] if inline else "application/octet-stream")
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "private, max-age=86400")
        self.send_header("X-Content-Type-Options", "nosniff")
        disp = "inline" if inline else "attachment"
        self.send_header("Content-Disposition", f"{disp}; filename*=UTF-8''{urllib.parse.quote(it['name'])}")
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(path, "rb") as f:
            shutil.copyfileobj(f, self.wfile, 256 * 1024)


__all__ = [n for n in dir() if not n.startswith("__")]
