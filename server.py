#!/usr/bin/env python3
"""pi5 NAS web interface: file browser for the Samba shares + admin dashboard.

Standard library + psutil only. Runs as the share owner so files it
writes look the same as files written over Samba. This file is the HTTP side
(routing, sign-in, file endpoints). The rest:
  core     settings, users, sessions, activity log, share paths
  system   live stats, services, the admin helper, SMART, Tailscale
  files    moves between drives, Trash, storage breakdown, thumbnails, indexes, size limits
  backup   NAS -> USB backup, offsite copy, restore test        alerts   alerts, heat governor, janitor
  dav      WebDAV                pi       Pi controls + terminal     links    share links and albums
  imports  phone photo import    archive  archive suggestions        summary  the weekly summary"""
from core import *  # noqa: F401,F403
from system import *  # noqa: F401,F403
from files import *  # noqa: F401,F403
from backup import *  # noqa: F401,F403
from alerts import *  # noqa: F401,F403
from dav import *  # noqa: F401,F403
from pi import *  # noqa: F401,F403
from links import *  # noqa: F401,F403
from imports import *  # noqa: F401,F403
from archive import *  # noqa: F401,F403
from summary import *  # noqa: F401,F403
from drop import *  # noqa: F401,F403
from network import *  # noqa: F401,F403
from watch import *  # noqa: F401,F403
from clip import *  # noqa: F401,F403
from reading import *  # noqa: F401,F403
from downloads import *  # noqa: F401,F403
from home import *  # noqa: F401,F403
from proxy import *  # noqa: F401,F403



class _CountingReader:
    """Wraps a request's rfile and counts bytes read from it."""

    def __init__(self, f):
        self.f, self.count = f, 0

    def read(self, n=-1):
        b = self.f.read(n)
        self.count += len(b)
        return b

    def readline(self, limit=-1):
        b = self.f.readline(limit)
        self.count += len(b)
        return b

    def __getattr__(self, name):
        return getattr(self.f, name)


GUEST_ENDPOINTS = {"GET": {"me", "shares", "list", "search", "file", "thumb", "stream", "doc", "docpage", "docbin", "timeline"}, "POST": {"logout"}}
# Regular (non-admin) users: their one folder, its trash, and their own sign-in settings. Nothing
# else - no dashboard, terminal, tools, sharing, WebDAV or other drives.
USER_ENDPOINTS = {
    "GET": GUEST_ENDPOINTS["GET"] | {"trash", "upload_status", "transfers", "passkeys"},
    "POST": {"logout", "mkdir", "rename", "move", "delete", "upload", "upload_chunk", "trash", "transfers_cancel",
             "password", "reauth", "2fa", "passkey", "passkey_reauth", "trusted"},
}


class Handler(DavHandler, BackupHandler, PiHandler, LinksHandler, ImportsHandler, ArchiveHandler, SummaryHandler, DropHandler,
              NetworkHandler, WatchHandler, ClipHandler, ReadingHandler, DownloadsHandler, HomeHandler, ProxyHandler,
              http.server.BaseHTTPRequestHandler):
    server_version = "pi5-nas"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    # --- helpers
    @property
    def proxied(self):
        # Requests from a local reverse proxy (Tailscale Funnel/serve) arrive from loopback.
        return self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1")

    @property
    def ip(self):
        ip = self.client_address[0]
        if self.proxied:
            # The proxy appends the real client address as the LAST X-Forwarded-For entry;
            # earlier entries can be forged by the client, so only trust the last one.
            xff = self.headers.get("X-Forwarded-For", "")
            if xff.strip():
                ip = xff.split(",")[-1].strip()
        return ip[7:] if ip.startswith("::ffff:") else ip

    @property
    def https(self):
        return self.proxied and self.headers.get("X-Forwarded-Proto", "") == "https"

    @property
    def from_internet(self):
        """True unless the request clearly comes from home or the tailnet. Fails closed:
        anything that arrives through the local proxy counts as internet unless Tailscale
        marked it as a tailnet request (a signed-in tailnet user, from a tailnet address,
        and not flagged as Funnel)."""
        if not self.proxied:
            return False  # a direct connection; the firewall only lets home and Tailscale in
        h = self.headers
        if h.get("Tailscale-Funnel-Request"):
            return True
        if not h.get("Tailscale-User-Login"):
            return True
        return not in_tailnet(self.ip)

    @property
    def passkey_only(self):
        """From the internet, admins must sign in / confirm with a passkey. Regular users (limited to
        one folder) may use their password, so they don't need a passkey or authenticator app."""
        if self.user and not self.is_admin:
            return False
        return SETTINGS["security"]["passkey_only_internet"] and self.from_internet

    def has_passkeys(self, u=None):
        return webauthn is not None and bool(USERS.get(u or self.user, {}).get("passkeys"))

    def send_json(self, obj, code=200, headers=None):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers.items() if isinstance(headers, dict) else headers or []):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def err(self, code, msg):
        self.send_json({"error": msg}, code)

    def read_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 1_000_000:
            raise BadPath("body too large")
        return json.loads(self.rfile.read(n) or b"{}")

    def session_user(self):
        cookie = self.headers.get("Cookie", "")
        for part in cookie.split(";"):
            k, _, v = part.strip().partition("=")
            if k == "nas_session":
                s = SESSIONS.get(tok_key(v))
                if s and s["exp"] > time.time() and (s["user"] in USERS or (s["user"].startswith("guest:") and live_guest(s["user"][6:]))):
                    self.sess_tok, self.sess = tok_key(v), s
                    return s["user"]
        return None

    def query(self):
        return {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()}

    def res(self, share, rel, write=False):
        """resolve() plus this user's share access and drive presence."""
        if share not in SHARES:
            raise BadPath("unknown share")
        a = access(self.user, share)
        if a == "none" or (write and a != "rw"):
            raise PermissionError
        if not mounted(share):
            raise BadPath("this drive is not connected")
        root, full = resolve(share, rel)
        base = self.box_full(share, root)
        if full != base and not full.startswith(base + os.sep):
            raise PermissionError
        return root, full

    def box_full(self, share, root):
        """The top folder this request may reach on `share`: the drive's root, or the folder a guest
        key / regular user is limited to."""
        if self.box and self.box[0] == share and self.box[1]:
            return os.path.realpath(os.path.join(root, self.box[1]))
        return root

    def box_rel(self, share):
        return self.box[1] if self.box and self.box[0] == share else ""

    guest = None
    user = None
    is_admin = False
    box = None        # (share, path) a guest or regular user is limited to
    sess = sess_tok = None
    confirmed_pk = False   # set by passkey_fresh: this action was confirmed with a passkey (not a password)

    def fresh_auth(self):
        """True if this session's password was checked recently; otherwise reply 403 {reauth} and return False."""
        if self.sess and time.time() - self.sess.get("auth", 0) < FRESH_AUTH:
            return True
        self.send_json({"error": "confirm it's you to continue", "reauth": True,
                        "passkey": self.has_passkeys(), "password": not self.passkey_only}, 403)
        return False

    def passkey_strict(self, setting="terminal_passkey"):
        """Whether a passkey (not just a password) is required: passkeys only work over https."""
        return bool(SETTINGS["security"][setting] and self.has_passkeys() and self.https)

    def passkey_fresh(self, setting="terminal_passkey", what="open the terminal", consume=True):
        """For the terminal and Pi controls: every action needs its own confirmation - a passkey, or a
        password where passkeys can't work (plain http at home, or no passkeys yet). A confirmation is
        single-use and expires after ONCE_TTL; signing in doesn't count. With the setting off, any
        confirmation from the last 10 minutes will do. Replies 403 {reauth} and returns False if not."""
        self.confirmed_pk = False   # handlers live across keep-alive requests: never reuse an earlier answer
        if not SETTINGS["security"][setting]:
            return self.fresh_auth()
        strict = self.passkey_strict(setting)
        o = (self.sess or {}).get("once")
        if o and time.time() - o["t"] < ONCE_TTL and (o.get("pk") or not strict):
            self.confirmed_pk = bool(o.get("pk"))   # the terminal signs straight in only after a passkey
            if consume:
                self.sess.pop("once", None)
            return True
        self.send_json({"error": f"confirm with a passkey to {what}" if strict else f"confirm it's you to {what}",
                        "reauth": True, "passkey": self.has_passkeys(), "password": not strict and not self.passkey_only}, 403)
        return False

    def admin_change_ok(self):
        """Gate for every admin change (POST /api/admin/...): a passkey check from the last
        FRESH_AUTH seconds. An admin with no passkey can't make changes until they add one.
        Only on plain http at home (where browsers refuse passkeys, e.g. ?local=1 while the
        internet is down) does a recent password check do instead."""
        if not SETTINGS["security"]["admin_passkey"]:
            return True
        if webauthn is None:   # python3-cryptography missing: passkeys can't work at all
            return self.fresh_auth()
        if not self.has_passkeys():
            self.err(403, "Admin changes need a passkey. Add one in Settings → Passkeys (on the https address), then try again.")
            return False
        if not self.https:
            return self.fresh_auth()
        if self.sess and time.time() - self.sess.get("pk", 0) < FRESH_AUTH:
            return True
        self.send_json({"error": "confirm with a passkey to make admin changes", "reauth": True,
                        "passkey": True, "password": False}, 403)
        return False

    def pi_fresh(self):
        return self.passkey_fresh("pi_passkey", "change Pi settings")

    def acct_locked(self, u):
        now = time.time()
        ACCT_FAILED[u] = [t for t in ACCT_FAILED[u] if now - t < ACCT_WINDOW]
        return len(ACCT_FAILED[u]) >= ACCT_MAX

    def acct_fail(self, u, why):
        ACCT_FAILED[u].append(time.time())
        if len(ACCT_FAILED[u]) == ACCT_MAX:
            log(u, self.ip, "account-locked", f"{ACCT_MAX} failed sign-ins in {ACCT_WINDOW // 60} min (last: {why})")
            threading.Thread(target=send_alert, daemon=True, args=(
                f"Sign-ins to '{u}' paused after {ACCT_MAX} failures",
                f"{ACCT_MAX} wrong passwords or codes for '{u}' in {ACCT_WINDOW // 60} minutes, the last from {self.ip} ({why}). "
                f"Password sign-in for this account is paused for up to {ACCT_WINDOW // 60} minutes; passkeys and remembered "
                "devices still work. If this wasn't you, change your password.", "warn")).start()

    # --- routing
    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def do_HEAD(self):
        self.route("GET")

    def _dav_only(self):
        self.route(self.command)

    do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_PROPFIND = do_PROPPATCH = do_MKCOL = do_COPY = do_MOVE = do_LOCK = do_UNLOCK = _dav_only

    def route(self, method):
        # Track how much of the request body handlers actually read. Any unread
        # body bytes would otherwise be parsed as the next request on this
        # keep-alive connection -- and the Funnel proxy reuses connections
        # across different visitors.
        raw = self.rfile
        self.rfile = _CountingReader(raw)
        try:
            self._route(method)
        finally:
            consumed, self.rfile = self.rfile.count, raw
            try:
                declared = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                declared = -1
            if declared < 0 or consumed < declared or self.headers.get("Transfer-Encoding"):
                self.close_connection = True

    def _route(self, method):
        path = urllib.parse.urlparse(self.path).path
        px = proxy_match(path)
        if px:   # an app under a path (proxy.py): /map, /music
            return self.proxy(*px)
        if path == "/dav" or path.startswith("/dav/"):
            return self.dav(self.command)
        is_drop = path.startswith("/drop/")
        if method not in ("GET", "POST") and not is_drop:
            return self.err(405, "method not allowed")
        try:
            if is_drop:
                return self.drop_request(method, path)
            if path.startswith("/s/"):
                return self.public_link(method, path)
            if not path.startswith("/api/"):
                return self.static(path)
            if method == "POST" and self.headers.get("X-Requested-With") != "nas-web":
                return self.err(403, "missing request header")
            if path == "/api/login" and method == "POST":
                return self.login()
            if path == "/api/hello":  # for the sign-in page: where passkeys work
                return self.send_json({"public_url": funnel_status()["url"], "passkeys": webauthn is not None,
                                       "internet": self.from_internet, "passkey_only": self.passkey_only})
            if path == "/api/passkey/login" and method == "POST":
                return self.passkey_login()
            if path == "/api/guest/redeem" and method == "POST":
                return self.guest_redeem()
            user = self.session_user()
            if not user:
                return self.err(401, "not logged in")
            self.user = user
            self.guest = live_guest(user[6:]) if user.startswith("guest:") else None
            self.is_admin = not self.guest and USERS[user]["role"] == "admin"
            name = path[5:].replace("/", "_").replace("-", "_")
            if self.is_admin and self.from_internet and self.sess.get("via") != "passkey" and not (method == "POST" and name == "logout"):
                # From the internet an admin session is worth nothing unless it began with a passkey
                # sign-in - not even read-only views. A password session from home or the tailnet
                # (the cookie works on the public address too) or one from before sessions recorded
                # how they began (no "via") is sent back to the sign-in page. A later passkey
                # confirmation doesn't upgrade it: only signing in with a passkey does.
                return self.send_json({"error": "From the internet, admins must sign in with a passkey", "passkey_only": True}, 401)
            self.set_box()
            if self.guest and name not in GUEST_ENDPOINTS.get(method, ()):
                return self.err(403, "guests can only browse and download")
            if not self.guest and not self.is_admin and name not in USER_ENDPOINTS.get(method, ()):
                return self.err(403, "your account can only use its own folder")
            fn = getattr(self, f"{method.lower()}_{name}", None)
            if not fn:
                return self.err(404, "not found")
            if name.startswith("admin_") and not self.is_admin:
                return self.err(403, "admin only")
            # admin_action checks inside, so everyday USB/SD mount & eject stay a single tap; the Minecraft
            # console has its own once-per-session passkey unlock (home.py)
            if method == "POST" and name.startswith("admin_") and name not in ("admin_action", "admin_mc_console") and not self.admin_change_ok():
                return
            return fn()
        except BadPath as e:
            self.err(400, str(e))
        except QuotaExceeded as e:
            self.err(507, str(e))
        except FileNotFoundError:
            self.err(404, "not found")
        except FileExistsError:
            self.err(409, "already exists")
        except PermissionError:
            self.err(403, "permission denied")
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:  # noqa
            try:
                self.err(500, f"{type(e).__name__}: {e}")
            except Exception:
                pass

    def set_box(self):
        if self.guest:
            self.box = (self.guest["share"], self.guest["path"]) if self.guest.get("path") else None
        elif not self.is_admin:
            f = user_folder(self.user)
            self.box = (f["share"], f["path"]) if f and f["path"] else None
        else:
            self.box = None

    def static(self, path):
        if path in ("/", ""):
            path = "/index.html"
        full = os.path.realpath(os.path.join(STATIC, path.lstrip("/")))
        if not full.startswith(STATIC + os.sep) or not os.path.isfile(full):
            full = os.path.join(STATIC, "index.html")
        if full.endswith(os.sep + "index.html") and not self.proxied:
            # A page opened over plain http on the LAN would send the password unencrypted.
            # Send the browser to the HTTPS address instead; "?local=1" stays here (e.g. when
            # the internet is down and the ts.net address can't be reached).
            url = funnel_status()["url"] or funnel_status()["tailnet_url"]
            if url and "local" not in self.query():
                self.send_response(302)
                self.send_header("Location", url + self.path)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
        with open(full, "rb") as f:
            body = f.read()
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text/") or ctype.endswith("javascript") else ""))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    # --- auth
    def login(self):
        data = self.read_json()
        u, p = str(data.get("username", "")).strip(), str(data.get("password", ""))
        # From the internet only passkeys work for admins; regular users (one folder, no admin
        # powers) may use their password.
        if self.passkey_only and not (u in USERS and USERS[u].get("role") != "admin"):
            return self.send_json({"error": "From the internet, this NAS only accepts passkeys for admins. "
                                   "Passwords still work at home or over Tailscale.", "passkey_only": True}, 403)
        now = time.time()
        FAILED[self.ip] = [t for t in FAILED[self.ip] if now - t < 300]
        if len(FAILED[self.ip]) >= 8:
            return self.err(429, "too many attempts, wait a few minutes")
        trusted = u in USERS and self.trusted_device(u)
        if u in USERS and not trusted and self.acct_locked(u):
            time.sleep(0.5)
            return self.err(429, "too many failed sign-ins for this account; wait 15 minutes or use a passkey")
        if u in USERS and check_pw(p, USERS[u]["hash"]):
            extra = []
            if USERS[u].get("totp") and not trusted:
                code = str(data.get("code", "")).strip()
                if not code:
                    return self.send_json({"error": "enter the code from your authenticator app", "need_code": True}, 401)
                if not self.check_second_factor(u, code):
                    FAILED[self.ip].append(now)
                    self.acct_fail(u, "wrong 2FA code")
                    log(u, self.ip, "login-failed", "wrong 2FA code")
                    time.sleep(0.5)
                    return self.send_json({"error": "wrong code", "need_code": True}, 401)
                if data.get("remember"):
                    extra.append(self.trust_device(u))
            return self.start_session(u, "login", extra)
        FAILED[self.ip].append(now)
        if u in USERS:
            self.acct_fail(u, "wrong password")
        log(u or "?", self.ip, "login-failed")
        time.sleep(0.5)
        self.err(401, "wrong username or password")

    def post_reauth(self):
        """Confirm the signed-in user's password (for sensitive changes)."""
        if self.passkey_only:
            return self.send_json({"error": "From the internet, confirm with a passkey", "passkey_only": True}, 403)
        now = time.time()
        FAILED[self.ip] = [t for t in FAILED[self.ip] if now - t < 300]
        if len(FAILED[self.ip]) >= 8 or self.acct_locked(self.user):
            return self.err(429, "too many attempts, wait a few minutes")
        if not check_pw(str(self.read_json().get("password", "")), USERS[self.user]["hash"]):
            FAILED[self.ip].append(now)
            self.acct_fail(self.user, "wrong password when confirming")
            log(self.user, self.ip, "reauth-failed")
            time.sleep(0.5)
            return self.err(400, "password is wrong")
        self.sess["auth"] = now
        self.sess["once"] = {"t": now, "pk": False}   # one terminal / Pi-control action (where passwords are allowed for those)
        save_sessions()
        self.send_json({"ok": True})

    def cookie(self, name):
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == name:
                return v
        return None

    def start_session(self, u, how="login", extra_cookies=()):
        tok = secrets.token_urlsafe(32)
        SESSIONS[tok_key(tok)] = {"user": u, "exp": time.time() + SESSION_TTL, "auth": time.time(),
                                  "via": "passkey" if how == "login-passkey" else "password"}
        if how == "login-passkey":
            SESSIONS[tok_key(tok)]["pk"] = time.time()
        save_sessions()
        log(u, self.ip, how)
        sec = "; Secure" if self.https else ""
        cookies = [("Set-Cookie", f"nas_session={tok}; HttpOnly; SameSite=Strict; Path=/; Max-Age={SESSION_TTL}{sec}")]
        cookies += [("Set-Cookie", c + sec) for c in extra_cookies]
        return self.send_json({"user": u, "role": USERS[u]["role"]}, headers=cookies)

    # "Remember this device": a 30-day cookie that skips the 2FA code (password still needed).
    TRUST_TTL = 30 * 86400

    def trusted_device(self, u):
        tok = self.cookie("nas_trust")
        if not tok:
            return False
        h = hashlib.sha256(tok.encode()).hexdigest()
        return any(hmac.compare_digest(t["h"], h) and t["exp"] > time.time() for t in USERS[u].get("trusted", []))

    def trust_device(self, u):
        tok = secrets.token_urlsafe(32)
        ua = self.headers.get("User-Agent", "")[:200]
        with lock:
            lst = [t for t in USERS[u].get("trusted", []) if t["exp"] > time.time()][-19:]
            lst.append({"h": hashlib.sha256(tok.encode()).hexdigest(), "exp": time.time() + self.TRUST_TTL,
                        "created": time.time(), "ua": ua, "ip": self.ip})
            USERS[u]["trusted"] = lst
            save_users(USERS)
        log(u, self.ip, "device-trusted")
        return f"nas_trust={tok}; HttpOnly; SameSite=Strict; Path=/; Max-Age={self.TRUST_TTL}"

    def post_trusted(self):
        d = self.read_json()
        if d.get("op") != "forget":
            return self.err(400, "unknown op")
        with lock:
            USERS[self.user].pop("trusted", None)
            save_users(USERS)
        log(self.user, self.ip, "devices-forgotten")
        self.send_json({"ok": True}, headers={"Set-Cookie": "nas_trust=; Path=/; Max-Age=0"})

    # --- passkeys (WebAuthn). Only over HTTPS: browsers refuse them on plain http.
    def webauthn_origin(self, client_origin=None):
        """(origin, rp_id) this request may use, or raise."""
        if webauthn is None:
            raise BadPath("passkeys need python3-cryptography (run setup.sh)")
        allowed = set()
        f = funnel_status()
        if f.get("tailnet_url"):
            allowed.add(f["tailnet_url"])
        host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host", "")
        if self.https and host and not host.startswith(("127.", "localhost", "[::1]")):
            allowed.add("https://" + host)
        if os.environ.get("NAS_WEB_TEST_ROOT"):  # test copy on localhost
            allowed.add("http://localhost:" + str(PORT))
        origin = client_origin if client_origin in allowed else (sorted(allowed)[0] if allowed else None)
        if not origin:
            raise BadPath("passkeys only work on the https:// address")
        return origin, urllib.parse.urlparse(origin).hostname

    def new_challenge(self, kind, user=None):
        now = time.time()
        for k in [k for k, v in CHALLENGES.items() if v["exp"] < now]:
            CHALLENGES.pop(k, None)
        ch = webauthn.b64u(secrets.token_bytes(32))
        CHALLENGES[ch] = {"kind": kind, "user": user, "exp": now + 300}
        return ch

    def take_challenge(self, client_data_b64, kind, user=None):
        try:
            cd = json.loads(webauthn.unb64u(client_data_b64))
        except Exception:
            raise BadPath("bad passkey response")
        c = CHALLENGES.pop(cd.get("challenge", ""), None)
        if not c or c["kind"] != kind or c["exp"] < time.time() or (user and c["user"] != user):
            raise BadPath("this passkey request expired; try again")
        return cd["challenge"], cd.get("origin")

    def get_passkeys(self):
        self.send_json([{"id": k["id"], "name": k.get("name"), "created": k.get("created"), "last": k.get("last"),
                         "synced": k.get("backed_up")} for k in USERS[self.user].get("passkeys", [])])

    def post_passkey(self):
        d = self.read_json()
        op, me = d.get("op"), USERS[self.user]
        if op in ("begin", "finish") and not self.fresh_auth():
            return
        if op == "begin":
            origin, rp_id = self.webauthn_origin(self.headers.get("Origin"))
            with lock:
                me.setdefault("webauthn_id", webauthn.b64u(secrets.token_bytes(16)))
                save_users(USERS)
            return self.send_json({
                "challenge": self.new_challenge("register", self.user),
                "rp": {"id": rp_id, "name": f"{os.uname().nodename} NAS"},
                "user": {"id": me["webauthn_id"], "name": self.user, "displayName": self.user},
                "pubKeyCredParams": [{"type": "public-key", "alg": a} for a in (-7, -8, -257)],
                "authenticatorSelection": {"residentKey": "required", "requireResidentKey": True, "userVerification": "required"},
                "excludeCredentials": [{"type": "public-key", "id": k["id"]} for k in me.get("passkeys", [])],
                "attestation": "none", "timeout": 120000})
        if op == "finish":
            r = d.get("response") or {}
            challenge, client_origin = self.take_challenge(r.get("clientDataJSON", ""), "register", self.user)
            origin, rp_id = self.webauthn_origin(client_origin)
            try:
                cred = webauthn.verify_registration(r, challenge, origin, rp_id)
            except (webauthn.WebAuthnError, KeyError, ValueError, IndexError) as e:
                return self.err(400, f"couldn't add the passkey: {e}")
            name = str(d.get("name") or "").strip()[:60] or "Passkey"
            with lock:
                if any(k["id"] == cred["id"] for u in USERS.values() for k in u.get("passkeys", [])):
                    return self.err(409, "that passkey is already registered")
                me.setdefault("passkeys", []).append({**cred, "name": name, "created": time.time(), "last": None, "rp": rp_id})
                save_users(USERS)
            log(self.user, self.ip, "passkey-added", name)
            return self.send_json({"ok": True})
        if op in ("delete", "rename"):
            with lock:
                keys = me.get("passkeys", [])
                k = next((k for k in keys if k["id"] == d.get("id")), None)
                if not k:
                    return self.err(404, "no such passkey")
                if op == "delete":
                    if len(keys) == 1 and self.passkey_only:
                        return self.err(409, "this is your last passkey; from the internet you couldn't sign in "
                                             "again without it. Remove it at home or over Tailscale.")
                    keys.remove(k)
                else:
                    k["name"] = str(d.get("name") or "").strip()[:60] or k["name"]
                save_users(USERS)
            log(self.user, self.ip, f"passkey-{op}", k["name"])
            return self.send_json({"ok": True})
        self.err(400, "unknown op")

    def passkey_login(self):
        """Unauthenticated: {op: begin} -> options; {op: finish, response} -> session."""
        now = time.time()
        FAILED[self.ip] = [t for t in FAILED[self.ip] if now - t < 300]
        if len(FAILED[self.ip]) >= 8:
            return self.err(429, "too many attempts, wait a few minutes")
        d = self.read_json()
        if d.get("op") == "begin":
            origin, rp_id = self.webauthn_origin(self.headers.get("Origin"))
            return self.send_json({"challenge": self.new_challenge("login"), "rpId": rp_id,
                                   "userVerification": "required", "allowCredentials": [], "timeout": 120000})
        if d.get("op") != "finish":
            return self.err(400, "unknown op")
        r = d.get("response") or {}
        challenge, client_origin = self.take_challenge(r.get("clientDataJSON", ""), "login")
        origin, rp_id = self.webauthn_origin(client_origin)
        found = next(((u, k) for u, info in USERS.items() for k in info.get("passkeys", []) if k["id"] == r.get("id")), None)
        if not found:
            FAILED[self.ip].append(now)
            log("?", self.ip, "login-failed", "unknown passkey")
            return self.err(401, "this passkey isn't registered here (it may have been removed)")
        u, k = found
        try:
            count = webauthn.verify_assertion(r, k, challenge, origin, rp_id)
        except (webauthn.WebAuthnError, KeyError, ValueError) as e:
            FAILED[self.ip].append(now)
            log(u, self.ip, "login-failed", f"passkey: {e}")
            return self.err(401, f"passkey sign-in failed: {e}")
        with lock:
            k.update(count=count, last=time.time())
            save_users(USERS)
        return self.start_session(u, "login-passkey")

    def post_passkey_reauth(self):
        """Signed in: {op: begin} -> options for this user's passkeys; {op: finish, response}
        marks the session as confirmed (sensitive changes) and passkey-checked (terminal)."""
        if not self.has_passkeys():
            return self.err(400, "you have no passkeys yet")
        now = time.time()
        FAILED[self.ip] = [t for t in FAILED[self.ip] if now - t < 300]
        if len(FAILED[self.ip]) >= 8:
            return self.err(429, "too many attempts, wait a few minutes")
        d = self.read_json()
        keys = USERS[self.user]["passkeys"]
        if d.get("op") == "begin":
            origin, rp_id = self.webauthn_origin(self.headers.get("Origin"))
            return self.send_json({"challenge": self.new_challenge("reauth", self.user), "rpId": rp_id,
                                   "userVerification": "required", "timeout": 120000,
                                   "allowCredentials": [{"type": "public-key", "id": k["id"]} for k in keys]})
        if d.get("op") != "finish":
            return self.err(400, "unknown op")
        r = d.get("response") or {}
        try:
            challenge, client_origin = self.take_challenge(r.get("clientDataJSON", ""), "reauth", self.user)
        except BadPath as e:
            log(self.user, self.ip, "reauth-failed", f"passkey: {e}")
            raise
        origin, rp_id = self.webauthn_origin(client_origin)
        k = next((k for k in keys if k["id"] == r.get("id")), None)
        if not k:
            FAILED[self.ip].append(now)
            log(self.user, self.ip, "reauth-failed", f"passkey: unknown id {str(r.get('id'))[:12]}")
            return self.err(403, "that passkey belongs to a different account")
        try:
            count = webauthn.verify_assertion(r, k, challenge, origin, rp_id)
        except (webauthn.WebAuthnError, KeyError, ValueError) as e:
            FAILED[self.ip].append(now)
            log(self.user, self.ip, "reauth-failed", f"passkey: {e}")
            return self.err(403, f"passkey check failed: {e}")
        with lock:
            k.update(count=count, last=now)
            save_users(USERS)
        self.sess["auth"] = self.sess["pk"] = now
        self.sess["once"] = {"t": now, "pk": True}    # one terminal / Pi-control action
        save_sessions()
        log(self.user, self.ip, "reauth-passkey", k.get("name") or "")
        self.send_json({"ok": True})

    def check_second_factor(self, u, code):
        with lock:
            user = USERS[u]
            c = totp.verify(user["totp"], code, user.get("totp_last", 0))
            if c is not None:
                user["totp_last"] = c
                save_users(USERS)
                return True
            norm = code.replace("-", "").replace(" ", "").lower()
            for i, h in enumerate(user.get("recovery", [])):
                if len(norm) == 10 and check_pw(norm, h):
                    user["recovery"].pop(i)
                    save_users(USERS)
                    log(u, self.ip, "2fa-recovery-code-used", f"{len(user['recovery'])} left")
                    return True
        return False

    def post_2fa(self):
        if self.from_internet and not self.fresh_auth():
            return
        d = self.read_json()
        op, me = d.get("op"), USERS[self.user]
        if op in ("begin", "disable") and not check_pw(str(d.get("password", "")), me["hash"]):
            return self.err(400, "password is wrong")
        with lock:
            if op == "begin":
                me["totp_pending"] = totp.new_secret()
                save_users(USERS)
                return self.send_json({"secret": me["totp_pending"],
                                       "uri": totp.uri(me["totp_pending"], self.user, f"{os.uname().nodename} NAS")})
            if op == "confirm":
                sec = me.get("totp_pending")
                c = totp.verify(sec, d.get("code", "")) if sec else None
                if c is None:
                    return self.err(400, "that code doesn't match; check the time on your phone and try again")
                codes = [secrets.token_hex(5) for _ in range(8)]
                me.update(totp=sec, totp_last=c, recovery=[hash_pw(x) for x in codes])
                me.pop("totp_pending", None)
                save_users(USERS)
                log(self.user, self.ip, "2fa-enabled")
                return self.send_json({"ok": True, "recovery": [f"{x[:5]}-{x[5:]}" for x in codes]})
            if op == "disable":
                for k in ("totp", "totp_last", "totp_pending", "recovery", "trusted"):
                    me.pop(k, None)
                save_users(USERS)
                log(self.user, self.ip, "2fa-disabled")
                return self.send_json({"ok": True})
        self.err(400, "unknown op")

    def post_logout(self):
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "nas_session":
                s = SESSIONS.pop(tok_key(v), None)
                save_sessions()
                if s:
                    log(s["user"], self.ip, "logout")
        self.send_json({"ok": True}, headers={"Set-Cookie": "nas_session=; Path=/; Max-Age=0"})

    def get_me(self):
        if self.guest:
            g = self.guest
            return self.send_json({"user": g["label"], "role": "guest", "host": os.uname().nodename,
                                   "guest": {"share": g["share"], "path": g["path"], "exp": g["exp"], "by": g["user"]},
                                   "thumbs": Image is not None, "ips": [], "public_url": funnel_status()["url"]})
        me = USERS[self.user]
        if me["role"] != "admin":
            f = user_folder(self.user)
            if f:
                key = f"{f['share']}:/{f['path']}"
                f["limit"] = SETTINGS["quotas"].get(key)
                full = os.path.join(share_root(f["share"]), f["path"])
                f["used"] = tree_size(full)[0] if f["limit"] and mounted(f["share"]) and os.path.isdir(full) else None
            return self.send_json({"user": self.user, "role": "user", "folder": f, "totp": bool(me.get("totp")),
                                   "recovery_left": len(me.get("recovery", [])),
                                   "passkeys": len(me.get("passkeys", [])), "passkeys_supported": webauthn is not None,
                                   "internet": self.from_internet, "passkey_only": False,
                                   "trusted": len([t for t in me.get("trusted", []) if t["exp"] > time.time()]),
                                   "host": os.uname().nodename, "ips": [], "public_url": funnel_status()["url"],
                                   "thumbs": Image is not None, "trash_days": SETTINGS["trash_days"], "alerts": 0, "alert_ids": []})
        self.send_json({"user": self.user, "role": me["role"], "totp": bool(me.get("totp")),
                        "recovery_left": len(me.get("recovery", [])),
                        "passkeys": len(me.get("passkeys", [])), "passkeys_supported": webauthn is not None,
                        "internet": self.from_internet, "passkey_only": self.passkey_only,
                        "security": SETTINGS["security"],
                        "trusted": len([t for t in me.get("trusted", []) if t["exp"] > time.time()]),
                        "host": os.uname().nodename, "ips": host_ips(), "ssh_user": SSH_USER,
                        "public_url": funnel_status()["url"], "thumbs": Image is not None,
                        "trash_days": SETTINGS["trash_days"],
                        "alerts": len(ASTATE["active"]) if me["role"] == "admin" else 0,
                        "alert_ids": [alert_id(k, v) for k, v in ASTATE["active"].items()] if me["role"] == "admin" else []})

    def post_password(self):
        if self.from_internet and not self.fresh_auth():
            return
        d = self.read_json()
        if not check_pw(str(d.get("current", "")), USERS[self.user]["hash"]):
            return self.err(400, "current password is wrong")
        new = str(d.get("new", ""))
        if len(new) < 8:
            return self.err(400, "use at least 8 characters")
        forget = bool(d.get("forget_keys"))
        with lock:
            me = USERS[self.user]
            me["hash"] = hash_pw(new)
            me.pop("trusted", None)  # a new password re-asks for the code everywhere
            if forget:
                me.pop("passkeys", None)
                me.pop("app_passwords", None)
                for k in [k for k, v in DAV_OK.items() if v[0] == self.user]:
                    DAV_OK.pop(k, None)
            save_users(USERS)
            # sign out every other browser; this one stays signed in
            gone = [k for k, s in SESSIONS.items() if s["user"] == self.user and k != self.sess_tok]
            for k in gone:
                SESSIONS.pop(k)
            self.sess["auth"] = time.time()
            save_sessions()
        log(self.user, self.ip, "password-changed",
            f"signed out {len(gone)} other session(s)" + ("; removed passkeys and app passwords" if forget else ""))
        self.send_json({"ok": True, "signed_out": len(gone)})

    # --- WebDAV app passwords
    def get_app_passwords(self):
        ips = sorted(host_ips(), key=lambda i: (not i["iface"].startswith("eth"), i["ip"].startswith("100.")))  # wired first
        base = funnel_status()["url"] or f"http://{(ips or [{'ip': 'pi5'}])[0]['ip']}"
        self.send_json({"url": base.rstrip("/") + "/dav/", "lan_url": [f"http://{i['ip']}/dav/" for i in ips],
                        "user": self.user,
                        "items": [{k: a.get(k) for k in ("id", "name", "created", "last", "ip")}
                                  for a in USERS[self.user].get("app_passwords", [])]})

    def post_app_passwords(self):
        d = self.read_json()
        me = USERS[self.user]
        if d.get("op") == "create":
            if not self.fresh_auth():
                return
            name = str(d.get("name", "")).strip()[:60] or "WebDAV"
            pw = new_app_password()
            with lock:
                lst = me.setdefault("app_passwords", [])
                if len(lst) >= 20:
                    return self.err(400, "that's 20 already; revoke some first")
                lst.append({"id": secrets.token_hex(6), "name": name, "h": hash_pw(pw), "created": time.time()})
                save_users(USERS)
            log(self.user, self.ip, "app-password-created", name)
            return self.send_json({"ok": True, "password": pw})
        if d.get("op") == "revoke":
            with lock:
                me["app_passwords"] = [a for a in me.get("app_passwords", []) if a["id"] != d.get("id")]
                save_users(USERS)
            for k in [k for k, v in DAV_OK.items() if v[1] == d.get("id")]:
                DAV_OK.pop(k, None)
            log(self.user, self.ip, "app-password-revoked")
            return self.send_json({"ok": True})
        self.err(400, "unknown op")

    # --- guest keys
    def guest_redeem(self):
        now = time.time()
        FAILED[self.ip] = [t for t in FAILED[self.ip] if now - t < 300]
        if len(FAILED[self.ip]) >= 8:
            return self.err(429, "too many attempts, wait a few minutes")
        code = norm_code(self.read_json().get("code", ""))
        gid = next((k for k, g in GUESTS.items() if norm_code(g["code"]) == code), None) if len(code) == 12 else None
        g = live_guest(gid)
        if not g:
            FAILED[self.ip].append(now)
            time.sleep(0.5)
            return self.err(401, "That key doesn't work. It may have expired or been revoked.")
        with lock:
            g["uses"] = g.get("uses", 0) + 1
            g["last"] = now
            save_guests()
        tok = secrets.token_urlsafe(32)
        ttl = int(min(SESSION_TTL, g["exp"] - now))
        SESSIONS[tok_key(tok)] = {"user": "guest:" + gid, "exp": now + ttl}
        save_sessions()
        log("guest:" + g["label"], self.ip, "login-guest", f"key by {g['user']} for {g['share']}:/{g['path']}")
        sec = "; Secure" if self.https else ""
        self.send_json({"ok": True, "share": g["share"], "path": g["path"]},
                       headers=[("Set-Cookie", f"nas_session={tok}; HttpOnly; SameSite=Strict; Path=/; Max-Age={ttl}{sec}")])

    def get_guests(self):
        now = time.time()
        out = [{"id": k, "code": g["code"], "label": g["label"], "share": g["share"], "path": g["path"],
                "user": g["user"], "created": g["created"], "exp": g["exp"], "uses": g.get("uses", 0),
                "last": g.get("last"), "expired": g["exp"] < now, "online": any(
                    s["user"] == "guest:" + k and s["exp"] > now for s in SESSIONS.values())}
               for k, g in sorted(GUESTS.items(), key=lambda kv: -kv[1]["created"])
               if g["user"] == self.user or self.is_admin]
        self.send_json({"guests": out, "public_url": funnel_status()["url"]})

    def post_guests(self):
        d = self.read_json()
        op = d.get("op")
        if op == "create":
            if not self.fresh_auth():
                return
            root, full = self.res(d.get("share"), d.get("path"))
            if not os.path.isdir(full):
                raise BadPath("pick a folder")
            hours = float(d.get("hours") or 0)
            if not 0 < hours <= 30 * 24:
                raise BadPath("pick how long the key should work")
            label = str(d.get("label") or "").strip()[:40] or "Guest"
            gid = secrets.token_hex(6)
            rel = "" if full == root else os.path.relpath(full, root)
            with lock:
                GUESTS[gid] = {"code": guest_code(), "label": label, "share": d["share"], "path": rel,
                               "user": self.user, "created": time.time(), "exp": time.time() + hours * 3600, "uses": 0}
                save_guests()
            log(self.user, self.ip, "guest-create", f"{label}: {d['share']}:/{rel} for {hours:g}h")
            return self.send_json({"id": gid, "code": GUESTS[gid]["code"]})
        g = GUESTS.get(d.get("id"))
        if not g or (g["user"] != self.user and not self.is_admin):
            return self.err(404, "not found")
        if op == "revoke":
            with lock:
                GUESTS.pop(d["id"], None)
                save_guests()
                for tok in [t for t, s in SESSIONS.items() if s["user"] == "guest:" + d["id"]]:
                    SESSIONS.pop(tok, None)
                save_sessions()
            log(self.user, self.ip, "guest-revoke", g["label"])
            return self.send_json({"ok": True})
        if op == "extend":
            hours = float(d.get("hours") or 0)
            if not 0 < hours <= 30 * 24:
                raise BadPath("bad duration")
            with lock:
                g["exp"] = max(g["exp"], time.time()) + hours * 3600
                save_guests()
            log(self.user, self.ip, "guest-extend", f"{g['label']} +{hours:g}h")
            return self.send_json({"ok": True, "exp": g["exp"]})
        self.err(400, "unknown op")

    # --- files
    def get_shares(self):
        out = []
        for s in SHARES:
            a = access(self.user, s)
            if a != "none":
                info = share_info(s)
                if self.guest:  # guests don't need disk paths or usage
                    info = {k: info[k] for k in ("id", "name", "mounted") if k in info}
                elif not self.is_admin:   # regular users: free space, but no disk details
                    info = {k: info[k] for k in ("id", "name", "mounted", "free", "total") if k in info}
                out.append({**info, "access": a})
        self.send_json(out)

    def get_list(self):
        q = self.query()
        share = q.get("share", "nas")
        if share in SHARES and not mounted(share):
            return self.err(503, "this drive is not connected")
        root, full = self.res(share, q.get("path"))
        entries = []
        with os.scandir(full) as it:
            for e in it:
                if hidden_name(e.name, full == root):
                    continue
                try:
                    st = e.stat()
                    entries.append({"name": e.name, "dir": e.is_dir(), "size": st.st_size if not e.is_dir() else None,
                                    "mtime": st.st_mtime})
                    if not e.is_dir() and stream_mod.is_video(e.name):
                        entries[-1]["stream"] = STREAMS.status(e.path, st)
                except OSError:
                    continue
        self.send_json({"path": "" if full == root else os.path.relpath(full, root), "entries": entries})

    def get_search(self):
        q = self.query()
        share, term = q.get("share", "nas"), q.get("q", "").lower().strip()
        if not term:
            return self.send_json([])
        root, base = self.res(share, q.get("path"))
        results = []
        for dirpath, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if not hidden_name(d, dirpath == root)]
            for n in dirs + files:
                if hidden_name(n, dirpath == root):
                    continue
                if term in n.lower():
                    full = os.path.join(dirpath, n)
                    isdir = n in dirs
                    try:
                        st = os.stat(full)
                    except OSError:
                        continue
                    results.append({"name": n, "dir": isdir, "path": os.path.relpath(full, root),
                                    "size": None if isdir else st.st_size, "mtime": st.st_mtime})
                    if not isdir and stream_mod.is_video(n):
                        results[-1]["stream"] = STREAMS.status(full, st)
                    if len(results) >= 300:
                        return self.send_json(results)
        # words inside documents (PDF, Word, Excel, PowerPoint, HWP, text)
        seen = {r["path"] for r in results}
        rel_base = "" if base == root else os.path.relpath(base, root)
        for p, snip in LIB.search_text(share, term, rel_base, 100):
            if not in_folder(p, rel_base):
                continue
            if p in seen:
                for r in results:
                    if r["path"] == p:
                        r["snippet"] = snip
                continue
            full = os.path.join(root, p)
            try:
                st = os.stat(full)
            except OSError:
                continue
            results.append({"name": os.path.basename(p), "dir": False, "path": p, "size": st.st_size,
                            "mtime": st.st_mtime, "snippet": snip})
        self.send_json(results)

    def get_timeline(self):
        q = self.query()
        share = q.get("share", "nas")
        root, base = self.res(share, q.get("path"))
        rel_base = "" if base == root else os.path.relpath(base, root)
        items = []
        for it in LIB.timeline(share, rel_base):
            if not in_folder(it["path"], rel_base):
                continue
            full = os.path.join(root, it["path"])
            if it["kind"] == "video":
                try:
                    it["stream"] = STREAMS.status(full, os.stat(full))
                except OSError:
                    continue
            items.append(it)
        self.send_json({"items": items, "indexing": LIB.state["running"], "last": LIB.state["last"]})

    def get_admin_dupes(self):
        share = self.query().get("share", "nas")
        if share not in SHARES:
            raise BadPath("unknown share")
        st = LIB.dupes.get(share) or {}
        groups = []
        root = share_root(share)
        for g in st.get("groups") or []:   # drop copies deleted since the scan
            items = [i for i in g["items"] if os.path.isfile(os.path.join(root, i["path"]))]
            if len(items) > 1:
                groups.append({**g, "items": items, "wasted": g["size"] * (len(items) - 1)})
        self.send_json({"running": bool(st.get("running")), "progress": st.get("progress", 0), "phase": st.get("phase"),
                        "error": st.get("error"), "t": st.get("t"), "files": st.get("files"), "groups": groups[:500],
                        "wasted": sum(g["wasted"] for g in groups), "count": len(groups)})

    def post_admin_dupes(self):
        d = self.read_json()
        share = d.get("share", "nas")
        if share not in SHARES or not mounted(share):
            raise BadPath("that drive is not connected")
        if d.get("op") == "scan":
            if not LIB.find_dupes(share, share_root(share)):
                return self.err(409, "already looking")
            log(self.user, self.ip, "find-duplicates", share)
            return self.send_json({"ok": True})
        self.err(400, "unknown op")

    def get_file(self):
        q = self.query()
        root, full = self.res(q.get("share", "nas"), q.get("path"))
        self.send_path(full, bool(q.get("inline")))

    # --- document viewer (PDF / Word / Excel / PowerPoint / HWP)
    def _doc_target(self):
        q = self.query()
        _, full = self.res(q.get("share", "nas"), q.get("path"))
        if not os.path.isfile(full):
            raise FileNotFoundError
        return q, full

    def get_doc(self):
        _, full = self._doc_target()
        try:
            self.send_json(DOCS.info(full))
        except docview.DocError as e:
            self.err(422, str(e))

    def _send_bytes(self, body, ctype):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "private, max-age=86400")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def get_docpage(self):
        q, full = self._doc_target()
        try:
            page = max(1, int(q.get("page", 1)))
            width = min(2400, max(400, int(q.get("w", 1600)) // 200 * 200))
            out = DOCS.page_image(full, page, width)
        except ValueError:
            return self.err(400, "bad page")
        except docview.DocError as e:
            return self.err(422, str(e))
        with open(out, "rb") as f:
            self._send_bytes(f.read(), "image/jpeg")

    def get_docbin(self):
        q, full = self._doc_target()
        try:
            ext, body = docview.embedded_image(full, q.get("name", ""))
        except (docview.DocError, ValueError, KeyError):
            return self.err(404, "no such picture")
        ctype = {"jpg": "image/jpeg", "jpeg": "image/jpeg"}.get(ext, "image/" + ext)
        self._send_bytes(body, ctype)

    def get_stream(self):
        """The small streaming copy of a video (404 if there isn't one yet)."""
        q = self.query()
        _, full = self.res(q.get("share", "nas"), q.get("path"))
        copy = STREAMS.ready_copy(full) if os.path.isfile(full) else None
        if not copy:
            return self.err(404, "no streaming copy yet")
        self.send_path(copy, True)

    def send_path(self, full, inline, log_as=None):
        """Send a file (with Range support), or a folder as a streamed ZIP."""
        if os.path.isdir(full):
            return self.send_zip(full, log_as)
        if not self.headers.get("Range", "").startswith("bytes=") or self.headers.get("Range", "").startswith("bytes=0-"):
            note_opened(full)
        size = os.path.getsize(full)
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        name = os.path.basename(full)
        start, end = 0, size - 1
        rng = self.headers.get("Range")
        if rng and rng.startswith("bytes="):
            a, _, b = rng[6:].split(",")[0].partition("-")
            if a:
                start = int(a)
                end = int(b) if b else size - 1
            else:
                start = max(0, size - int(b))
            end = min(end, size - 1)
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
        partial = rng is not None
        self.send_response(206 if partial else 200)
        disp = "inline" if inline else "attachment"
        # never render HTML/SVG from the share inline in our origin
        if disp == "inline" and (ctype in ("text/html", "image/svg+xml", "application/xhtml+xml") or ctype.endswith("javascript")):
            ctype = "text/plain"
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Disposition", f"{disp}; filename*=UTF-8''{urllib.parse.quote(name)}")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "sandbox")
        if partial:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(full, "rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                buf = f.read(min(CHUNK, left))
                if not buf:
                    break
                self.wfile.write(buf)
                left -= len(buf)

    def send_zip(self, folder, log_as=None):
        name = os.path.basename(folder.rstrip("/")) or "share"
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

        log(log_as or self.user, self.ip, "download-folder", name)
        is_root = any(folder.rstrip("/") == share_root(s) for s in SHARES)
        with zipfile.ZipFile(W(self.wfile), "w", zipfile.ZIP_STORED, allowZip64=True) as z:
            for dirpath, dirs, files in os.walk(folder):
                at_root = is_root and dirpath.rstrip("/") == folder.rstrip("/")
                dirs[:] = [d for d in dirs if not hidden_name(d, at_root)]
                for fn in files:
                    if hidden_name(fn, False):
                        continue
                    fp = os.path.join(dirpath, fn)
                    if os.path.islink(fp):   # could point outside the share (or the guest's folder)
                        continue
                    arc = os.path.join(name, os.path.relpath(fp, folder))
                    try:
                        zi = zipfile.ZipInfo.from_file(fp, arc)
                    except (OSError, ValueError):
                        zi = arc
                    with open(fp, "rb") as src, z.open(zi, "w", force_zip64=True) as dst:
                        shutil.copyfileobj(src, dst, CHUNK)

    def post_upload(self):
        self.close_connection = True  # body may be left unread on error
        q = self.query()
        share = q.get("share", "nas")
        root, folder = self.res(share, q.get("path"), write=True)
        rel = q.get("name", "").replace("\\", "/").strip("/")
        parts = rel.split("/")
        if not all(valid_name(p) for p in parts):
            raise BadPath("bad file name")
        _, target = self.res(share, os.path.relpath(os.path.join(folder, *parts), root), write=True)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if os.path.exists(target) and q.get("overwrite") != "1":
            raise FileExistsError
        length = int(self.headers.get("Content-Length") or 0)
        if shutil.disk_usage(os.path.dirname(target)).free < length + 64 * 1024 * 1024:
            return self.err(507, "not enough free space")
        quota_check(share, target, length - (os.path.getsize(target) if os.path.isfile(target) else 0))
        tmp = os.path.join(os.path.dirname(target), f".upload-{secrets.token_hex(6)}.part")
        try:
            with open(tmp, "wb") as f:
                left = length
                while left > 0:
                    buf = self.rfile.read(min(CHUNK, left))
                    if not buf:
                        raise ConnectionResetError
                    f.write(buf)
                    left -= len(buf)
            os.replace(tmp, target)
            keep_mtime(target, q)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        log(self.user, self.ip, "upload", f"{share}:/{os.path.relpath(target, root)}")
        LIB.wake.set()
        USAGE_CACHE.pop(share, None)
        if stream_mod.is_video(target):
            STREAMS.wake.set()
        self.send_json({"ok": True})

    # --- resumable uploads: the browser sends 8 MB chunks; a dropped connection resumes
    # from the last chunk the server has. The key identifies the file (name, size, mtime).
    def upload_target(self, q):
        share = q.get("share", "nas")
        root, folder = self.res(share, q.get("path"), write=True)
        rel = q.get("name", "").replace("\\", "/").strip("/")
        parts = rel.split("/")
        if not all(valid_name(p) for p in parts):
            raise BadPath("bad file name")
        _, target = self.res(share, os.path.relpath(os.path.join(folder, *parts), root), write=True)
        key = q.get("key", "")
        if not (8 <= len(key) <= 64 and key.isalnum()):
            raise BadPath("bad upload key")
        part = os.path.join(os.path.dirname(target), f".upload-{key}.part")
        return share, root, target, part

    def get_upload_status(self):
        q = self.query()
        _, _, target, part = self.upload_target(q)
        self.send_json({"offset": os.path.getsize(part) if os.path.exists(part) else 0,
                        "exists": os.path.exists(target)})

    def post_upload_chunk(self):
        self.close_connection = True  # body may be left unread on error
        q = self.query()
        share, root, target, part = self.upload_target(q)
        offset, total = int(q.get("offset", 0)), int(q.get("size", 0))
        length = int(self.headers.get("Content-Length") or 0)
        if length > 64 * 1024 * 1024 or offset < 0 or total < 0 or offset + length > total:
            raise BadPath("bad chunk")
        have = os.path.getsize(part) if os.path.exists(part) else 0
        if offset == 0:
            if os.path.exists(target) and q.get("overwrite") != "1":
                raise FileExistsError
            os.makedirs(os.path.dirname(target), exist_ok=True)
            if shutil.disk_usage(os.path.dirname(target)).free < total - have + 64 * 1024 * 1024:
                return self.err(507, "not enough free space")
            quota_check(share, target, total - (os.path.getsize(target) if os.path.isfile(target) else 0))
        if offset != have:
            return self.send_json({"error": "offset mismatch", "offset": have}, 409)
        with open(part, "r+b" if offset else "wb") as f:
            f.seek(offset)
            left = length
            while left > 0:
                buf = self.rfile.read(min(CHUNK, left))
                if not buf:
                    f.truncate()
                    raise ConnectionResetError
                f.write(buf)
                left -= len(buf)
            f.truncate()
            new = f.tell()
        PARTS[part] = time.time()
        if new >= total:
            if os.path.exists(target) and q.get("overwrite") != "1":
                raise FileExistsError
            os.replace(part, target)
            keep_mtime(target, q)
            PARTS.pop(part, None)
            log(self.user, self.ip, "upload", f"{share}:/{os.path.relpath(target, root)}")
            LIB.wake.set()
            USAGE_CACHE.pop(share, None)
            if stream_mod.is_video(target):
                STREAMS.wake.set()
        if offset == 0 or new >= total:
            with lock:
                write_json_file(PARTS_FILE, PARTS)
        self.send_json({"offset": new, "done": new >= total})

    def get_thumb(self):
        q = self.query()
        _, full = self.res(q.get("share", "nas"), q.get("path"))
        if not os.path.isfile(full):
            return self.err(404, "no thumbnail")
        if stream_mod.is_video(full):
            out = STREAMS.poster(full)
        elif os.path.splitext(full)[1].lower().lstrip(".") not in THUMB_EXT:
            return self.err(404, "no thumbnail")
        else:
            out = thumbnail(full)
        if not out:
            return self.err(404, "no thumbnail")
        with open(out, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "private, max-age=86400")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    # --- trash
    def get_trash(self):
        share = self.query().get("share", "nas")
        root, _ = self.box_res(share)
        items = [i for i in trash_list(root) if in_folder(i["orig"], self.box_rel(share))]
        self.send_json({"items": items, "size": sum(i["size"] or 0 for i in items), "days": SETTINGS["trash_days"],
                        "can_write": access(self.user, share) == "rw"})

    def post_trash(self):
        d = self.read_json()
        share, op = d.get("share"), d.get("op")
        root, _ = self.box_res(share, write=True)
        done = []
        mine = None
        if self.box_rel(share):   # limited to a folder: only its own deleted items
            mine = {i["id"] for i in trash_list(root, limit=10 ** 7) if in_folder(i["orig"], self.box_rel(share))}
        if op == "empty":
            ids = [i["id"] for i in trash_list(root, limit=10 ** 7)] if mine is None else list(mine)
        else:
            ids = d.get("ids") or []
            if mine is not None and not all(i in mine for i in ids):
                raise PermissionError
        for tid in ids:
            if op == "restore":
                done.append(trash_restore(root, tid))
                log(self.user, self.ip, "restore", f"{share}:/{done[-1]}")
            elif op in ("delete", "empty"):
                trash_delete(root, tid)
            else:
                return self.err(400, "unknown op")
        if op in ("delete", "empty"):
            log(self.user, self.ip, "trash-" + op, f"{share}: {len(ids)} item(s)")
        USAGE_CACHE.pop(share, None)
        self.send_json({"ok": True, "restored": done})

    def box_res(self, share, write=False):
        """res() for the user's top folder on `share` (the drive root unless they're limited)."""
        if share not in SHARES:
            raise BadPath("unknown share")
        return self.res(share, self.box_rel(share), write)

    def post_mkdir(self):
        d = self.read_json()
        if not valid_name(d.get("name", "")):
            raise BadPath("bad folder name")
        root, folder = self.res(d.get("share"), d.get("path"), write=True)
        os.mkdir(os.path.join(folder, d["name"]))
        log(self.user, self.ip, "new-folder", f"{d.get('share')}:/{os.path.relpath(os.path.join(folder, d['name']), root)}")
        self.send_json({"ok": True})

    def post_rename(self):
        d = self.read_json()
        if not valid_name(d.get("new_name", "")):
            raise BadPath("bad name")
        root, full = self.res(d.get("share"), d.get("path"), write=True)
        if full in (root, self.box_full(d.get("share"), root)):
            raise BadPath("cannot rename the share")
        dst = os.path.join(os.path.dirname(full), d["new_name"])
        if os.path.exists(dst):
            raise FileExistsError
        os.rename(full, dst)
        log(self.user, self.ip, "rename", f"{os.path.basename(full)} → {d['new_name']}")
        LIB.wake.set()
        self.send_json({"ok": True})

    def post_move(self):
        d = self.read_json()
        if d.get("to_share") and d["to_share"] != d.get("share"):
            return self.move_between_drives(d)
        root, dest = self.res(d.get("share"), d.get("dest"), write=True)
        if not os.path.isdir(dest):
            raise BadPath("destination is not a folder")
        for p in d.get("paths", []):
            _, full = self.res(d.get("share"), p, write=True)
            if full in (root, self.box_full(d.get("share"), root)) or dest == full or dest.startswith(full + os.sep):
                raise BadPath("cannot move a folder into itself")
            target = os.path.join(dest, os.path.basename(full))
            if os.path.exists(target):
                raise FileExistsError
            quota_check(d.get("share"), target, tree_size(full)[0], exclude_from=full)
            shutil.move(full, target)
            log(self.user, self.ip, "move", f"{p} → /{os.path.relpath(dest, root)}")
        LIB.wake.set()
        self.send_json({"ok": True})

    def move_between_drives(self, d):
        job = self.queue_move(d.get("share"), d["to_share"], d.get("dest"), d.get("paths", []))
        self.send_json({"ok": True, "job": transfer_public(job)})

    def queue_move(self, src_share, dst_share, dest_rel, paths):
        """Start copying `paths` to another drive in the background (then the originals are removed)."""
        _, dest = self.res(dst_share, dest_rel, write=True)
        if not os.path.isdir(dest):
            raise BadPath("destination is not a folder")
        fulls, total, files = [], 0, 0
        for p in paths:
            root, full = self.res(src_share, p, write=True)
            if full in (root, self.box_full(src_share, root)):
                raise BadPath("cannot move the whole drive")
            if os.path.lexists(os.path.join(dest, os.path.basename(full))):
                raise FileExistsError
            b, n = tree_size(full)
            fulls.append(full); total += b; files += n
        if not fulls:
            raise BadPath("nothing to move")
        busy = sum(j["total"] - j["done"] for j in TRANSFERS.values()
                   if j["dst_share"] == dst_share and j["status"] in ("queued", "running"))
        free = shutil.disk_usage(dest).free
        if free < total + busy + 64 * 1024 * 1024:
            raise QuotaExceeded(f"Not enough space on {SHARES[dst_share]['name']}: needs {fmt_size(total)}, {fmt_size(max(0, free - busy))} free")
        quota_check(dst_share, os.path.join(dest, "x"), total)
        TRANSFER_SEQ[0] += 1
        jid = f"{int(time.time())}-{TRANSFER_SEQ[0]}"
        job = {"id": jid, "user": self.user, "ip": self.ip, "src_share": src_share, "dst_share": dst_share,
               "dest": "" if dest == share_root(dst_share) else os.path.relpath(dest, share_root(dst_share)),
               "dest_full": dest, "paths": fulls, "names": [os.path.basename(f) for f in fulls],
               "status": "queued", "error": None, "total": total, "done": 0, "files": files, "files_done": 0,
               "current": None, "started": None, "finished": None, "moved": [], "cancel": False, "tmp": None,
               "copied": {}, "item_bytes": 0, "left": 0}
        TRANSFERS[jid] = job
        threading.Thread(target=transfer_run, args=(job,), daemon=True, name="transfer").start()
        return job

    def get_transfers(self):
        mine = [transfer_public(j) for j in TRANSFERS.values() if j["user"] == self.user or self.is_admin]
        self.send_json({"transfers": sorted(mine, key=lambda j: j["id"])})

    def post_transfers_cancel(self):
        d = self.read_json()
        j = TRANSFERS.get(d.get("id"))
        if not j or (j["user"] != self.user and not self.is_admin):
            raise FileNotFoundError
        j["cancel"] = True
        self.send_json({"ok": True})

    def post_delete(self):
        d = self.read_json()
        share = d.get("share")
        permanent = bool(d.get("permanent"))
        for p in d.get("paths", []):
            root, full = self.res(share, p, write=True)
            if full in (root, self.box_full(share, root)):
                raise BadPath("cannot delete the share")
            if permanent:
                rm_any(full)
            else:
                trash_put(share, root, full, self.user)
            log(self.user, self.ip, "delete" if permanent else "trash", f"{share}:/{p.lstrip('/')}")
        USAGE_CACHE.pop(share, None)
        self.send_json({"ok": True})

    # --- folder size limits
    def get_admin_quotas(self):
        out = []
        for key, limit in SETTINGS["quotas"].items():
            share, _, rel = key.partition(":")
            if share not in SHARES:
                continue
            full = os.path.join(share_root(share), rel.strip("/"))
            ok = mounted(share) and os.path.isdir(full)
            used = tree_size(full)[0] if ok else None
            out.append({"key": key, "share": share, "path": rel.strip("/"), "limit": limit,
                        "used": used, "over": used is not None and used > limit, "missing": mounted(share) and not ok})
        self.send_json(sorted(out, key=lambda x: (x["share"], x["path"])))

    def post_admin_quotas(self):
        d = self.read_json()
        root, full = self.res(d.get("share"), d.get("path"))
        if not os.path.isdir(full):
            raise BadPath("pick a folder")
        key = f"{d.get('share')}:/" + ("" if full == root else os.path.relpath(full, root))
        gb = float(d.get("limit_gb") or 0)
        with lock:
            if gb <= 0:
                SETTINGS["quotas"].pop(key, None)
            else:
                SETTINGS["quotas"][key] = int(gb * 1024 ** 3)
            save_settings()
        log(self.user, self.ip, "quota", f"{key} = {gb:g} GB" if gb > 0 else f"{key} removed")
        self.send_json({"ok": True})

    # --- admin
    def get_admin_stats(self):
        # ?since=<t>: only the samples after t (the dashboard polls every second)
        since = float(self.query().get("since") or 0)
        rpm, pwm = read_fan()
        vm, sw = psutil.virtual_memory(), psutil.swap_memory()
        freq = psutil.cpu_freq()
        nets = {}
        for name, addrs in psutil.net_if_addrs().items():
            if name == "lo":
                continue
            v4 = [a.address for a in addrs if a.family.name == "AF_INET"]
            st = psutil.net_if_stats().get(name)
            nets[name] = {"ip": v4, "up": bool(st and st.isup), "speed": st.speed if st else 0}
        try:
            with open("/proc/device-tree/model") as f:
                model = f.read().strip("\0\n")
        except OSError:
            model = "Linux"
        self.send_json({
            "host": os.uname().nodename, "model": model, "kernel": os.uname().release,
            "uptime": time.time() - psutil.boot_time(),
            "load": os.getloadavg(), "cores": psutil.cpu_count(),
            "per_core": psutil.cpu_percent(percpu=True),
            "freq": freq.current if freq else None,
            "mem": {"total": vm.total, "used": vm.total - vm.available, "pct": vm.percent},
            "swap": {"total": sw.total, "used": sw.used},
            "root": dict(zip(("total", "used", "free"), shutil.disk_usage("/"))),
            "shares": cached("shares", 5, lambda: [share_info(s) for s in SHARES]),
            "nets": nets, "throttled": cached("throttled", 5, throttled),
            "smb_clients": cached("smb", 5, smb_clients),
            "fan": {"rpm": rpm, "pwm": pwm},
            "history": [x for x in HISTORY if x["t"] > since] if since else list(HISTORY),
            "sessions": len({s["user"] for s in SESSIONS.values() if s["exp"] > time.time()}),
            "alerts": sorted(({**v, "id": alert_id(k, v)} for k, v in ASTATE["active"].items()), key=lambda a: (a["level"] != "crit", -a["t"])),
            "backup": {"last_ok": BSTATE.get("last_ok"), "running": BACKUP["running"],
                       "enabled": SETTINGS["backup"]["enabled"], "check": (BSTATE.get("verify") or {}).get("t"),
                       "check_bad": len((BSTATE.get("verify") or {}).get("bad") or [])},
            "notify": bool(SETTINGS["alerts"]["ntfy_url"] or (SETTINGS["alerts"]["email"]["host"] and SETTINGS["alerts"]["email"]["to"])),
        })

    def get_admin_history(self):
        rng = {"1h": 3600, "24h": 86400, "7d": 7 * 86400, "30d": 30 * 86400, "90d": 90 * 86400}
        self.send_json(METRICS.query(rng.get(self.query().get("range"), 86400)))

    def get_admin_storage(self):
        q = self.query()
        self.send_json({"smart": smart_info(bool(q.get("refresh"))), "helper": helper_version(),
                        "usb": {"mounted": mounted("usb"), "present": usb_present()},
                        "sd": {"mounted": mounted("sd"), "present": drive_present("sd")},
                        "shares": [share_info(s) for s in SHARES],
                        "root": dict(zip(("total", "used", "free"), shutil.disk_usage("/"))),
                        "job": JOB})

    def get_admin_library(self):
        self.send_json(LIB.summary())

    def post_admin_library(self):
        LIB.wake.set()
        self.send_json({"ok": True})

    def get_admin_streams(self):
        self.send_json(STREAMS.summary() | {"settings": SETTINGS["streams"], "temp": read_temp(), "top": stream_temp_top()})

    def post_admin_streams(self):
        d = self.read_json()
        op = d.get("op")
        if op == "settings":
            c = SETTINGS["streams"]
            with lock:
                c["max_temp"] = max(55, min(stream_temp_top(), int(d.get("max_temp", c["max_temp"]))))
                c["resume_temp"] = max(45, min(c["max_temp"] - 3, int(d.get("resume_temp", c["resume_temp"]))))
                c["night_only"] = bool(d.get("night_only", c["night_only"]))
                c["start_hour"] = int(d.get("start_hour", c["start_hour"])) % 24
                c["end_hour"] = int(d.get("end_hour", c["end_hour"])) % 24
                save_settings()
            log(self.user, self.ip, "settings", "video conversions")
            return self.send_json(STREAMS.summary() | {"settings": c, "temp": read_temp(), "top": stream_temp_top()})
        if op in ("pause", "resume"):
            STREAMS.set_paused(op == "pause")
        elif op == "retry":
            STREAMS.retry_failed()
        elif op == "scan":
            STREAMS.wake.set()
        else:
            return self.err(400, "unknown op")
        log(self.user, self.ip, "streams-" + op)
        self.send_json(STREAMS.summary() | {"settings": SETTINGS["streams"], "temp": read_temp(), "top": stream_temp_top()})

    def get_admin_usage(self):
        q = self.query()
        share = q.get("share", "nas")
        root, full = self.res(share, q.get("path"))
        m = usage_map(share, bool(q.get("refresh")))
        rel = "" if full == root else os.path.relpath(full, root)
        if rel not in m["dirs"]:
            m = usage_map(share, True)
            if rel not in m["dirs"]:
                raise FileNotFoundError
        items = []
        for k in m["kids"].get(rel, []):
            kr = os.path.join(rel, k) if rel else k
            if kr in m["dirs"]:
                ty = m.get("types", {}).get(kr) or {}
                items.append({"name": k, "dir": True, "size": m["dirs"][kr][0], "files": m["dirs"][kr][1],
                              "type": max(ty, key=ty.get) if ty else None})
        files = []
        try:
            with os.scandir(full) as it:
                for e in it:
                    if e.is_file(follow_symlinks=False) and not hidden_name(e.name, full == root):
                        files.append({"name": e.name, "dir": False, "size": e.stat(follow_symlinks=False).st_size})
        except OSError:
            pass
        files.sort(key=lambda x: -x["size"])
        items += files[:15]
        rest = files[15:]
        if rest:
            items.append({"name": f"{len(rest)} other files", "dir": False, "size": sum(f["size"] for f in rest), "other": True})
        items.sort(key=lambda x: -x["size"])
        self.send_json({"share": share, "path": rel, "size": m["dirs"][rel][0], "files": m["dirs"][rel][1],
                        "types": m.get("types", {}).get(rel, {}),
                        "trash": m["trash"] if rel == "" else None, "items": items, "scanned": m["t"]})

    def get_admin_settings(self):
        a = json.loads(json.dumps(SETTINGS["alerts"]))
        a["email"]["password"] = "********" if a["email"].get("password") else ""
        self.send_json({"alerts": a, "trash_days": SETTINGS["trash_days"], "security": SETTINGS["security"], "sent": ASTATE["sent"][:20],
                        "last_error": ASTATE.get("last_error"), "active": list(ASTATE["active"].values())})

    def post_admin_settings(self):
        d = self.read_json()
        if "security" in d:
            turning_off = [k for k in ("terminal_passkey", "pi_passkey", "admin_passkey") if k in d["security"] and not d["security"][k]]
            if not (self.passkey_fresh(turning_off[0], "turn off passkey protection") if turning_off else self.fresh_auth()):
                return
            with lock:
                for k in ("passkey_only_internet", "terminal_passkey", "pi_passkey", "admin_passkey"):
                    if k in d["security"]:
                        SETTINGS["security"][k] = bool(d["security"][k])
                save_settings()
            log(self.user, self.ip, "settings", "security " + ", ".join(f"{k}={'on' if v else 'off'}" for k, v in SETTINGS["security"].items()))
            return self.send_json({"ok": True, "security": SETTINGS["security"]})
        with lock:
            a = SETTINGS["alerts"]
            if "alerts" in d:
                n = d["alerts"]
                url = str(n.get("ntfy_url", a["ntfy_url"])).strip()
                if url and not url.startswith(("https://", "http://")):
                    return self.err(400, "the ntfy address should start with https://")
                a["ntfy_url"] = url
                a["disk_pct"] = max(50, min(99, int(n.get("disk_pct", a["disk_pct"]))))
                a["temp_c"] = max(50, min(95, int(n.get("temp_c", a["temp_c"]))))
                clamp_stream_temps(reset=None)   # a lower alert pulls the conversion limit down with it
                em = n.get("email") or {}
                for k in ("host", "security", "username", "from", "to"):
                    if k in em:
                        a["email"][k] = str(em[k]).strip()
                if "port" in em:
                    a["email"]["port"] = int(em["port"] or 587)
                if em.get("password") and em["password"] != "********":
                    a["email"]["password"] = str(em["password"])
                if em.get("clear_password"):
                    a["email"]["password"] = ""
            if "trash_days" in d:
                SETTINGS["trash_days"] = max(1, min(365, int(d["trash_days"])))
            save_settings()
        log(self.user, self.ip, "settings", "alerts")
        self.send_json({"ok": True})

    def post_admin_test_alert(self):
        a = SETTINGS["alerts"]
        if not a["ntfy_url"] and not (a["email"]["host"] and a["email"]["to"]):
            return self.err(400, "set up ntfy or e-mail first, then save")
        errors = send_alert("Test alert", f"Alerts from {os.uname().nodename} work. Sent by {self.user}.", "ok")
        if errors:
            return self.err(502, "; ".join(errors))
        self.send_json({"ok": True})

    def get_admin_security(self):
        self.send_json(security_status())

    def get_admin_activity(self):
        self.send_json(list(ACTIVITY))

    def get_admin_users(self):
        out = []
        for n, u in sorted(USERS.items()):
            f = user_folder(n) if u["role"] != "admin" else None
            if f:
                f["limit"] = SETTINGS["quotas"].get(f"{f['share']}:/{f['path']}")
                full = os.path.join(share_root(f["share"]), f["path"])
                f["missing"] = mounted(f["share"]) and not os.path.isdir(full)
            out.append({"name": n, "role": u["role"], "totp": bool(u.get("totp")), "passkeys": len(u.get("passkeys", [])),
                        "folder": f, "online": any(s["user"] == n and s["exp"] > time.time() for s in SESSIONS.values())})
        self.send_json({"users": out, "shares": [{"id": s, "name": v["name"]} for s, v in SHARES.items()]})

    def apply_user_folder(self, name, d):
        """Give regular user `name` the folder in d["folder"] = {share, path, mode, limit_gb}
        (made if it doesn't exist yet). Call with `lock` held; the caller saves USERS."""
        f = d.get("folder")
        if not isinstance(f, dict):
            raise BadPath("pick a folder for this user")
        share, mode = f.get("share"), f.get("mode", "rw")
        if share not in SHARES or mode not in ("rw", "ro"):
            raise BadPath("pick a drive and access")
        if not mounted(share):
            raise BadPath("that drive is not connected")
        parts = [p for p in str(f.get("path") or "").replace("\\", "/").split("/") if p]
        if not parts:
            raise BadPath("pick a folder inside the drive, not the whole drive")
        if not all(valid_name(p) for p in parts) or parts[0] == TRASH:
            raise BadPath("bad folder name")
        root, full = resolve(share, "/".join(parts))
        if full == root:
            raise BadPath("pick a folder inside the drive")
        if os.path.lexists(full) and not os.path.isdir(full):
            raise BadPath("that's a file, not a folder")
        made = not os.path.isdir(full)
        os.makedirs(full, exist_ok=True)
        rel = os.path.relpath(full, root)
        old = user_folder(name)
        USERS[name]["folder"] = {"share": share, "path": rel, "mode": mode}
        USERS[name].pop("shares", None)
        # the folder's size limit lives with the other folder limits (Storage → limits)
        if "limit_gb" in f:
            key = f"{share}:/{rel}"
            if old and f"{old['share']}:/{old['path']}" != key:
                SETTINGS["quotas"].pop(f"{old['share']}:/{old['path']}", None)
            gb = float(f.get("limit_gb") or 0)
            if gb > 0:
                SETTINGS["quotas"][key] = int(gb * 1024 ** 3)
            else:
                SETTINGS["quotas"].pop(key, None)
            save_settings()
        return f"{share}:/{rel} ({'can change' if mode == 'rw' else 'view only'})" + (", new folder" if made else "")

    def post_admin_users(self):
        d = self.read_json()
        op, name = d.get("op"), str(d.get("name", "")).strip()
        if not self.fresh_auth():
            return
        detail = ""
        with lock:
            if op == "add":
                if not name.replace("_", "").replace("-", "").replace(".", "").isalnum() or len(name) > 32:
                    return self.err(400, "username: letters, digits, - _ . only")
                if name in USERS:
                    return self.err(409, "user exists")
                if len(str(d.get("password", ""))) < 8:
                    return self.err(400, "password needs at least 8 characters")
                admin = d.get("role") == "admin"
                new_user = {"hash": hash_pw(d["password"]), "role": "admin" if admin else "user"}
                USERS[name] = new_user
                if not admin:
                    try:
                        detail = self.apply_user_folder(name, d)
                    except (BadPath, OSError):
                        USERS.pop(name, None)
                        raise
            elif op == "folder":
                if name not in USERS or USERS[name]["role"] == "admin":
                    return self.err(400, "admins can see every folder")
                detail = self.apply_user_folder(name, d)
            elif op == "rename":
                new = str(d.get("new_name", "")).strip()
                if name not in USERS:
                    return self.err(404, "no such user")
                if not new.replace("_", "").replace("-", "").replace(".", "").isalnum() or len(new) > 32:
                    return self.err(400, "username: letters, digits, - _ . only")
                if new in USERS:
                    return self.err(409, "that name is taken")
                USERS[new] = USERS.pop(name)
                for sess in SESSIONS.values():
                    if sess["user"] == name:
                        sess["user"] = new
                save_sessions()
                for l in LINKS.values():
                    if l["user"] == name:
                        l["user"] = new
                for g in GUESTS.values():
                    if g["user"] == name:
                        g["user"] = new
                save_guests()
                save_links()
            elif op == "reset2fa":
                if name not in USERS:
                    return self.err(404, "no such user")
                for k in ("totp", "totp_last", "totp_pending", "recovery", "trusted"):
                    USERS[name].pop(k, None)
            elif op == "clearpasskeys":
                if name not in USERS:
                    return self.err(404, "no such user")
                USERS[name].pop("passkeys", None)
            elif op == "delete":
                if name == self.user:
                    return self.err(400, "you cannot delete yourself")
                USERS.pop(name, None)
                for k in [k for k, s in SESSIONS.items() if s["user"] == name]:
                    SESSIONS.pop(k)
                save_sessions()
            elif op == "reset":
                if name not in USERS or len(str(d.get("password", ""))) < 8:
                    return self.err(400, "password needs at least 8 characters")
                USERS[name]["hash"] = hash_pw(d["password"])
                USERS[name].pop("trusted", None)
                for k in [k for k, s in SESSIONS.items() if s["user"] == name and k != self.sess_tok]:
                    SESSIONS.pop(k)
                save_sessions()
            elif op == "role":
                if name not in USERS or name == self.user:
                    return self.err(400, "cannot change that role")
                admin = d.get("role") == "admin"
                if not admin:   # becoming a regular user needs a folder to be limited to
                    detail = self.apply_user_folder(name, d)
                USERS[name]["role"] = "admin" if admin else "user"
            else:
                return self.err(400, "unknown op")
            save_users(USERS)
        log(self.user, self.ip, f"user-{op}", name + (f": {detail}" if detail else ""))
        self.send_json({"ok": True})


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    address_family = __import__("socket").AF_INET6

    def server_bind(self):
        import socket
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()

    def handle_error(self, request, client_address):
        # A browser closing the tab, a phone leaving Wi-Fi or the Funnel proxy dropping an idle
        # connection isn't a server error: don't fill the journal with tracebacks for those.
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return
        super().handle_error(request, client_address)


def stop(signum, frame):
    """systemctl stop/restart: end cleanly instead of being killed mid-save.

    The service uses KillMode=process, so systemd only signals this process. Helpers that
    belong to this run (backup rsync, LibreOffice, terminal sessions, ...) are ended here; a
    running video conversion is left alone, and the next start picks it up where it is."""
    print(f"[nas-web] stopping ({signal.Signals(signum).name})", flush=True)
    keep = STREAMS.proc.pid if STREAMS.proc and STREAMS.proc.poll() is None else None
    try:
        kids = psutil.Process().children(recursive=True)
    except psutil.Error:
        kids = []
    spare = set()
    if keep:
        try:
            spare = {keep} | {c.pid for c in psutil.Process(keep).children(recursive=True)}
        except psutil.Error:
            spare = {keep}
    for c in kids:
        if c.pid not in spare:
            try:
                c.terminate()
            except psutil.Error:
                pass
    psutil.wait_procs([c for c in kids if c.pid not in spare], timeout=3)
    # let a JSON save that's in progress finish, then keep anything else from starting one
    _WRITE_LOCK.acquire(timeout=5)
    try:
        save_sessions()
    except Exception:  # noqa
        pass
    os._exit(0)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    for fn in (backup_scheduler, offsite_scheduler, alert_loop, janitor, stream_governor, import_loop, cold_loop, summary_loop,
               scan_loop, health_loop, speed_loop, watch_loop, read_resume, dl_loop, apps_loop, keeper_loop, mc_events_loop):
        threading.Thread(target=fn, daemon=True, name=fn.__name__).start()
    # streaming copies for videos on the NAS share (the USB archive is left alone)
    threading.Thread(target=apply_pi_settings_at_boot, daemon=True, name="pi-settings").start()
    threading.Thread(target=LIB.run, daemon=True, name="library").start()
    threading.Thread(target=STREAMS.run, args=(lambda: [share_root("nas")],), daemon=True, name="streams").start()
    print(f"[nas-web] listening on port {PORT}", flush=True)
    Server(("::", PORT), Handler).serve_forever()
