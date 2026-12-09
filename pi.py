"""Pi controls (Dashboard -> System), privileged actions and the web terminal."""
from core import *  # noqa: F401,F403
from system import *  # noqa: F401,F403
from files import *  # noqa: F401,F403
from backup import *  # noqa: F401,F403

# key for the passkey-confirmed terminal: authorized_keys allows it from 127.0.0.1 only (restrict,pty)
TERMINAL_KEY = os.path.expanduser("~/.ssh/nas-web-terminal")


class PiHandler:
    """Mixed into server.Handler."""

    def get_admin_system(self):
        self.send_json({"services": services_status(), "updates": updates(),
                        "helper": helper_available(), "job": JOB, "actions": ACTIONS})

    def pi_lock(self):
        """What each Pi control will ask for."""
        on = SETTINGS["security"]["pi_passkey"]
        return {"every_time": on, "needs": "passkey" if on and self.passkey_strict("pi_passkey") else "password"}

    def get_admin_pi(self):
        self.send_json({**pi_state(), "lock": self.pi_lock()})

    def post_admin_pi(self):
        d = self.read_json()
        op = d.get("op")
        if not self.pi_fresh():
            return
        if not helper_current():
            return self.err(503, "the admin helper is out of date: run sudo bash ~/rc-workspace/nas-web/setup.sh once")
        if op == "service":
            name, verb = d.get("name"), d.get("verb")
            if name not in PI_SERVICES or verb not in ("start", "restart"):
                return self.err(400, "services can only be started or restarted")
            args, desc = ("service", verb, name), f"{verb} {name}"
        elif op == "hostname":
            name = str(d.get("value", "")).strip().lower()
            if not re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?", name):
                return self.err(400, "use letters, digits and dashes (not at the start or end), up to 63 characters")
            args, desc = ("set-hostname", name), f"hostname -> {name}"
        elif op == "timezone":
            tz = str(d.get("value", ""))
            if TZ_CACHE["list"] and tz not in TZ_CACHE["list"]:
                return self.err(400, "unknown time zone")
            args, desc = ("set-timezone", tz), f"timezone -> {tz}"
        elif op == "auto_updates":
            args, desc = ("auto-updates", "on" if d.get("value") else "off"), "automatic security updates " + ("on" if d.get("value") else "off")
        elif op == "led":
            on = bool(d.get("value"))
            args, desc = ("led", "ACT", "on" if on else "off"), "status LED " + ("on" if on else "off")
            with lock:
                SETTINGS["pi"]["act_led"] = on
                save_settings()
        elif op == "kill":
            pid, sig = d.get("pid"), "KILL" if d.get("force") else "TERM"
            if not isinstance(pid, int) or pid <= 1 or pid == os.getpid():
                return self.err(400, "can't end that process")
            name = next((p["name"] for p in top_processes(400) if p["pid"] == pid), str(pid))
            args, desc = ("kill", sig, str(pid)), f"kill -{sig} {pid} ({name})"
        else:
            return self.err(400, "unknown request")
        ok, out = helper_cmd(*args)
        log(self.user, self.ip, "pi-control", desc + ("" if ok else f" FAILED: {out[:200]}"))
        if not ok:
            return self.err(500, out.splitlines()[-1] if out else "failed")
        if op == "service" and name == "nas-web":
            return self.send_json({"ok": True, "restarting": True})
        self.send_json({**pi_state(), "lock": self.pi_lock()})

    def get_admin_job(self):
        self.send_json(JOB)

    def post_admin_action(self):
        a = self.read_json().get("action")
        if a not in ACTIONS:
            return self.err(400, "unknown action")
        if a not in NO_PASSKEY_ACTIONS and not self.admin_change_ok():
            return
        if not helper_available():
            return self.err(503, "admin helper is not installed (run setup.sh with sudo)")
        if a in HELPER_ACTIONS_V4 and helper_version() < 4:
            return self.err(503, "the admin helper is out of date: run sudo bash ~/rc-workspace/nas-web/setup.sh --no-update once")
        if a in HELPER_ACTIONS_V3 and not helper_current():
            return self.err(503, "the admin helper is out of date: run sudo bash ~/rc-workspace/nas-web/setup.sh once")
        if a in ("eject-usb", "eject-sd"):
            sid = a.split("-")[1]
            if any(j["status"] in ("queued", "running") and sid in (j["src_share"], j["dst_share"]) for j in TRANSFERS.values()):
                return self.err(409, "a move to or from this drive is still running; wait for it or cancel it first")
            if sid == "usb" and BACKUP["running"]:
                return self.err(409, "the backup is writing to this drive right now; wait for it to finish")
        if a not in NO_PASSKEY_ACTIONS and not self.pi_fresh():
            return
        if not run_job(a, self.user, self.ip):
            return self.err(409, "another task is running")
        self.send_json({"ok": True})

    def get_admin_terminal_check(self):
        """The page calls this before opening the terminal, so it can ask for a passkey first.
        It doesn't spend the confirmation: the WebSocket that follows does."""
        if self.passkey_fresh(consume=False):
            self.send_json({"ok": True})

    def get_admin_terminal(self):
        """WebSocket: a real `ssh` session to this Pi in a pseudo-terminal.

        After a passkey confirmation it signs in with TERMINAL_KEY (authorized for
        127.0.0.1 only, no forwarding), so there is no second password prompt. After a
        password confirmation the user still types their Linux password, so a web
        password alone never grants a shell."""
        if self.headers.get("Upgrade", "").lower() != "websocket":
            return self.err(400, "websocket required")
        if not self.passkey_fresh():
            return
        origin = urllib.parse.urlparse(self.headers.get("Origin", "")).netloc
        if origin != self.headers.get("Host"):
            return self.err(403, "bad origin")
        key = self.headers.get("Sec-WebSocket-Key", "")
        accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        self.end_headers()
        self.wfile.flush()
        self.close_connection = True

        q = self.query()
        user = q.get("user") or SSH_USER
        if not user.replace("-", "").replace("_", "").replace(".", "").isalnum():
            user = SSH_USER
        auto = self.confirmed_pk and user == SSH_USER and os.path.isfile(TERMINAL_KEY)
        log(self.user, self.ip, "terminal", f"ssh {user}@localhost" + (" (passkey, key login)" if auto else ""))
        # never offer ~/.ssh's own keys: only the passkey path may skip the password
        keyopts = ["-o", "IdentitiesOnly=yes", "-i", TERMINAL_KEY] if auto else ["-o", "PubkeyAuthentication=no"]

        pid, fd = pty.fork()
        if pid == 0:
            os.environ["TERM"] = "xterm-256color"
            try:
                os.execvp("ssh", ["ssh", "-q", "-o", "StrictHostKeyChecking=accept-new", *keyopts,
                                  "-o", "PreferredAuthentications=publickey,password,keyboard-interactive",
                                  "-o", "ServerAliveInterval=30", f"{user}@127.0.0.1"])
            finally:
                os._exit(127)

        sock = self.connection
        wlock = threading.Lock()

        def ws_send(data, opcode=2):
            n = len(data)
            hdr = bytes([0x80 | opcode]) + (bytes([n]) if n < 126 else
                  bytes([126]) + struct.pack(">H", n) if n < 65536 else bytes([127]) + struct.pack(">Q", n))
            with wlock:
                sock.sendall(hdr + data)

        def recv_exact(n):
            buf = b""
            while len(buf) < n:
                chunk = self.rfile.read(n - len(buf))
                if not chunk:
                    raise ConnectionResetError
                buf += chunk
            return buf

        def pump_out():
            try:
                while True:
                    r, _, _ = select.select([fd], [], [], 1)
                    if r:
                        data = os.read(fd, 65536)
                        if not data:
                            break
                        ws_send(data)
            except OSError:
                pass
            try:
                ws_send(struct.pack(">H", 1000), opcode=8)
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        threading.Thread(target=pump_out, daemon=True).start()
        try:
            while True:
                b1, b2 = recv_exact(2)
                op, masked, n = b1 & 0x0F, b2 & 0x80, b2 & 0x7F
                if n == 126:
                    n = struct.unpack(">H", recv_exact(2))[0]
                elif n == 127:
                    n = struct.unpack(">Q", recv_exact(8))[0]
                if n > 1 << 20:
                    break
                mask = recv_exact(4) if masked else b"\0\0\0\0"
                payload = bytes(c ^ mask[i % 4] for i, c in enumerate(recv_exact(n)))
                if op == 8:
                    break
                if op == 9:
                    ws_send(payload, opcode=10)
                    continue
                if op not in (1, 2):
                    continue
                msg = json.loads(payload)
                if msg.get("t") == "i":
                    os.write(fd, msg["d"].encode())
                elif msg.get("t") == "r":
                    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", int(msg["r"]), int(msg["c"]), 0, 0))
        except (OSError, ValueError, ConnectionResetError):
            pass
        finally:
            try:
                os.kill(pid, signal.SIGHUP)
            except OSError:
                pass
            try:
                os.waitpid(pid, 0)
                os.close(fd)
            except OSError:
                pass



__all__ = [n for n in dir() if not n.startswith("__")]   # everything, so `from x import *` shares it all
