"""Backups: the nightly NAS -> USB mirror, the offsite copy over SSH, and their dashboard endpoints."""
from core import *  # noqa: F401,F403
from system import *  # noqa: F401,F403
from files import *  # noqa: F401,F403


# ---------------------------------------------------------------- backups (NAS -> USB, as this user)

BACKUP_FILE = os.path.join(DATA, "backup.json")
BSTATE = read_json_file(BACKUP_FILE, {})
BSTATE.setdefault("runs", [])
if "created" not in BSTATE:  # saved, so "no backup has run yet" can count days across restarts
    try:  # count from when the NAS was set up (first activity), not from now
        with open(LOG_FILE + ".1" if os.path.exists(LOG_FILE + ".1") else LOG_FILE) as _f:
            BSTATE["created"] = min(time.time(), float(json.loads(_f.readline())["t"]))
    except (OSError, ValueError, KeyError, TypeError):
        BSTATE["created"] = time.time()
    write_json_file(BACKUP_FILE, BSTATE, backup=True)
BACKUP = {"running": False, "output": "", "started": None, "waiting": False}


class BackupError(Exception):
    pass


def child_lock(name):
    """An flock that the rsync child inherits, so it's held for as long as rsync runs - even if this
    server process dies first (the service uses KillMode=process, which leaves rsync running).
    Returns the open lock file, or None while a copy started before a restart is still going."""
    f = open(os.path.join(DATA, name), "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        f.close()
        return None
    return f


def rsync_bytes(v):
    """rsync --human-readable sizes ('91.23G', '1.05K', '512') -> bytes (it uses powers of 1000)."""
    m = re.match(r"\s*([\d.,]+)\s*([KMGTP]?)", str(v or ""))
    if not m:
        return None
    try:
        return int(float(m.group(1).replace(",", "")) * 1000 ** " KMGTP".index(m.group(2) or " "))
    except ValueError:
        return None


def usb_present():
    """Is the USB drive plugged in (even if not mounted)? Reads the UUID from fstab."""
    return drive_present("usb")


def drive_present(sid):
    """Is this share's drive/card plugged in (even if not mounted)? Reads the UUID from fstab."""
    try:
        for line in open("/etc/fstab"):
            parts = line.split()
            if len(parts) >= 2 and not line.lstrip().startswith("#") and parts[1] == SHARES[sid]["path"]:
                src = parts[0]
                if src.startswith("UUID="):
                    return os.path.exists("/dev/disk/by-uuid/" + src[5:])
                if src.startswith("LABEL="):
                    return os.path.exists("/dev/disk/by-label/" + src[6:])
                return os.path.exists(src)
    except OSError:
        pass
    return mounted(sid)


def ensure_usb():
    if mounted("usb"):
        return True
    if usb_present() and helper_version() >= 1:
        helper_run("mount-usb", 60)
        USAGE_CACHE.pop("usb", None)
    return mounted("usb")


def backup_paths():
    base = os.path.join(SHARES["usb"]["path"], BACKUP_ROOT)
    return base, os.path.join(base, "current"), os.path.join(base, "versions")


def run_backup(trigger, user=None):
    with lock:
        if BACKUP["running"]:
            return False
        BACKUP.update(running=True, output="", started=time.time(), waiting=False)

    def work():
        start, rc, msg, stats = time.time(), None, "", {}
        try:
            if not ensure_usb():
                raise BackupError("The USB drive isn't connected. Plug it in and run the backup again.")
            base, cur, versions = backup_paths()
            os.makedirs(cur, exist_ok=True)
            os.makedirs(versions, exist_ok=True)
            stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
            src = share_root("nas") + "/"
            cmd = ["rsync", "-rt", "--modify-window=2", "--delete", "--backup", f"--backup-dir={versions}/{stamp}",
                   f"--exclude=/{TRASH}/", "--exclude=.upload-*.part", "--stats", "--human-readable", src, cur + "/"]
            BACKUP["output"] = "$ " + " ".join(cmd) + "\n\n"
            if not mounted("usb"):  # re-check right before writing: never fill the empty mount point
                raise BackupError("The USB drive was disconnected.")
            lf = child_lock("backup.lock")
            if not lf:
                raise BackupError("A backup started before the dashboard restarted is still running. Try again when it's done.")
            try:
                p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
                                     pass_fds=(lf.fileno(),))
                for line in p.stdout:
                    BACKUP["output"] = (BACKUP["output"] + line)[-60000:]
                    k, _, v = line.partition(":")
                    if k.strip() in ("Number of regular files transferred", "Total transferred file size",
                                     "Number of deleted files", "Total file size", "Number of files"):
                        stats[k.strip()] = v.strip().split(" (")[0]
                rc = p.wait()
            finally:
                lf.close()
            if rc not in (0, 24):  # 24 = some files vanished while copying; that's fine
                tail = [l for l in BACKUP["output"].splitlines() if l.startswith("rsync")]
                raise BackupError(f"rsync failed (exit {rc})" + (f": {tail[-1]}" if tail else ""))
            # keep replaced/deleted files for keep_days
            cutoff = time.time() - SETTINGS["backup"]["keep_days"] * 86400
            for d in os.listdir(versions):
                try:
                    if datetime.strptime(d, "%Y-%m-%d_%H%M%S").timestamp() < cutoff:
                        shutil.rmtree(os.path.join(versions, d), ignore_errors=True)
                        BACKUP["output"] += f"Removed old versions: {d}\n"
                except ValueError:
                    pass
            # for the health card: how big the backup is, how much changed, room left
            sizes = {"size": tree_size(cur)[0], "versions": tree_size(versions)[0],
                     "free": shutil.disk_usage(cur).free, "changed": rsync_bytes(stats.get("Total transferred file size"))}
            ok = True
        except BackupError as e:
            ok, msg, sizes = False, str(e), {}
            BACKUP["output"] += "\n" + msg + "\n"
        except Exception as e:  # noqa
            ok, msg, sizes = False, f"{type(e).__name__}: {e}", {}
            BACKUP["output"] += "\n" + msg + "\n"
        run = {"start": start, "end": time.time(), "ok": ok, "rc": rc, "msg": msg, "trigger": trigger,
               "user": user, "stats": stats, **sizes}
        with lock:
            BSTATE["runs"] = [run] + BSTATE["runs"][:29]
            BSTATE["last_attempt"] = start
            if ok:
                BSTATE["last_ok"] = run["end"]
            write_json_file(BACKUP_FILE, BSTATE, backup=True)
            BACKUP["running"] = False
        USAGE_CACHE.pop("usb", None)
        log(user or "system", "-", "backup", ("ok" if ok else "FAILED: " + msg))

    threading.Thread(target=work, daemon=True).start()
    return True


def backup_health():
    """For the Backups page: size, what changed, room left and when the drive fills up at this rate."""
    runs = [r for r in BSTATE["runs"] if r.get("ok") and r.get("size") is not None]
    out = {"last_ok": BSTATE.get("last_ok"), "verify": BSTATE.get("verify"), "verifying": VERIFY["running"]}
    if not runs:
        return out
    last = runs[0]
    free = shutil.disk_usage(backup_paths()[0]).free if mounted("usb") and os.path.isdir(backup_paths()[0]) else last.get("free")
    out.update(size=last["size"], versions=last.get("versions"), changed=last.get("changed"), free=free,
               files=rsync_bytes(last["stats"].get("Number of files")), measured=last["end"])
    # growth per day over the runs we have (up to a month): current mirror + kept versions
    old = runs[-1]
    days = (last["end"] - old["end"]) / 86400
    if days >= 2:
        grow = ((last["size"] + (last.get("versions") or 0)) - (old["size"] + (old.get("versions") or 0))) / days
        out["per_day"] = grow
        if grow > 0 and free is not None:
            out["days_left"] = free / grow
    return out


# ---------------------------------------------------------------- restore test
# Once a week, read a sample of files back from the backup and compare them, byte for byte (SHA-256),
# with the NAS originals that haven't changed since. Catches a backup that silently stopped being good.

VERIFY = {"running": False}


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(CHUNK), b""):
            h.update(b)
    return h.hexdigest()


def run_verify(trigger, user=None, want=24, budget=3 * 1024 ** 3):
    with lock:
        if VERIFY["running"] or BACKUP["running"]:
            return False
        VERIFY["running"] = True

    def work():
        import random
        res = {"t": time.time(), "trigger": trigger, "user": user, "checked": 0, "ok": 0, "bad": [], "skipped": 0, "bytes": 0,
               "error": None}
        try:
            if not mounted("usb"):
                raise BackupError("The USB drive isn't connected.")
            _, cur, _ = backup_paths()
            if not os.path.isdir(cur) or not BSTATE.get("last_ok"):
                raise BackupError("There's no backup to test yet.")
            files = []
            for dp, _, fs in os.walk(cur):
                files += [os.path.join(dp, f) for f in fs]
            random.shuffle(files)
            nas, left = share_root("nas"), budget
            for b in files[:4000]:
                if res["checked"] >= want or left <= 0:
                    break
                rel = os.path.relpath(b, cur)
                try:
                    sb, so = os.lstat(b), os.lstat(os.path.join(nas, rel))
                except FileNotFoundError:
                    res["skipped"] += 1          # deleted from the NAS since the backup
                    continue
                if not stat.S_ISREG(sb.st_mode) or sb.st_size != so.st_size or abs(sb.st_mtime - so.st_mtime) > 2:
                    res["skipped"] += 1          # changed since the backup: the next one copies it
                    continue
                if sb.st_size > left:
                    continue
                same = _sha256(b) == _sha256(os.path.join(nas, rel))
                res["checked"] += 1
                res["bytes"] += sb.st_size
                left -= sb.st_size
                if same:
                    res["ok"] += 1
                else:
                    res["bad"].append(rel)
            if not files:
                raise BackupError("The backup is empty.")
        except BackupError as e:
            res["error"] = str(e)
        except Exception as e:  # noqa
            res["error"] = f"{type(e).__name__}: {e}"
        res["end"] = time.time()
        with lock:
            BSTATE["verify"] = res
            write_json_file(BACKUP_FILE, BSTATE, backup=True)
            VERIFY["running"] = False
        log(user or "system", "-", "backup-check", res["error"] or
            f"{res['ok']} of {res['checked']} files match" + (f"; {len(res['bad'])} DIFFERENT" if res["bad"] else ""))

    threading.Thread(target=work, daemon=True, name="backup-check").start()
    return True


def verify_due():
    v = BSTATE.get("verify") or {}
    return (BSTATE.get("last_ok") and mounted("usb") and not BACKUP["running"] and not VERIFY["running"]
            and time.time() - BSTATE["last_ok"] > 600 and time.time() - (v.get("t") or 0) > 7 * 86400)


def backup_due():
    cfg = SETTINGS["backup"]
    now = datetime.now()
    due = now.replace(hour=int(cfg["hour"]) % 24, minute=0, second=0, microsecond=0)
    if now < due:
        due -= timedelta(days=1)
    return (BSTATE.get("last_ok") or 0) < due.timestamp()


def backup_scheduler():
    while True:
        time.sleep(60)
        try:
            if verify_due():   # the weekly restore test, a while after a good backup
                run_verify("schedule")
        except Exception as e:  # noqa
            print(f"[nas-web] backup check: {e}", flush=True)
        try:
            if not SETTINGS["backup"]["enabled"] or BACKUP["running"] or not backup_due():
                BACKUP["waiting"] = False
                continue
            if not (mounted("usb") or usb_present()):
                BACKUP["waiting"] = True  # run as soon as the drive shows up
                continue
            if time.time() - (BSTATE.get("last_attempt") or 0) > 3600:
                run_backup("schedule")
        except Exception as e:  # noqa
            print(f"[nas-web] backup scheduler: {e}", flush=True)


def backup_origin(usb_full):
    """For a path inside the USB backup: (NAS rel path, version stamp or None), else None."""
    base = os.path.realpath(backup_paths()[0])
    if not usb_full.startswith(base + os.sep):
        return None
    parts = os.path.relpath(usb_full, base).split(os.sep)
    if parts[0] == "current" and len(parts) > 1:
        return "/".join(parts[1:]), None
    if parts[0] == "versions" and len(parts) > 2:
        return "/".join(parts[2:]), parts[1]
    return None


# ---------------------------------------------------------------- offsite backup (NAS -> another computer over SSH)
# rsync over SSH with a key made just for this. The other computer only needs SSH + rsync
# (a Linux box, a Mac with Remote Login, another Pi...). Reachable over Tailscale from anywhere.

OFFSITE_KEY = os.path.join(DATA, "offsite_ed25519")
OFFSITE_KNOWN = os.path.join(DATA, "offsite_known_hosts")
OSTATE = BSTATE.setdefault("offsite", {"runs": []})
OFFSITE = {"running": False, "output": "", "started": None}


def offsite_pubkey():
    if not os.path.exists(OFFSITE_KEY):
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", f"nas-web@{os.uname().nodename}",
                        "-f", OFFSITE_KEY], check=True, capture_output=True, timeout=30)
    with open(OFFSITE_KEY + ".pub") as f:
        return f.read().strip()


def offsite_ssh():
    c = SETTINGS["offsite"]
    return ["ssh", "-i", OFFSITE_KEY, "-p", str(int(c["port"])), "-o", "BatchMode=yes", "-o", "ConnectTimeout=15",
            "-o", "StrictHostKeyChecking=accept-new", "-o", f"UserKnownHostsFile={OFFSITE_KNOWN}",
            "-o", "ServerAliveInterval=30", "-o", "IdentitiesOnly=yes"]


def offsite_ready():
    c = SETTINGS["offsite"]
    return bool(c["host"] and c["user"] and c["path"])


def offsite_dest():
    c = SETTINGS["offsite"]
    host = f"[{c['host']}]" if ":" in c["host"] else c["host"]
    return f"{c['user']}@{host}:{c['path'].rstrip('/')}/current/"


def offsite_test():
    """(ok, message): can we log in, and is rsync there?"""
    offsite_pubkey()
    c = SETTINGS["offsite"]
    try:
        p = subprocess.run(offsite_ssh() + ["--", f"{c['user']}@{c['host']}", "rsync --version"],
                           capture_output=True, text=True, timeout=40)
    except subprocess.TimeoutExpired:
        return False, "No answer from the other computer (is it on, and reachable?)"
    if p.returncode == 0 and "rsync" in p.stdout:
        return True, "Connected. " + p.stdout.splitlines()[0]
    err = (p.stderr or p.stdout).strip().splitlines()
    msg = err[-1] if err else f"ssh exited with {p.returncode}"
    if "Permission denied" in msg:
        msg += " — add this NAS's key to ~/.ssh/authorized_keys on the other computer."
    elif p.returncode == 127 or "not found" in msg:
        msg = "Logged in, but rsync isn't installed on the other computer."
    return False, msg


def run_offsite(trigger, user=None):
    with lock:
        if OFFSITE["running"]:
            return False
        OFFSITE.update(running=True, output="", started=time.time())

    def work():
        start, rc, msg, stats = time.time(), None, "", {}
        c = SETTINGS["offsite"]
        try:
            if not offsite_ready():
                raise BackupError("Set the other computer's address, user and folder first.")
            offsite_pubkey()
            stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
            ssh = " ".join(offsite_ssh())
            cmd = ["rsync", "-rtz", "--partial", "--mkpath", "--modify-window=2", "--delete", "--backup",
                   f"--backup-dir=../versions/{stamp}", f"--exclude=/{TRASH}/", "--exclude=.upload-*.part",
                   "--stats", "--human-readable", "-e", ssh]
            if c["bwlimit_mb"]:
                cmd.append(f"--bwlimit={int(c['bwlimit_mb'] * 1024)}")
            cmd += [share_root("nas") + "/", offsite_dest()]
            OFFSITE["output"] = "$ rsync … " + offsite_dest() + "\n\n"
            lf = child_lock("offsite.lock")
            if not lf:
                raise BackupError("An offsite copy started before the dashboard restarted is still running.")
            try:
                p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
                                     pass_fds=(lf.fileno(),))
                for line in p.stdout:
                    OFFSITE["output"] = (OFFSITE["output"] + line)[-60000:]
                    k, _, v = line.partition(":")
                    if k.strip() in ("Number of regular files transferred", "Total transferred file size",
                                     "Number of deleted files", "Total file size", "Number of files"):
                        stats[k.strip()] = v.strip().split(" (")[0]
                rc = p.wait()
            finally:
                lf.close()
            if rc not in (0, 24):
                tail = [l for l in OFFSITE["output"].splitlines() if l.strip()]
                raise BackupError(f"rsync failed (exit {rc})" + (f": {tail[-1]}" if tail else ""))
            # prune old versions on the other side (POSIX find; harmless if it isn't there)
            vdir = c["path"].rstrip("/") + "/versions"
            prune = (f"cd {shlex_quote(vdir)} 2>/dev/null && find . -mindepth 1 -maxdepth 1 -type d "
                     f"-mtime +{int(SETTINGS['backup']['keep_days'])} -exec rm -rf {{}} +")
            subprocess.run(offsite_ssh() + ["--", f"{c['user']}@{c['host']}", prune], capture_output=True, timeout=600)
            ok = True
        except BackupError as e:
            ok, msg = False, str(e)
            OFFSITE["output"] += "\n" + msg + "\n"
        except Exception as e:  # noqa
            ok, msg = False, f"{type(e).__name__}: {e}"
            OFFSITE["output"] += "\n" + msg + "\n"
        run = {"start": start, "end": time.time(), "ok": ok, "rc": rc, "msg": msg, "trigger": trigger,
               "user": user, "stats": stats}
        with lock:
            OSTATE["runs"] = [run] + OSTATE.get("runs", [])[:29]
            OSTATE["last_attempt"] = start
            if ok:
                OSTATE["last_ok"] = run["end"]
            write_json_file(BACKUP_FILE, BSTATE)
            OFFSITE["running"] = False
        log(user or "system", "-", "offsite-backup", ("ok" if ok else "FAILED: " + msg))

    threading.Thread(target=work, daemon=True).start()
    return True


def shlex_quote(s):
    import shlex
    return shlex.quote(s)


def offsite_scheduler():
    while True:
        time.sleep(90)
        try:
            c = SETTINGS["offsite"]
            if not (c["enabled"] and offsite_ready()) or OFFSITE["running"] or BACKUP["running"]:
                continue
            now = datetime.now()
            due = now.replace(hour=int(c["hour"]) % 24, minute=0, second=0, microsecond=0)
            if now < due:
                due -= timedelta(days=1)
            # retry a failed run every 2 hours (the other computer may have been asleep)
            if (OSTATE.get("last_ok") or 0) < due.timestamp() and time.time() - (OSTATE.get("last_attempt") or 0) > 7200:
                run_offsite("schedule")
        except Exception as e:  # noqa
            print(f"[nas-web] offsite scheduler: {e}", flush=True)



class BackupHandler:
    """Mixed into server.Handler."""

    # --- restore from the USB backup
    def get_versions(self):
        """Every copy of a NAS file/folder in the USB backup: the latest backup and older versions."""
        q = self.query()
        root, full = self.res("nas", q.get("path"))
        if full == root:
            raise BadPath("pick a file or folder")
        if access(self.user, "usb") == "none":
            raise PermissionError
        if not mounted("usb"):
            return self.err(503, "the USB backup drive is not connected")
        rel = os.path.relpath(full, root)
        base, cur, versions = backup_paths()
        out = []

        def add(where, stamp):
            p = os.path.join(where, rel)
            if os.path.lexists(p):
                st = os.lstat(p)
                isdir = os.path.isdir(p)
                out.append({"stamp": stamp, "usb_path": os.path.relpath(p, share_root("usb")), "dir": isdir,
                            "size": None if isdir else st.st_size, "mtime": st.st_mtime})

        add(cur, None)
        if os.path.isdir(versions):
            for v in sorted(os.listdir(versions), reverse=True)[:400]:
                add(os.path.join(versions, v), v)
        live = None
        if os.path.lexists(full):
            st = os.stat(full)
            live = {"size": None if os.path.isdir(full) else st.st_size, "mtime": st.st_mtime, "dir": os.path.isdir(full)}
        self.send_json({"path": rel, "live": live, "copies": out, "last_backup": BSTATE.get("last_ok")})

    def post_restore(self):
        """Copy something from the USB backup back to where it was on the NAS.
        mode 'replace' moves the NAS's current copy to the Trash first; otherwise a '(restored)' name is used."""
        d = self.read_json()
        _, src = self.res("usb", d.get("path"))
        org = backup_origin(src)
        if not org or not os.path.lexists(src):
            raise BadPath("that isn't inside the backup")
        rel, stamp = org
        root, target = self.res("nas", rel, write=True)
        if target == root:
            raise BadPath("bad path")
        size = tree_size(src)[0]
        quota_check("nas", target, size)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if shutil.disk_usage(os.path.dirname(target)).free < size + 64 * 1024 * 1024:
            return self.err(507, "not enough free space on the NAS")
        # copy under a hidden name first; only a complete copy replaces anything (before, the
        # current version went to the Trash first and a failed copy left half of it behind)
        tmp = os.path.join(os.path.dirname(target), f".upload-restore-{secrets.token_hex(6)}.part")
        _track_tmp(tmp, True)
        try:
            copy_any(src, tmp)
            if d.get("mode") == "replace" and os.path.lexists(target):
                trash_put("nas", root, target, self.user)
            else:
                target = free_name(target)
            os.rename(tmp, target)
        finally:
            if os.path.lexists(tmp):
                rm_any(tmp)
            _track_tmp(tmp, False)
        USAGE_CACHE.pop("nas", None)
        LIB.wake.set()
        log(self.user, self.ip, "restore", f"/{rel} from {'backup of ' + stamp if stamp else 'latest backup'}")
        self.send_json({"ok": True, "path": os.path.relpath(target, root)})

    def get_admin_backup(self):
        base, cur, versions = backup_paths()
        vers = []
        if mounted("usb") and os.path.isdir(versions):
            vers = sorted(os.listdir(versions), reverse=True)
        self.send_json({"settings": SETTINGS["backup"], "state": BSTATE, "running": BACKUP["running"],
                        "output": BACKUP["output"], "started": BACKUP["started"], "waiting": BACKUP["waiting"],
                        "usb": {"mounted": mounted("usb"), "present": usb_present()},
                        "dest": f"{SHARES['usb']['name']} › {BACKUP_ROOT}/current", "versions": vers[:60],
                        "due": backup_due(), "health": backup_health(),
                        "offsite": {"settings": SETTINGS["offsite"], "state": OSTATE, "running": OFFSITE["running"],
                                    "output": OFFSITE["output"], "pubkey": offsite_pubkey(),
                                    "dest": offsite_dest() if offsite_ready() else None}})

    def post_admin_backup(self):
        d = self.read_json()
        if d.get("op") == "offsite-run":
            if not offsite_ready():
                return self.err(400, "set the other computer first")
            if not run_offsite("manual", self.user):
                return self.err(409, "an offsite backup is already running")
            return self.send_json({"ok": True})
        if d.get("op") == "offsite-test":
            ok, msg = offsite_test()
            return self.send_json({"ok": ok, "msg": msg})
        if d.get("op") == "offsite-settings":
            if not self.fresh_auth():
                return
            c = SETTINGS["offsite"]
            host = str(d.get("host", c["host"])).strip()
            usr = str(d.get("user", c["user"])).strip()
            path = str(d.get("path", c["path"])).strip()
            if path.startswith("~/"):  # relative paths already start in the home folder (and ~ isn't expanded everywhere)
                path = path[2:]
            for v in (host, usr):
                if v and not all(ch.isalnum() or ch in "._-:" for ch in v):
                    return self.err(400, "the address and user can only have letters, digits and . _ - :")
            if host.startswith("-") or usr.startswith("-"):
                return self.err(400, "bad address")
            if path and (path.startswith("-") or any(ch in path for ch in "\n\r\0'\"`$\\;|&<>*?")):
                return self.err(400, "bad folder")
            with lock:
                c.update(host=host, user=usr, path=path, enabled=bool(d.get("enabled", c["enabled"])),
                         port=max(1, min(65535, int(d.get("port", c["port"])))),
                         hour=int(d.get("hour", c["hour"])) % 24,
                         bwlimit_mb=max(0, min(1000, float(d.get("bwlimit_mb", c["bwlimit_mb"])))))
                save_settings()
            log(self.user, self.ip, "settings", "offsite backup")
            return self.send_json({"ok": True})
        if d.get("op") == "verify":
            if not run_verify("manual", self.user):
                return self.err(409, "a backup or a check is already running")
            return self.send_json({"ok": True})
        if d.get("op") == "run":
            if not run_backup("manual", self.user):
                return self.err(409, "a backup is already running")
            return self.send_json({"ok": True})
        if d.get("op") == "settings":
            b = SETTINGS["backup"]
            with lock:
                b["enabled"] = bool(d.get("enabled", b["enabled"]))
                b["hour"] = max(0, min(23, int(d.get("hour", b["hour"]))))
                b["keep_days"] = max(1, min(3650, int(d.get("keep_days", b["keep_days"]))))
                b["overdue_days"] = max(1, min(365, int(d.get("overdue_days", b["overdue_days"]))))
                save_settings()
            log(self.user, self.ip, "settings", "backup")
            return self.send_json({"ok": True})
        self.err(400, "unknown op")


__all__ = [n for n in dir() if not n.startswith("__")]   # everything, so `from x import *` shares it all
