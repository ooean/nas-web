"""Share links: /s/<token> pages for one file, a folder (as a ZIP) or an album of photos and videos."""
from core import *  # noqa: F401,F403
from system import *  # noqa: F401,F403
from files import *  # noqa: F401,F403


class LinksHandler:
    """Mixed into server.Handler."""

    # --- share links
    def get_links(self):
        out = []
        for tok, l in sorted(LINKS.items(), key=lambda kv: -kv[1]["created"]):
            if l["user"] != self.user and not self.is_admin:
                continue
            try:
                _, full = resolve(l["share"], l["path"])
                exists = os.path.exists(full)
            except BadPath:
                exists = False
            if l.get("album"):
                exists = mounted(l["share"])
            out.append({"token": tok, "share": l["share"], "path": l["path"], "user": l["user"],
                        "created": l["created"], "exp": l.get("exp"), "password": bool(l.get("pw")),
                        "downloads": l.get("downloads", 0), "dir": l.get("dir", False), "exists": exists,
                        "expired": bool(l.get("exp") and l["exp"] < time.time()),
                        "album": len(l["album"]) if l.get("album") else None, "title": l.get("title")})
        self.send_json({"links": out, "public_url": funnel_status()["url"]})

    def post_links(self):
        d = self.read_json()
        op = d.get("op")
        if op == "create":
            if not self.fresh_auth():
                return
            root, full = self.res(d.get("share"), d.get("path"))
            if full == root:
                raise BadPath("share a folder inside the share, not the whole share")
            if not os.path.exists(full):
                raise FileNotFoundError
            days = float(d.get("days") or 0)
            pw = str(d.get("password") or "")
            tok = secrets.token_urlsafe(12)
            with lock:
                LINKS[tok] = {"share": d["share"], "path": os.path.relpath(full, root), "user": self.user,
                              "created": time.time(), "exp": time.time() + days * 86400 if days > 0 else None,
                              "pw": hash_pw(pw) if pw else None, "downloads": 0, "dir": os.path.isdir(full)}
                save_links()
            log(self.user, self.ip, "link-create", f"{d['share']}:/{LINKS[tok]['path']}")
            return self.send_json({"token": tok, "path": f"/s/{tok}"})
        if op == "album":
            if not self.fresh_auth():
                return
            share, paths = d.get("share"), d.get("paths")
            if not isinstance(paths, list) or not 1 <= len(paths) <= 2000:
                raise BadPath("pick between 1 and 2000 files")
            root, _ = self.res(share, "")
            rels = []
            for p in paths:
                _, full = self.res(share, p)
                if not os.path.isfile(full):
                    raise BadPath(f"“{os.path.basename(full)}” isn't a file")
                rel = os.path.relpath(full, root)
                if rel not in rels:
                    rels.append(rel)
            days = float(d.get("days") or 0)
            pw = str(d.get("password") or "")
            title = str(d.get("title") or "").strip()[:80] or (f"{len(rels)} photos" if len(rels) > 1 else os.path.basename(rels[0]))
            tok = secrets.token_urlsafe(12)
            with lock:
                LINKS[tok] = {"share": share, "path": "", "album": rels, "title": title, "user": self.user,
                              "created": time.time(), "exp": time.time() + days * 86400 if days > 0 else None,
                              "pw": hash_pw(pw) if pw else None, "downloads": 0, "dir": False}
                save_links()
            log(self.user, self.ip, "link-create", f"album “{title}” ({len(rels)} files)")
            return self.send_json({"token": tok, "path": f"/s/{tok}"})
        if op == "delete":
            tok = d.get("token")
            l = LINKS.get(tok)
            if not l or (l["user"] != self.user and not self.is_admin):
                return self.err(404, "not found")
            with lock:
                LINKS.pop(tok, None)
                save_links()
            log(self.user, self.ip, "link-delete", f"{l['share']}:/{l['path']}")
            return self.send_json({"ok": True})
        self.err(400, "unknown op")

    def public_link(self, method, path):
        """/s/<token> (page), /s/<token>/dl (download; POST with password=... if protected)."""
        parts = path.strip("/").split("/")
        tok = parts[1] if len(parts) > 1 else ""
        action = parts[2] if len(parts) > 2 else ""
        l = live_link(tok)
        full, why = None, None
        raw = LINKS.get(tok) if isinstance(tok, str) else None
        if raw and raw.get("album"):
            return self.album_link(method, tok, parts, l, raw)
        if not raw:
            why = "This link doesn't exist. It may have been revoked, or the address was cut off when it was copied."
        elif raw.get("exp") and raw["exp"] < time.time():
            why = f"This link expired on {datetime.fromtimestamp(raw['exp']).strftime('%b %d, %Y %H:%M')}."
        elif not l:
            why = "The person who shared this link can no longer access the file."
        else:
            try:
                _, full = resolve(l["share"], l["path"])
                if not mounted(l["share"]):
                    full, why = None, "The drive this file is on is unplugged right now. Try again later."
                elif not os.path.exists(full):
                    full, why = None, "The shared file was moved, renamed or deleted."
            except BadPath:
                full, why = None, "The shared file was moved to the trash."
        if not full:
            return self.link_page(None, None, why, 404)
        name = os.path.basename(full)
        if action != "dl":
            return self.link_page(l, full)
        if l.get("pw"):
            if method != "POST":
                return self.link_page(l, full)
            now = time.time()
            FAILED[self.ip] = [t for t in FAILED[self.ip] if now - t < 300]
            if len(FAILED[self.ip]) >= 8:
                return self.link_page(l, full, "Too many attempts. Wait a few minutes.", 429)
            n = int(self.headers.get("Content-Length") or 0)
            form = urllib.parse.parse_qs(self.rfile.read(min(n, 4096)).decode(errors="replace"))
            if not check_pw(form.get("password", [""])[0], l["pw"]):
                FAILED[self.ip].append(now)
                time.sleep(0.5)
                return self.link_page(l, full, "Wrong password.", 403)
        inline = bool(self.query().get("inline")) and not l.get("pw")
        if inline and self.query().get("stream") and STREAMS.ready_copy(full):
            return self.send_path(STREAMS.ready_copy(full), True)
        if not inline and not self.headers.get("Range"):
            with lock:
                l["downloads"] = l.get("downloads", 0) + 1
                save_links()
            log(f"link:{l['user']}", self.ip, "link-download", f"{l['share']}:/{l['path']}")
        self.user = l["user"]
        self.send_path(full, inline, log_as=f"link:{l['user']}")

    # --- albums: a page of photos and videos with a viewer, all without JavaScript
    def album_unlocked(self, tok, l):
        want = hmac.new(link_key(), f"{tok}|{l['pw']}".encode(), "sha256").hexdigest()[:32]
        return hmac.compare_digest(self.cookie("nas_album") or "", want)

    def album_link(self, method, tok, parts, l, raw):
        why = None
        if raw.get("exp") and raw["exp"] < time.time():
            why = f"This album expired on {datetime.fromtimestamp(raw['exp']).strftime('%b %d, %Y %H:%M')}."
        elif not l:
            why = "The person who shared this album can no longer open these files."
        elif not mounted(l["share"]):
            why = "The drive these files are on is unplugged right now. Try again later."
        if why:
            return self.link_page(None, None, why, 404)
        items = []   # (index, rel, full) of the files that are still there
        for i, rel in enumerate(l["album"]):
            try:
                _, full = resolve(l["share"], rel)
            except BadPath:
                continue
            if os.path.isfile(full):
                items.append((i, rel, full))
        action = parts[2] if len(parts) > 2 else ""
        if l.get("pw") and not self.album_unlocked(tok, l):
            if action in ("t", "v", "f", "dl", "zip"):
                return self.err(403, "this album needs its password")
            if action != "unlock" or method != "POST":
                return self.album_page(tok, l, items, locked=True)
            now = time.time()
            FAILED[self.ip] = [t for t in FAILED[self.ip] if now - t < 300]
            if len(FAILED[self.ip]) >= 8:
                return self.album_page(tok, l, items, locked=True, msg="Too many attempts. Wait a few minutes.", code=429)
            n = int(self.headers.get("Content-Length") or 0)
            form = urllib.parse.parse_qs(self.rfile.read(min(n, 4096)).decode(errors="replace"))
            if not check_pw(form.get("password", [""])[0], l["pw"]):
                FAILED[self.ip].append(now)
                time.sleep(0.5)
                return self.album_page(tok, l, items, locked=True, msg="Wrong password.", code=403)
            val = hmac.new(link_key(), f"{tok}|{l['pw']}".encode(), "sha256").hexdigest()[:32]
            age = int(min(7 * 86400, (l["exp"] - now) if l.get("exp") else 7 * 86400))
            self.send_response(303)
            self.send_header("Location", f"/s/{urllib.parse.quote(tok)}")
            self.send_header("Set-Cookie", f"nas_album={val}; HttpOnly; SameSite=Lax; Path=/s/{tok}; Max-Age={age}"
                             + ("; Secure" if self.https else ""))
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.user = l["user"]
        who = f"link:{l['user']}"
        if action in ("t", "v", "f", "dl") and len(parts) > 3:
            it = next((x for x in items if parts[3].isdigit() and x[0] == int(parts[3])), None)
            if not it:
                return self.err(404, "not found")
            full = it[2]
            if action in ("t", "v"):   # grid thumbnail / viewer-size picture (or a video's poster frame)
                out = STREAMS.poster(full) if stream_mod.is_video(full) else \
                    thumbnail(full, 360 if action == "t" else 2048) if os.path.splitext(full)[1].lower().lstrip(".") in THUMB_EXT else None
                if not out:
                    return self.err(404, "no picture")
                with open(out, "rb") as f:
                    return self._send_bytes(f.read(), "image/jpeg")
            if action == "f":
                copy = STREAMS.ready_copy(full) if stream_mod.is_video(full) else None
                return self.send_path(copy or full, True, log_as=who)
            if not self.headers.get("Range"):
                with lock:
                    l["downloads"] = l.get("downloads", 0) + 1
                    save_links()
                log(who, self.ip, "link-download", f"album “{l['title']}”: {it[1]}")
            return self.send_path(full, False, log_as=who)
        if action == "zip":
            with lock:
                l["downloads"] = l.get("downloads", 0) + 1
                save_links()
            log(who, self.ip, "link-download", f"album “{l['title']}” as ZIP ({len(items)} files)")
            return self.send_zip_list(l["title"], [(os.path.basename(f), f) for _, _, f in items], log_as=who)
        return self.album_page(tok, l, items)

    def album_page(self, tok, l, items, locked=False, msg=None, code=200):
        import html as H
        host = H.escape(os.uname().nodename)
        t = urllib.parse.quote(tok)
        exp = f"Expires {datetime.fromtimestamp(l['exp']).strftime('%b %d, %Y %H:%M')}" if l.get("exp") else ""
        vids = sum(stream_mod.is_video(f) for _, _, f in items)
        count = " · ".join(x for x in (f"{len(items) - vids} photo{'s' if len(items) - vids != 1 else ''}" if len(items) - vids else "",
                                        f"{vids} video{'s' if vids != 1 else ''}" if vids else "") if x)
        head = (f'<header><div class="kind">Album shared from {host}</div><h1>{H.escape(l["title"])}</h1>'
                f'<div class="meta">{H.escape(" · ".join(x for x in (count, exp) if x))}</div>')
        if locked:
            body = (head + (f'<p class="err">{H.escape(msg)}</p>' if msg else "") +
                    f'<form method="post" action="/s/{t}/unlock"><input type="password" name="password" placeholder="Password" '
                    f'required autofocus><button>Open</button></form></header>')
        else:
            size = sum(os.path.getsize(f) for _, _, f in items)
            head += f'<a class="btn" href="/s/{t}/zip">Download all <small>{fmt_size(size)} ZIP</small></a></header>'
            tiles, boxes = [], []
            for n, (i, rel, full) in enumerate(items):
                name = H.escape(os.path.basename(rel))
                vid = stream_mod.is_video(full)
                tiles.append(f'<a class="tile" href="#i{i}" aria-label="{name}"><img src="/s/{t}/t/{i}" loading="lazy" alt="">'
                             + ('<span class="play"></span>' if vid else "") + "</a>")
                prev = items[n - 1][0] if n else None
                nxt = items[n + 1][0] if n + 1 < len(items) else None
                media = (f'<video src="/s/{t}/f/{i}" poster="/s/{t}/t/{i}" controls playsinline preload="none"></video>' if vid
                         else f'<img src="/s/{t}/v/{i}" loading="lazy" alt="{name}">')
                boxes.append(f'<div class="lb" id="i{i}"><a class="bg" href="#_" aria-label="Close"></a><figure>{media}</figure>'
                             + (f'<a class="nav prev" href="#i{prev}" aria-label="Previous">‹</a>' if prev is not None else "")
                             + (f'<a class="nav next" href="#i{nxt}" aria-label="Next">›</a>' if nxt is not None else "")
                             + f'<div class="bar"><span>{name}</span><span>{n + 1} / {len(items)}</span>'
                             f'<a href="/s/{t}/dl/{i}">Download</a><a href="#_">Close</a></div></div>')
            body = head + f'<main class="grid">{"".join(tiles)}</main>' + "".join(boxes)
            if not items:
                body = head + '<p class="meta">The files in this album were moved or deleted.</p>'
        page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"><meta name="robots" content="noindex">
<meta name="color-scheme" content="light dark"><title>{H.escape(l["title"])} · {host}</title><style>
:root{{--bg:#f4f4f2;--fg:#0b0b0b;--mute:#7a7974;--card:#fcfcfb;--line:#e3e1dc;--acc:#2a78d6}}
@media (prefers-color-scheme:dark){{:root{{--bg:#111110;--fg:#f0efec;--mute:#9a9893;--card:#1a1a19;--line:#2f2f2c;--acc:#3987e5}}}}
*{{box-sizing:border-box}}html{{scroll-behavior:smooth}}body{{margin:0;font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,"Noto Sans KR",sans-serif;background:var(--bg);color:var(--fg);padding:max(20px,env(safe-area-inset-top)) 16px 40px}}
header{{max-width:1200px;margin:0 auto 18px;display:grid;gap:2px;justify-items:start}}h1{{font-size:24px;margin:2px 0;word-break:break-word}}.kind,.meta{{color:var(--mute);font-size:13px}}
.btn,button{{display:inline-flex;gap:8px;align-items:baseline;margin-top:12px;background:var(--acc);color:#fff;border:0;border-radius:10px;padding:9px 16px;font:inherit;font-weight:600;text-decoration:none;cursor:pointer}}.btn small{{opacity:.8;font-weight:500}}
form{{display:flex;gap:8px;flex-wrap:wrap;width:min(420px,100%)}}input{{flex:1;min-width:0;margin-top:12px;padding:9px 12px;border:1px solid var(--line);border-radius:10px;font:inherit;background:var(--card);color:inherit}}.err{{color:#d42f2f;margin:8px 0 0}}
.grid{{max-width:1200px;margin:0 auto;display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:6px}}
.tile{{position:relative;aspect-ratio:1;border-radius:10px;overflow:hidden;background:var(--line);display:block;animation:in .5s cubic-bezier(.2,.8,.2,1) both}}
.tile img{{width:100%;height:100%;object-fit:cover;display:block;transition:transform .35s cubic-bezier(.2,.8,.2,1)}}.tile:hover img{{transform:scale(1.04)}}
.play{{position:absolute;right:8px;bottom:8px;width:26px;height:26px;border-radius:50%;background:rgb(0 0 0/.55);backdrop-filter:blur(8px)}}.play::after{{content:"";position:absolute;left:10px;top:7px;border:6px solid transparent;border-left:9px solid #fff;border-right:0}}
.lb{{position:fixed;inset:0;display:none;place-items:center;z-index:9;background:rgb(10 10 10/.72);backdrop-filter:blur(22px) saturate(1.4);-webkit-backdrop-filter:blur(22px) saturate(1.4)}}
.lb:target{{display:grid;animation:fade .25s ease both}}.lb .bg{{position:absolute;inset:0}}
.lb figure{{margin:0;position:relative;max-width:96vw;max-height:84vh;animation:pop .35s cubic-bezier(.2,.9,.25,1.15) both}}
.lb img,.lb video{{display:block;max-width:96vw;max-height:84vh;border-radius:12px;box-shadow:0 20px 60px rgb(0 0 0/.45)}}
.nav{{position:absolute;top:50%;translate:0 -50%;width:48px;height:48px;border-radius:50%;display:grid;place-items:center;font-size:30px;line-height:1;color:#fff;text-decoration:none;background:rgb(255 255 255/.14);backdrop-filter:blur(10px)}}.prev{{left:14px}}.next{{right:14px}}
.bar{{position:absolute;left:50%;bottom:max(14px,env(safe-area-inset-bottom));translate:-50% 0;display:flex;gap:16px;align-items:center;color:#fff;font-size:13px;background:rgb(0 0 0/.4);backdrop-filter:blur(12px);padding:8px 16px;border-radius:999px;max-width:94vw;white-space:nowrap}}
.bar span:first-child{{overflow:hidden;text-overflow:ellipsis;max-width:40vw}}.bar a{{color:#fff;font-weight:600;text-decoration:none}}
@keyframes in{{from{{opacity:0;transform:scale(.96);filter:blur(6px)}}}}@keyframes fade{{from{{opacity:0}}}}@keyframes pop{{from{{opacity:0;transform:scale(.92);filter:blur(8px)}}}}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important;transition:none!important}}}}
</style></head><body>{body}</body></html>""".encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; "
                         "media-src 'self'; form-action 'self'; frame-ancestors 'none'")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(page)

    def send_zip_list(self, name, entries, log_as=None):
        """Stream a ZIP of (name in the zip, full path) pairs."""
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{urllib.parse.quote(name)}.zip")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

        class W:
            def __init__(s, out): s.out, s.n = out, 0
            def write(s, b): s.out.write(b); s.n += len(b); return len(b)
            def tell(s): return s.n
            def flush(s): s.out.flush()

        used = set()
        with zipfile.ZipFile(W(self.wfile), "w", zipfile.ZIP_STORED, allowZip64=True) as z:
            for arc, fp in entries:
                base, ext = os.path.splitext(arc)
                n = 2
                while arc.lower() in used:   # two photos called IMG_0001.JPG from different folders
                    arc, n = f"{base} ({n}){ext}", n + 1
                used.add(arc.lower())
                try:
                    zi = zipfile.ZipInfo.from_file(fp, arc)
                except (OSError, ValueError):
                    zi = arc
                with open(fp, "rb") as src, z.open(zi, "w", force_zip64=True) as dst:
                    shutil.copyfileobj(src, dst, CHUNK)

    def link_page(self, l, full, msg=None, code=200):
        import html as H
        host = H.escape(os.uname().nodename)
        body = ""
        if l and full:
            name = os.path.basename(full)
            isdir = os.path.isdir(full)
            size = "" if isdir else fmt_size(os.path.getsize(full))
            tok = urllib.parse.quote(self.path.strip("/").split("/")[1])
            exp = (f"Link expires {datetime.fromtimestamp(l['exp']).strftime('%b %d, %Y %H:%M')}"
                   if l.get("exp") else "")
            ext = os.path.splitext(name)[1].lower().lstrip(".")
            media = ""
            if not l.get("pw") and not isdir:
                src = f"/s/{tok}/dl?inline=1"
                if ext in ("jpg", "jpeg", "png", "gif", "webp", "avif", "bmp"):
                    media = f'<img src="{src}" alt="">'
                elif ext in stream_mod.VIDEO_EXT and STREAMS.ready_copy(full):
                    media = f'<video src="{src}&amp;stream=1" controls preload="metadata" playsinline></video>'
                elif ext in ("mp4", "webm", "m4v", "mov"):
                    media = f'<video src="{src}" controls preload="metadata"></video>'
                elif ext in ("mp3", "m4a", "ogg", "opus", "wav", "flac", "aac"):
                    media = f'<audio src="{src}" controls preload="metadata"></audio>'
            if l.get("pw"):
                form = (f'<form method="post" action="/s/{tok}/dl"><input type="password" name="password" '
                        f'placeholder="Password" required autofocus><button>Download</button></form>')
            else:
                form = f'<a class="btn" href="/s/{tok}/dl">Download{" as ZIP" if isdir else ""}</a>'
            body = (f'<div class="kind">{"Folder" if isdir else "File"} shared from {host}</div>'
                    f'<h1>{H.escape(name)}</h1><div class="meta">{H.escape(size)}'
                    f'{" · " if size and exp else ""}{H.escape(exp)}</div>{media}'
                    + (f'<p class="err">{H.escape(msg)}</p>' if msg else "") + form)
        else:
            body = f'<h1>Link unavailable</h1><p class="meta">{H.escape(msg or "")}</p>'
        page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">
<meta name="color-scheme" content="light dark"><title>Shared file · {host}</title><style>
body{{margin:0;min-height:100vh;display:grid;place-items:center;font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,"Noto Sans KR",sans-serif;background:#f4f4f2;color:#0b0b0b;padding:16px;box-sizing:border-box}}
.c{{background:#fcfcfb;border:1px solid #e3e1dc;border-radius:16px;padding:28px;width:min(560px,100%);box-sizing:border-box;box-shadow:0 4px 16px rgb(0 0 0/.06)}}
h1{{font-size:20px;margin:4px 0 2px;word-break:break-word}}.kind,.meta{{color:#7a7974;font-size:13px}}
img,video{{display:block;max-width:100%;max-height:60vh;margin:16px auto 0;border-radius:10px}}audio{{width:100%;margin-top:16px}}
.btn,button{{display:inline-block;margin-top:18px;background:#2a78d6;color:#fff;border:0;border-radius:8px;padding:10px 18px;font:inherit;font-weight:600;text-decoration:none;cursor:pointer}}
form{{display:flex;gap:8px;flex-wrap:wrap}}input{{flex:1;min-width:0;margin-top:18px;padding:9px 12px;border:1px solid #e3e1dc;border-radius:8px;font:inherit;background:transparent;color:inherit}}
.err{{color:#d42f2f;margin:12px 0 0}}
@media (prefers-color-scheme:dark){{body{{background:#111110;color:#f0efec}}.c{{background:#1a1a19;border-color:#2f2f2c}}input{{border-color:#2f2f2c}}.btn,button{{background:#3987e5}}.err{{color:#ef6060}}}}
</style></head><body><main class="c">{body}</main></body></html>""".encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; "
                         "media-src 'self'; form-action 'self'; frame-ancestors 'none'")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(page)


__all__ = [n for n in dir() if not n.startswith("__")]   # everything, so `from x import *` shares it all
