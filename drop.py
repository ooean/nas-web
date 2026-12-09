"""Drop boxes: secret upload-only addresses (/drop/<token>). Anything with the address can put files into
one folder, and nothing else: it can't list, read, overwrite or delete. Made for sending screenshots and
files from scripts and other machines, e.g. `curl -T shot.png https://<host>/drop/<token>/`."""
from core import *  # noqa: F401,F403
from system import *  # noqa: F401,F403
from files import *  # noqa: F401,F403
import notify

DROPS_FILE = os.path.join(DATA, "drops.json")
DROPS = read_json_file(DROPS_FILE, {})   # token -> {name, share, path, user, created, exp, max_mb, notify, count, bytes, last, recent}
DROP_PENDING = {}                        # token -> [file names] waiting for the batched phone alert
DROP_MAX_MB = 2048


def save_drops():
    write_json_file(DROPS_FILE, DROPS, backup=True)


def live_drop(tok):
    d = DROPS.get(tok) if isinstance(tok, str) else None
    if not d or (d.get("exp") and d["exp"] < time.time()):
        return None
    if sharer_access(d["user"], d["share"]) != "rw":
        return None
    return d


def drop_name(raw):
    """A safe file name from whatever the sender called it (never hidden, never a path)."""
    name = urllib.parse.unquote(raw or "").replace("\\", "/").split("/")[-1]
    name = "".join(c for c in name if c >= " " and c != "\x7f").strip().lstrip(".").strip()
    if not valid_name(name) or name.startswith(".upload-"):
        name = ""
    if len(name.encode()) > 200:
        base, ext = os.path.splitext(name)
        name = base.encode()[:200 - len(ext.encode())].decode(errors="ignore") + ext
    return name or datetime.now().strftime("upload %Y-%m-%d %H.%M.%S")


def drop_unique(folder, name):
    base, ext = os.path.splitext(name)
    cand = os.path.join(folder, name)
    i = 2
    while os.path.lexists(cand):
        cand = os.path.join(folder, f"{base} ({i}){ext}")
        i += 1
    return cand


def drop_notify_later(tok):
    def flush():
        with lock:
            names = DROP_PENDING.pop(tok, [])
            d = DROPS.get(tok)
        if not names or not d:
            return
        cfg = SETTINGS["alerts"]
        head = names[0] if len(names) == 1 else f"{len(names)} files"
        body = "\n".join(names[:10]) + (f"\n…and {len(names) - 10} more" if len(names) > 10 else "")
        try:
            notify.deliver(cfg, f"[{os.uname().nodename}] {head} in drop box “{d['name']}”",
                           f"Saved to {d['share']}:/{d['path']}\n{body}", "default", "inbox_tray")
        except Exception:
            pass
    t = threading.Timer(15, flush)
    t.daemon = True
    t.start()


class DropHandler:
    """Mixed into server.Handler."""

    # --- managing drop boxes (signed in)
    def drop_public(self, tok, d):
        return {"token": tok, "name": d["name"], "share": d["share"], "path": d["path"], "user": d["user"],
                "created": d["created"], "exp": d.get("exp"), "expired": bool(d.get("exp") and d["exp"] < time.time()),
                "max_mb": d.get("max_mb"), "notify": d.get("notify", False), "count": d.get("count", 0),
                "bytes": d.get("bytes", 0), "last": d.get("last"), "recent": d.get("recent", [])[:5]}

    def get_drops(self):
        out = [self.drop_public(t, d) for t, d in sorted(DROPS.items(), key=lambda kv: -kv[1]["created"])
               if d["user"] == self.user or self.is_admin]
        self.send_json({"drops": out, "public_url": funnel_status()["url"]})

    def post_drops(self):
        q = self.read_json()
        op, tok = q.get("op"), q.get("token")
        if op == "create":
            if not self.fresh_auth():
                return
            share = q.get("share") or "nas"
            rel = str(q.get("path") or "").strip().strip("/")
            if not rel:
                raise BadPath("pick a folder inside the share, not the share itself")
            root, full = self.res(share, rel, write=True)
            if os.path.exists(full) and not os.path.isdir(full):
                raise BadPath("that's a file, not a folder")
            os.makedirs(full, exist_ok=True)
            days = float(q.get("days") or 0)
            max_mb = int(q.get("max_mb") or 200)
            if not 1 <= max_mb <= DROP_MAX_MB:
                raise BadPath(f"max file size must be 1–{DROP_MAX_MB} MB")
            name = str(q.get("name") or "").strip()[:60] or os.path.basename(full)
            tok = "d" + secrets.token_urlsafe(18)
            with lock:
                DROPS[tok] = {"name": name, "share": share, "path": os.path.relpath(full, root), "user": self.user,
                              "created": time.time(), "exp": time.time() + days * 86400 if days > 0 else None,
                              "max_mb": max_mb, "notify": bool(q.get("notify")), "count": 0, "bytes": 0,
                              "last": None, "recent": []}
                save_drops()
            log(self.user, self.ip, "drop-create", f"“{name}” → {share}:/{DROPS[tok]['path']}")
            return self.send_json(self.drop_public(tok, DROPS[tok]))
        d = DROPS.get(tok) if isinstance(tok, str) else None
        if not d or (d["user"] != self.user and not self.is_admin):
            return self.err(404, "not found")
        if op == "notify":
            with lock:
                d["notify"] = bool(q.get("on"))
                save_drops()
            return self.send_json(self.drop_public(tok, d))
        if op == "delete":
            with lock:
                DROPS.pop(tok, None)
                save_drops()
            log(self.user, self.ip, "drop-delete", f"“{d['name']}”")
            return self.send_json({"ok": True})
        self.err(400, "unknown op")

    # --- the public side: /drop/<token>  (GET = upload page, PUT /drop/<token>/<name> or POST ?name=)
    def drop_request(self, method, path):
        parts = path.split("/", 3)   # "", "drop", token, name
        tok = parts[2] if len(parts) > 2 else ""
        d = live_drop(tok)
        if not d:
            return self.drop_reply(404, "This drop box doesn't exist or has expired.")
        if method == "GET":
            return self.drop_page(tok, d)
        if method not in ("PUT", "POST"):
            return self.drop_reply(405, "Use PUT /drop/<token>/<file name> or POST with ?name=")
        self.close_connection = True   # body may be left unread on error
        if not mounted(d["share"]):
            return self.drop_reply(503, "The drive for this drop box is unplugged.")
        raw = parts[3] if len(parts) > 3 and parts[3] else (self.query().get("name") or self.headers.get("X-Filename") or "")
        name = drop_name(raw)
        try:
            length = int(self.headers.get("Content-Length") or "")
        except ValueError:
            return self.drop_reply(411, "Content-Length is required (send a file, not a stream).")
        if length <= 0:
            return self.drop_reply(400, "The file is empty.")
        if length > d.get("max_mb", 200) * 1024 * 1024:
            return self.drop_reply(413, f"Files can be at most {d.get('max_mb', 200)} MB in this drop box.")
        try:
            root, folder = resolve(d["share"], d["path"])
            os.makedirs(folder, exist_ok=True)
            if shutil.disk_usage(folder).free < length + 256 * 1024 * 1024:
                return self.drop_reply(507, "The NAS is out of space.")
            quota_check(d["share"], folder, length)
        except BadPath as e:
            return self.drop_reply(409, f"The drop box folder is unavailable: {e}")
        except QuotaExceeded as e:
            return self.drop_reply(507, str(e))
        tmp = os.path.join(folder, f".upload-{secrets.token_hex(6)}.part")
        try:
            with open(tmp, "wb") as f:
                left = length
                while left > 0:
                    buf = self.rfile.read(min(CHUNK, left))
                    if not buf:
                        raise ConnectionResetError
                    f.write(buf)
                    left -= len(buf)
            with lock:   # pick the name and claim it in one step, so two uploads can't race for it
                target = drop_unique(folder, name)
                os.replace(tmp, target)   # (no hard links: the USB/SD drives may be exFAT)
        except (ConnectionResetError, BrokenPipeError, TimeoutError):
            return
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        saved = os.path.basename(target)
        with lock:
            d["count"] = d.get("count", 0) + 1
            d["bytes"] = d.get("bytes", 0) + length
            d["last"] = time.time()
            d["recent"] = [{"name": saved, "size": length, "t": d["last"]}] + d.get("recent", [])[:19]
            save_drops()
            first = tok not in DROP_PENDING
            if d.get("notify"):
                DROP_PENDING.setdefault(tok, []).append(saved)
        if d.get("notify") and first:
            drop_notify_later(tok)
        log(f"drop:{d['user']}", self.ip, "upload", f"{d['share']}:/{os.path.relpath(target, root)} (drop box “{d['name']}”)")
        LIB.wake.set()
        USAGE_CACHE.pop(d["share"], None)
        if stream_mod.is_video(target):
            STREAMS.wake.set()
        self.send_json({"ok": True, "name": saved, "size": length, "folder": f"{d['share']}:/{d['path']}"}, 201)

    def drop_reply(self, code, msg):
        self.close_connection = True
        self.send_json({"ok": False, "error": msg}, code)

    def drop_page(self, tok, d):
        import html as H
        host = H.escape(os.uname().nodename)
        page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">
<meta name="color-scheme" content="light dark"><title>Drop box · {host}</title><style>
body{{margin:0;min-height:100vh;display:grid;place-items:center;font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,"Noto Sans KR",sans-serif;background:#f4f4f2;color:#0b0b0b;padding:16px;box-sizing:border-box}}
.c{{background:#fcfcfb;border:1px solid #e3e1dc;border-radius:16px;padding:28px;width:min(520px,100%);box-sizing:border-box;box-shadow:0 4px 16px rgb(0 0 0/.06)}}
h1{{font-size:20px;margin:4px 0 2px}}.k,.m{{color:#7a7974;font-size:13px}}
label{{display:block;margin-top:18px;border:2px dashed #d3d1cb;border-radius:12px;padding:28px 12px;text-align:center;cursor:pointer}}
label.on{{border-color:#2f6fed;background:rgb(47 111 237/.06)}}input{{display:none}}
ul{{list-style:none;padding:0;margin:14px 0 0}}li{{display:flex;justify-content:space-between;gap:10px;padding:6px 0;border-top:1px solid #ecebe7;font-size:14px;word-break:break-all}}
.ok{{color:#1f8a4c}}.bad{{color:#c4312b}}
@media (prefers-color-scheme:dark){{body{{background:#111}}.c{{background:#1a1a19;border-color:#2c2b29;color:#eee}}label{{border-color:#3a3936}}li{{border-color:#2c2b29}}}}
</style></head><body><div class="c"><div class="k">Drop box on {host}</div><h1>{H.escape(d['name'])}</h1>
<div class="m">Files you add here go straight to the owner's NAS. You can't see what's already in it.
Up to {d.get('max_mb', 200)} MB per file.</div>
<label id="z">Tap to choose files, or drop them here<input id="f" type="file" multiple></label><ul id="l"></ul></div>
<script>
const z=document.getElementById("z"),f=document.getElementById("f"),l=document.getElementById("l");
async function send(files){{for(const file of files){{const li=document.createElement("li"),s=document.createElement("span");
li.textContent=file.name;li.append(s);s.textContent="sending…";l.prepend(li);
try{{const r=await fetch(location.pathname.replace(/\\/$/,"")+"/"+encodeURIComponent(file.name),{{method:"PUT",body:file}});
const j=await r.json();s.textContent=j.ok?"saved":j.error;s.className=j.ok?"ok":"bad";}}catch(e){{s.textContent="failed";s.className="bad";}}}}}}
f.onchange=()=>{{send([...f.files]);f.value="";}};
z.ondragover=(e)=>{{e.preventDefault();z.className="on";}};z.ondragleave=()=>z.className="";
z.ondrop=(e)=>{{e.preventDefault();z.className="";send([...e.dataTransfer.files]);}};
</script></body></html>"""
        body = page.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)


__all__ = [n for n in dir() if not n.startswith("__")]   # everything, so `from x import *` shares it all
