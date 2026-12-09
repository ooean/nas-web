"""WebDAV (/dav/<share>/...) with per-user app passwords."""
from core import *  # noqa: F401,F403
from system import *  # noqa: F401,F403
from files import *  # noqa: F401,F403


# ---------------------------------------------------------------- WebDAV app passwords
# WebDAV clients (Finder, Windows, phone file apps) send the password with every request and
# can't do 2FA, so they get their own revocable app passwords. Checking PBKDF2 on every request
# would be slow on the Pi, so a successful check is remembered for 10 minutes.

DAV_OK = {}  # sha256(user:password) -> (user, app id, until)
DAV_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


def new_app_password():
    return "-".join("".join(secrets.choice(DAV_ALPHABET) for _ in range(4)) for _ in range(4))


def dav_check(user, pw):
    k = hashlib.sha256(f"{user}:{pw}".encode()).hexdigest()
    hit = DAV_OK.get(k)
    now = time.time()
    if hit and hit[2] > now and user in USERS and any(a["id"] == hit[1] for a in USERS[user].get("app_passwords", [])):
        return hit[1]
    for a in (USERS.get(user) or {}).get("app_passwords", []):
        if check_pw(pw.replace(" ", "").lower(), a["h"]):
            DAV_OK[k] = (user, a["id"], now + 600)
            if len(DAV_OK) > 500:
                for kk in [kk for kk, v in DAV_OK.items() if v[2] < now]:
                    DAV_OK.pop(kk, None)
            return a["id"]
    return None


DAV_NS = "DAV:"
ET.register_namespace("D", DAV_NS)
DAV_JUNK = (".DS_Store", "._", "Thumbs.db", "desktop.ini", "~$")



# ---------------------------------------------------------------- HTTP

# ---------------------------------------------------------------- WebDAV  (/dav/<share>/<path>)

class DavHandler:
    """Mixed into Handler. Paths: /dav/ lists the shares, /dav/<share>/... is the share."""

    def dav_reply(self, code, body=b"", ctype="text/plain; charset=utf-8", headers=()):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        if body or code not in (204, 304):
            self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def dav_body(self, limit=1_000_000):
        """The request body (small XML bodies only)."""
        if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
            return b"".join(self.dav_chunks(limit))
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            raise BadPath("body too large")
        return self.rfile.read(n) if n else b""

    def dav_chunks(self, limit=None):
        """Yield the request body in pieces, for Content-Length or chunked bodies (Finder uses chunked)."""
        got = 0
        if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
            while True:
                line = self.rfile.readline(1024)
                if not line:
                    raise ConnectionResetError
                n = int(line.split(b";")[0].strip() or b"0", 16)
                if n == 0:
                    while self.rfile.readline(1024) not in (b"\r\n", b"\n", b""):
                        pass
                    return
                left = n
                while left:
                    b = self.rfile.read(min(CHUNK, left))
                    if not b:
                        raise ConnectionResetError
                    left -= len(b)
                    got += len(b)
                    if limit and got > limit:
                        raise BadPath("body too large")
                    yield b
                self.rfile.readline(8)
        else:
            left = int(self.headers.get("Content-Length") or 0)
            while left > 0:
                b = self.rfile.read(min(CHUNK, left))
                if not b:
                    raise ConnectionResetError
                left -= len(b)
                yield b

    def dav_auth(self):
        hdr = self.headers.get("Authorization", "")
        if not hdr.lower().startswith("basic "):
            return None
        try:
            user, _, pw = base64.b64decode(hdr[6:].strip()).decode("utf-8").partition(":")
        except (ValueError, UnicodeDecodeError):
            return None
        now = time.time()
        FAILED[self.ip] = [t for t in FAILED[self.ip] if now - t < 300]
        if len(FAILED[self.ip]) >= 8:
            return False
        app = dav_check(user, pw)
        if not app:
            FAILED[self.ip].append(now)
            log(user or "?", self.ip, "webdav-login-failed")
            time.sleep(0.5)
            return None
        a = next((a for a in USERS[user]["app_passwords"] if a["id"] == app), None)
        if a and (now - a.get("last", 0) > 300 or a.get("ip") != self.ip):
            with lock:
                a["last"], a["ip"] = now, self.ip
                save_users(USERS)
        return user

    def dav_split(self, urlpath):
        rel = urllib.parse.unquote(urlpath)[4:].strip("/")
        if "\0" in rel:
            raise BadPath("bad path")
        share, _, sub = rel.partition("/")
        return share, sub

    def dav_href(self, share, rel, isdir):
        parts = ["dav", share] + ([p for p in rel.split("/") if p] if rel else [])
        return "/" + "/".join(urllib.parse.quote(p, safe="") for p in parts) + ("/" if isdir else "")

    def dav(self, method):
        self.close_connection = self.close_connection or method in ("PUT",)
        try:
            if method == "OPTIONS":
                return self.dav_reply(200, headers=[("DAV", "1, 2"), ("MS-Author-Via", "DAV"),
                                                    ("Allow", "OPTIONS, GET, HEAD, PUT, DELETE, PROPFIND, PROPPATCH, MKCOL, COPY, MOVE, LOCK, UNLOCK")])
            user = self.dav_auth()
            if user is False:
                return self.dav_reply(429, "too many attempts, wait a few minutes")
            if not user:
                return self.dav_reply(401, "sign in with your user name and an app password",
                                      headers=[("WWW-Authenticate", 'Basic realm="pi5 NAS", charset="UTF-8"')])
            self.user, self.guest, self.is_admin = user, None, USERS[user]["role"] == "admin"
            if not self.is_admin:   # regular users only use the web page, inside their own folder
                return self.dav_reply(403, "this account can only be used on the web page")
            if self.from_internet:  # app passwords aren't a passkey sign-in: admins get nothing from the internet
                log(user, self.ip, "webdav-blocked", "internet")
                return self.dav_reply(403, "WebDAV is only available at home or over Tailscale")
            share, sub = self.dav_split(urllib.parse.urlparse(self.path).path)
            if not share:
                return self.dav_root(method)
            fn = getattr(self, "dav_" + method.lower(), None)
            if not fn:
                return self.dav_reply(405, "method not allowed")
            return fn(share, sub)
        except BadPath as e:
            self.dav_reply(404 if "unknown share" in str(e) else 403 if "trash" in str(e) or "outside" in str(e) else 400, str(e))
        except QuotaExceeded as e:
            self.dav_reply(507, str(e))
        except FileNotFoundError:
            self.dav_reply(404, "not found")
        except FileExistsError:
            self.dav_reply(405, "already exists")
        except (PermissionError, IsADirectoryError, NotADirectoryError) as e:
            self.dav_reply(403 if isinstance(e, PermissionError) else 409, "not allowed")
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception as e:  # noqa
            try:
                self.dav_reply(500, f"{type(e).__name__}: {e}")
            except Exception:
                pass

    # ---- PROPFIND
    def dav_props(self, href, full, isdir, name, share=None):
        D = "{DAV:}"
        r = ET.Element(D + "response")
        ET.SubElement(r, D + "href").text = href
        ps = ET.SubElement(r, D + "propstat")
        p = ET.SubElement(ps, D + "prop")
        st = os.stat(full)
        ET.SubElement(p, D + "displayname").text = name
        rt = ET.SubElement(p, D + "resourcetype")
        ET.SubElement(p, D + "getlastmodified").text = http_date(st.st_mtime)
        ET.SubElement(p, D + "creationdate").text = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(st.st_mtime))
        if isdir:
            ET.SubElement(rt, D + "collection")
            if share:
                u = shutil.disk_usage(full)
                ET.SubElement(p, D + "quota-available-bytes").text = str(u.free)
                ET.SubElement(p, D + "quota-used-bytes").text = str(u.used)
        else:
            ET.SubElement(p, D + "getcontentlength").text = str(st.st_size)
            ET.SubElement(p, D + "getcontenttype").text = mimetypes.guess_type(name)[0] or "application/octet-stream"
            ET.SubElement(p, D + "getetag").text = f'"{st.st_mtime_ns:x}-{st.st_size:x}"'
        sl = ET.SubElement(p, D + "supportedlock")
        le = ET.SubElement(sl, D + "lockentry")
        ET.SubElement(ET.SubElement(le, D + "lockscope"), D + "exclusive")
        ET.SubElement(ET.SubElement(le, D + "locktype"), D + "write")
        ET.SubElement(ps, D + "status").text = "HTTP/1.1 200 OK"
        return r

    def dav_multistatus(self, responses):
        ms = ET.Element("{DAV:}multistatus")
        ms.extend(responses)
        body = b'<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(ms)
        self.dav_reply(207, body, "application/xml; charset=utf-8")

    def dav_root(self, method):
        if method not in ("PROPFIND", "GET", "HEAD"):
            return self.dav_reply(403 if method != "OPTIONS" else 200, "pick a share folder")
        shares = [sid for sid in SHARES if access(self.user, sid) != "none" and mounted(sid)]
        if method != "PROPFIND":
            links = "".join(f'<li><a href="/dav/{sid}/">{html_escape(SHARES[sid]["name"])}</a></li>' for sid in shares)
            return self.dav_reply(200, f"<!doctype html><meta charset=utf-8><title>WebDAV</title><ul>{links}</ul>", "text/html; charset=utf-8")
        self.dav_body()
        D = "{DAV:}"
        r = ET.Element(D + "response")
        ET.SubElement(r, D + "href").text = "/dav/"
        ps = ET.SubElement(r, D + "propstat")
        p = ET.SubElement(ps, D + "prop")
        ET.SubElement(p, D + "displayname").text = os.uname().nodename
        ET.SubElement(ET.SubElement(p, D + "resourcetype"), D + "collection")
        ET.SubElement(ps, D + "status").text = "HTTP/1.1 200 OK"
        out = [r]
        if self.headers.get("Depth", "1") != "0":
            out += [self.dav_props(f"/dav/{sid}/", share_root(sid), True, sid, sid) for sid in shares]
        self.dav_multistatus(out)

    def dav_propfind(self, share, sub):
        self.dav_body()
        root, full = self.res(share, sub)
        if not os.path.lexists(full):
            raise FileNotFoundError
        if hidden_name(os.path.basename(full), os.path.dirname(full) == root):
            raise FileNotFoundError
        rel = "" if full == root else os.path.relpath(full, root)
        isdir = os.path.isdir(full)
        out = [self.dav_props(self.dav_href(share, rel, isdir), full, isdir, os.path.basename(full) if rel else share, share if not rel else None)]
        if isdir and self.headers.get("Depth", "1") != "0":
            with os.scandir(full) as it:
                for e in it:
                    if hidden_name(e.name, full == root):
                        continue
                    try:
                        d = e.is_dir()
                        out.append(self.dav_props(self.dav_href(share, os.path.join(rel, e.name) if rel else e.name, d), e.path, d, e.name))
                    except OSError:
                        continue
        self.dav_multistatus(out)

    def dav_proppatch(self, share, sub):
        """Accept (and mostly ignore) property changes; Windows needs this. Win32LastModifiedTime is applied."""
        body = self.dav_body()
        root, full = self.res(share, sub, write=True)
        if not os.path.lexists(full):
            raise FileNotFoundError
        names = []
        try:
            for el in ET.fromstring(body or b"<x/>").iter():
                if el.tag.endswith("}prop"):
                    for c in el:
                        names.append(c.tag)
                        if c.tag.endswith("Win32LastModifiedTime") and c.text:
                            t = email.utils.parsedate_to_datetime(c.text.strip()).timestamp()
                            os.utime(full, (t, t))
        except (ET.ParseError, TypeError, ValueError, OSError):
            pass
        D = "{DAV:}"
        r = ET.Element(D + "response")
        ET.SubElement(r, D + "href").text = self.dav_href(share, sub, os.path.isdir(full))
        ps = ET.SubElement(r, D + "propstat")
        p = ET.SubElement(ps, D + "prop")
        for n in names:
            ET.SubElement(p, n)
        ET.SubElement(ps, D + "status").text = "HTTP/1.1 200 OK"
        self.dav_multistatus([r])

    # ---- reading
    def dav_get(self, share, sub):
        root, full = self.res(share, sub)
        if os.path.isdir(full):
            rel = "" if full == root else os.path.relpath(full, root)
            items = sorted((e.name + ("/" if e.is_dir() else "") for e in os.scandir(full) if not hidden_name(e.name, full == root)), key=str.lower)
            links = "".join(f'<li><a href="{self.dav_href(share, os.path.join(rel, n.rstrip("/")) if rel else n.rstrip("/"), n.endswith("/"))}">{html_escape(n)}</a></li>' for n in items)
            return self.dav_reply(200, f"<!doctype html><meta charset=utf-8><title>{html_escape(share)}</title><ul>{links}</ul>", "text/html; charset=utf-8")
        if not os.path.isfile(full):
            raise FileNotFoundError
        self.send_path(full, True)

    dav_head = dav_get

    # ---- writing
    def dav_parent_ok(self, full):
        if not os.path.isdir(os.path.dirname(full)):
            raise NotADirectoryError   # 409 Conflict: the folder it goes into doesn't exist

    def dav_put(self, share, sub):
        root, full = self.res(share, sub, write=True)
        if full == root or os.path.isdir(full):
            return self.dav_reply(405, "that's a folder")
        name = os.path.basename(full)
        if not valid_name(name) or hidden_name(name, os.path.dirname(full) == root):
            raise BadPath("bad file name")
        self.dav_parent_ok(full)
        length = int(self.headers.get("Content-Length") or self.headers.get("X-Expected-Entity-Length") or 0)
        existed = os.path.isfile(full)
        if shutil.disk_usage(os.path.dirname(full)).free < length + 64 * 1024 * 1024:
            return self.dav_reply(507, "not enough free space")
        quota_check(share, full, length - (os.path.getsize(full) if existed else 0))
        tmp = os.path.join(os.path.dirname(full), f".upload-{secrets.token_hex(6)}.part")
        try:
            with open(tmp, "wb") as f:
                written, next_check = 0, max(length, 0) + 64 * 1024 * 1024
                for b in self.dav_chunks():
                    f.write(b)
                    written += len(b)
                    # chunked uploads (Finder) don't say their size up front, so the checks above
                    # saw 0: keep checking as it grows instead of filling the drive
                    if written > next_check:
                        next_check = written + 256 * 1024 * 1024
                        if shutil.disk_usage(os.path.dirname(full)).free < 64 * 1024 * 1024:
                            raise QuotaExceeded("not enough free space")
                        f.flush()
                        # the partial upload is already inside the folder (and counted there);
                        # what it replaces will go away
                        quota_check(share, full, -(os.path.getsize(full) if existed else 0))
            if written > length:
                quota_check(share, full, -(os.path.getsize(full) if existed else 0))
            if existed:
                try:
                    os.chmod(tmp, os.stat(full).st_mode & 0o7777)
                except OSError:
                    pass
            os.replace(tmp, full)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        size = os.path.getsize(full)
        if size and not name.startswith(DAV_JUNK):
            log(self.user, self.ip, "dav-upload", f"{share}:/{os.path.relpath(full, root)}")
            LIB.wake.set()
            IMPORT_WAKE.set()
            if stream_mod.is_video(full):
                STREAMS.wake.set()
        USAGE_CACHE.pop(share, None)
        self.dav_reply(204 if existed else 201, headers=[("ETag", f'"{os.stat(full).st_mtime_ns:x}-{size:x}"')])

    def dav_mkcol(self, share, sub):
        if self.dav_body(64):
            return self.dav_reply(415, "no body expected")
        root, full = self.res(share, sub, write=True)
        if os.path.lexists(full):
            return self.dav_reply(405, "already exists")
        if not valid_name(os.path.basename(full)) or hidden_name(os.path.basename(full), os.path.dirname(full) == root):
            raise BadPath("bad folder name")
        self.dav_parent_ok(full)
        os.mkdir(full)
        log(self.user, self.ip, "dav-new-folder", f"{share}:/{os.path.relpath(full, root)}")
        self.dav_reply(201)

    def dav_junk(self, full):
        """macOS/Office scratch files: deleted for good instead of filling the Trash."""
        n = os.path.basename(full)
        return n.startswith(DAV_JUNK) or (os.path.isfile(full) and os.path.getsize(full) == 0)

    def dav_delete(self, share, sub):
        root, full = self.res(share, sub, write=True)
        if full == root:
            return self.dav_reply(403, "cannot delete the share")
        if not os.path.lexists(full):
            raise FileNotFoundError
        if self.dav_junk(full):
            rm_any(full)
        else:
            trash_put(share, root, full, self.user)
            log(self.user, self.ip, "dav-trash", f"{share}:/{os.path.relpath(full, root)}")
            LIB.wake.set()
        USAGE_CACHE.pop(share, None)
        self.dav_reply(204)

    def dav_dest(self):
        dest = self.headers.get("Destination", "")
        p = urllib.parse.urlparse(dest).path
        if not (p == "/dav" or p.startswith("/dav/")):
            raise BadPath("the destination must be on this server")
        share, sub = self.dav_split(p)
        if not share:
            raise PermissionError
        root, full = self.res(share, sub, write=True)
        if full == root:
            raise PermissionError
        name = os.path.basename(full)
        if not valid_name(name) or hidden_name(name, os.path.dirname(full) == root):
            raise BadPath("bad name")
        return share, root, full

    def dav_copy(self, share, sub, move=False):
        self.dav_body()
        sroot, src = self.res(share, sub, write=move)
        if src == sroot:
            raise PermissionError
        if not os.path.lexists(src):
            raise FileNotFoundError
        dshare, droot, dst = self.dav_dest()
        if dst == src:
            return self.dav_reply(403, "source and destination are the same")
        if os.path.isdir(src) and dst.startswith(src + os.sep):
            return self.dav_reply(409, "cannot put a folder inside itself")
        self.dav_parent_ok(dst)
        existed = os.path.lexists(dst)
        if existed:
            if self.headers.get("Overwrite", "T").upper() == "F":
                return self.dav_reply(412, "already exists")
        size = tree_size(src)[0]
        quota_check(dshare, dst, size, exclude_from=src if move and dshare == share else None)
        same_fs = os.stat(os.path.dirname(src)).st_dev == os.stat(os.path.dirname(dst)).st_dev
        # replacing a folder (or a file with a folder, or the other way round) puts the old one
        # in the Trash; replacing a file with a file is an app saving: done in one atomic step
        swap = existed and (os.path.isdir(dst) or os.path.isdir(src))
        if move and same_fs:
            if swap:
                trash_put(dshare, droot, dst, self.user)
            os.replace(src, dst)
        else:
            # another drive (or a copy): build it under a hidden name, then put it in place,
            # so an interruption never leaves half a folder where the real one should be
            if shutil.disk_usage(os.path.dirname(dst)).free < size + 64 * 1024 * 1024:
                return self.dav_reply(507, "not enough free space")
            tmp = os.path.join(os.path.dirname(dst), f".upload-{secrets.token_hex(6)}.part")
            try:
                copy_any(src, tmp)
                if swap:
                    trash_put(dshare, droot, dst, self.user)
                os.replace(tmp, dst)
            finally:
                if os.path.lexists(tmp):
                    rm_any(tmp)
            if move:
                os.sync()   # the copy is on disk before the original goes
                rm_any(src)
        if not os.path.basename(dst).startswith(DAV_JUNK):
            log(self.user, self.ip, "dav-move" if move else "dav-copy",
                f"{share}:/{os.path.relpath(src, sroot)} → {dshare}:/{os.path.relpath(dst, droot)}")
            LIB.wake.set()
        USAGE_CACHE.pop(share, None)
        USAGE_CACHE.pop(dshare, None)
        self.dav_reply(204 if existed else 201)

    def dav_move(self, share, sub):
        self.dav_copy(share, sub, move=True)

    def dav_lock(self, share, sub):
        """Locks are granted but not enforced (Finder and Windows want them before they write)."""
        body = self.dav_body()
        root, full = self.res(share, sub, write=True)
        created = False
        if not os.path.lexists(full):
            self.dav_parent_ok(full)
            if not valid_name(os.path.basename(full)):
                raise BadPath("bad name")
            open(full, "ab").close()
            created = True
        token = self.headers.get("If", "").strip("()<> ") if not body else ""
        if not token.startswith("opaquelocktoken:"):
            token = "opaquelocktoken:" + secrets.token_hex(16)
        owner = ""
        try:
            o = ET.fromstring(body).find("{DAV:}owner") if body else None
            owner = ET.tostring(o[0]).decode() if o is not None and len(o) else (o.text or "") if o is not None else ""
        except ET.ParseError:
            pass
        timeout = "Second-3600"
        xml = ('<?xml version="1.0" encoding="utf-8"?>\n<D:prop xmlns:D="DAV:"><D:lockdiscovery><D:activelock>'
               '<D:locktype><D:write/></D:locktype><D:lockscope><D:exclusive/></D:lockscope>'
               f'<D:depth>{"infinity" if os.path.isdir(full) else "0"}</D:depth>'
               f'<D:owner>{owner if owner.startswith("<") else html_escape(owner)}</D:owner><D:timeout>{timeout}</D:timeout>'
               f'<D:locktoken><D:href>{token}</D:href></D:locktoken>'
               f'<D:lockroot><D:href>{html_escape(self.dav_href(share, sub, os.path.isdir(full)))}</D:href></D:lockroot>'
               '</D:activelock></D:lockdiscovery></D:prop>')
        self.dav_reply(201 if created else 200, xml, "application/xml; charset=utf-8", headers=[("Lock-Token", f"<{token}>")])

    def dav_unlock(self, share, sub):
        self.dav_body()
        self.res(share, sub)
        self.dav_reply(204)




__all__ = [n for n in dir() if not n.startswith("__")]   # everything, so `from x import *` shares it all
