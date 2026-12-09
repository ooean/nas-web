"""Background loops: alerts (ntfy / e-mail), the video conversion governor and the janitor."""
from core import *  # noqa: F401,F403
from system import *  # noqa: F401,F403
from files import *  # noqa: F401,F403
from backup import *  # noqa: F401,F403


# ---------------------------------------------------------------- alerts

ALERTS_FILE = os.path.join(DATA, "alerts.json")
ASTATE = read_json_file(ALERTS_FILE, {})
ASTATE.setdefault("active", {})
ASTATE.setdefault("sent", [])
SVC_BAD = collections.Counter()


def alert_conditions():
    cfg, c = SETTINGS["alerts"], {}
    for sid in SHARES:
        if mounted(sid):
            u = shutil.disk_usage(share_root(sid))
            pct = u.used / u.total * 100 if u.total else 0
            if pct >= cfg["disk_pct"]:
                c["disk_" + sid] = ("crit" if pct >= 97 else "warn", f"{SHARES[sid]['name']} is {pct:.0f}% full",
                                    f"Only {u.free / 2**30:.1f} GB free on {SHARES[sid]['path']}.")
    recent = list(HISTORY)[-60:]  # the last minute
    temps = [h["temp"] for h in recent if h.get("temp") is not None]
    if temps and sum(temps) / len(temps) >= cfg["temp_c"]:
        c["temp"] = ("crit", f"The Pi is running hot ({sum(temps) / len(temps):.0f} °C)",
                     "Check that the fan works and the case has airflow.")
    nts = [h["ntemp"] for h in recent if h.get("ntemp") is not None]
    if nts and sum(nts) / len(nts) >= 75:
        c["nvme_temp"] = ("warn", f"The NVMe drive is hot ({sum(nts) / len(nts):.0f} °C)",
                          "A heatsink on the drive helps; it slows down above ~80 °C.")
    th = throttled()
    if th:
        if "Under-voltage now" in th["flags"]:
            c["power_now"] = ("crit", "The Pi's power supply is too weak right now",
                              "Under-voltage can corrupt files. Use the official 27 W USB-C supply.")
        elif "Under-voltage occurred" in th["flags"]:
            c[f"power_{int(psutil.boot_time())}"] = ("warn", "The Pi had a power dip since it booted",
                                                     "Under-voltage was detected at some point. Check the power supply.")
    for svc in WATCH_SERVICES:
        st = services_state(svc)
        SVC_BAD[svc] = SVC_BAD[svc] + 1 if st not in ("active", "activating", "reloading") else 0
        if SVC_BAD[svc] >= 2:
            c["svc_" + svc] = ("crit", f"{svc} has stopped", f"The {svc} service is {st}.")
    bcfg = SETTINGS["backup"]
    runs = BSTATE.get("runs") or []
    if runs and not runs[0]["ok"]:
        c["backup_failed"] = ("warn", "The backup failed", runs[0]["msg"] or "See Dashboard → Backups.")
    if bcfg["enabled"]:
        since = BSTATE.get("last_ok") or BSTATE.get("created") or time.time()
        days = (time.time() - since) / 86400
        if days >= bcfg["overdue_days"]:
            c["backup_overdue"] = ("warn", f"No backup for {days:.0f} days" if BSTATE.get("last_ok") else "No backup has run yet",
                                   "Plug the USB drive into the Pi; the backup starts by itself." if not mounted("usb")
                                   else "Check Dashboard → Backups.")
    oc = SETTINGS["offsite"]
    oruns = OSTATE.get("runs") or []
    if oc["enabled"] and oruns and not oruns[0]["ok"] and len(oruns) >= 2 and not oruns[1]["ok"]:
        c["offsite_failed"] = ("warn", "The offsite backup failed twice in a row", oruns[0]["msg"] or "See Dashboard → Backups.")
    if oc["enabled"] and time.time() - (OSTATE.get("last_ok") or BSTATE.get("created") or time.time()) >= bcfg["overdue_days"] * 86400:
        c["offsite_overdue"] = ("warn", "No offsite backup for a while" if OSTATE.get("last_ok") else "No offsite backup has run yet",
                                "Check that the other computer is on and reachable.")
    v = BSTATE.get("verify") or {}
    if v.get("bad"):
        c["backup_verify"] = ("crit", f"The weekly backup check found {len(v['bad'])} file{'s' if len(v['bad']) > 1 else ''} that don't match",
                              "Their copies in the backup differ from the NAS. Run a backup, check the drives' health "
                              "(Dashboard → Storage) and run the check again: " + ", ".join(v["bad"][:3]))
    # folder size limits: web and WebDAV uploads stop at the limit, but Samba can't be stopped,
    # so a folder can still end up over it; say so instead of failing silently later
    for key, limit in list(SETTINGS["quotas"].items()):
        share, _, rel = key.partition(":")
        rel = rel.strip("/")
        if share not in SHARES or not mounted(share):
            continue
        try:
            used = (usage_map(share)["dirs"].get(rel) or [0])[0]
        except OSError:
            continue
        if used > limit:
            name = rel.rsplit("/", 1)[-1] if rel else SHARES[share]["name"]
            c["quota_" + key] = ("warn", f"“{name}” is over its size limit",
                                 f"{fmt_size(used)} of {fmt_size(limit)}. Copies made over Samba aren't stopped by the limit; "
                                 "move or delete something to get back under it.")
    for d in smart_info().get("drives", []):
        if d["problems"]:
            c["drive_" + d["device"]] = ("crit", f"Drive problem: {d['model'] or d['device']}",
                                         "; ".join(d["problems"]) + ". Back up your files.")
    return c


def send_alert(title, body, level, tags=None, click=""):
    cfg = SETTINGS["alerts"]
    host = os.uname().nodename
    prio = {"crit": "urgent", "warn": "high", "ok": "default"}.get(level, "default")
    if tags is None:
        tags = {"crit": "rotating_light", "warn": "warning", "ok": "white_check_mark"}.get(level, "")
    errors = notify.deliver(cfg, f"[{host}] {title}", body, prio, tags, click)
    entry = {"t": time.time(), "title": title, "level": level, "errors": errors}
    with lock:
        ASTATE["sent"] = [entry] + ASTATE["sent"][:49]
        ASTATE["last_error"] = "; ".join(errors) if errors else None
        write_json_file(ALERTS_FILE, ASTATE)
    return errors


def alert_id(key, a):
    """Stable id for one occurrence of an alert (a new one if it resolves and fires again)."""
    return f"{key}:{int(a['t'])}"


# Alerts that matter because they're quiet: re-sent every REMIND_DAYS while they stay active.
REMIND_KEYS = ("backup", "offsite")
REMIND_DAYS = 3


def alert_loop():
    time.sleep(90)
    while True:
        try:
            cur = alert_conditions()
            act = ASTATE["active"]
            for k, (lvl, title, body) in cur.items():
                if k not in act:
                    act[k] = {"t": time.time(), "level": lvl, "title": title, "body": body}
                    send_alert(title, body, lvl)
                else:
                    act[k].update(level=lvl, title=title, body=body)
                    a = act[k]
                    if k.split("_")[0] in REMIND_KEYS and time.time() - a.get("reminded", a["t"]) >= REMIND_DAYS * 86400:
                        a["reminded"] = time.time()
                        since = time.strftime("%b %-d", time.localtime(a["t"]))
                        send_alert("Reminder: " + title, f"{body} (Still the case since {since}.)", lvl)
            for k in [k for k in act if k not in cur]:
                old = act.pop(k)
                send_alert("Resolved: " + old["title"], "This is back to normal.", "ok")
            with lock:
                write_json_file(ALERTS_FILE, ASTATE)
        except Exception as e:  # noqa
            print(f"[nas-web] alerts: {e}", flush=True)
        time.sleep(60)


# ---------------------------------------------------------------- video conversion governor

def in_hours(start, end, hour):
    start, end = int(start) % 24, int(end) % 24
    return start <= hour < end if start < end else (hour >= start or hour < end) if start != end else True


def stream_governor():
    hot = False
    while True:
        try:
            cfg = SETTINGS["streams"]
            t = read_temp()
            if t is not None:
                if not hot and t >= cfg["max_temp"]:
                    hot = True
                    if STREAMS.proc and STREAMS.proc.poll() is None:
                        log("system", "-", "streams-hold", f"CPU {t:.0f} °C, conversion frozen until it's under {cfg['resume_temp']} °C")
                elif hot and t <= cfg["resume_temp"]:
                    hot = False
            off_hours = cfg["night_only"] and not in_hours(cfg["start_hour"], cfg["end_hour"], datetime.now().hour)
            STREAMS.set_hold("hot" if hot else "schedule" if off_hours else None)
        except Exception as e:  # noqa
            print(f"[nas-web] stream governor: {e}", flush=True)
        time.sleep(3)


# ---------------------------------------------------------------- janitor

def janitor():
    time.sleep(30)
    last_trash = 0
    while True:
        try:
            now = time.time()
            if now - last_trash > 6 * 3600:
                for sid in SHARES:
                    if mounted(sid):
                        n = trash_purge(share_root(sid), SETTINGS["trash_days"])
                        if n:
                            log("system", "-", "trash-purge", f"{sid}: {n} item(s) older than {SETTINGS['trash_days']} days")
                last_trash = now
            stale = []
            for p, t in list(PARTS.items()):
                # on a drive that's unplugged right now: wait until it's back
                if any(p.startswith(share_root(sid) + os.sep) and not mounted(sid) for sid in SHARES):
                    continue
                # (gone, and not just registered a moment ago by a move that's about to create it)
                if now - t > 3 * 86400 or (now - t > 600 and not os.path.exists(p)):
                    stale.append((p, t))
            for p, _ in stale:   # slow deletes outside the lock; uploads and moves share PARTS
                try:
                    rm_any(p)
                except OSError:
                    pass
            if stale:
                with lock:
                    for p, t in stale:
                        if PARTS.get(p) == t:   # untouched since we looked
                            PARTS.pop(p, None)
                    write_json_file(PARTS_FILE, PARTS)
            # sign-in throttling lists: drop addresses/accounts with nothing recent
            for table, window in ((FAILED, 300), (ACCT_FAILED, ACCT_WINDOW)):
                for k in list(table):
                    if not any(now - t < window for t in table.get(k, ())):
                        table.pop(k, None)
            old = [k for k, g in GUESTS.items() if g["exp"] < now - 7 * 86400]
            if old:
                with lock:
                    for k in old:
                        GUESTS.pop(k, None)
                    save_guests()
            expired = [k for k, l in LINKS.items() if l.get("exp") and l["exp"] < now - 7 * 86400]
            if expired:
                with lock:
                    for k in expired:
                        LINKS.pop(k, None)
                    save_links()
            for dp, _, fs in os.walk(THUMBS):
                for f in fs:
                    fp = os.path.join(dp, f)
                    try:
                        if now - os.stat(fp).st_mtime > 120 * 86400:
                            os.unlink(fp)
                    except OSError:
                        pass
        except Exception as e:  # noqa
            print(f"[nas-web] janitor: {e}", flush=True)
        time.sleep(3600)




__all__ = [n for n in dir() if not n.startswith("__")]   # everything, so `from x import *` shares it all
