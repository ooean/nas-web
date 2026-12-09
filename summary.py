"""The weekly summary: one short message (ntfy / e-mail) with storage, temperatures, backups, sign-ins,
new files and archive suggestions for the week, so the NAS doesn't only speak up when something breaks."""
from core import *  # noqa: F401,F403
from system import *  # noqa: F401,F403
from files import *  # noqa: F401,F403
from backup import *  # noqa: F401,F403
from alerts import *  # noqa: F401,F403
from archive import *  # noqa: F401,F403

WEEK = 7 * 86400
SSTATE = ASTATE.setdefault("summary", {})   # {"t", "title", "body", "errors", "snap": {share: used}}


def week_activity(since):
    """Sign-in counts from the activity log (the file keeps far more than the 300 shown on the page)."""
    ok = failed = 0
    ips, people = set(), set()
    for path in (LOG_FILE + ".1", LOG_FILE):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    if '"login' not in line:
                        continue
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    if e.get("t", 0) < since:
                        continue
                    if e["action"] in ("login", "login-passkey", "login-guest"):
                        ok += 1
                        ips.add(e.get("ip"))
                        people.add(e.get("user"))
                    elif e["action"] == "login-failed":
                        failed += 1
        except OSError:
            pass
    return ok, failed, len(ips), sorted(p for p in people if p)


def new_files(sid, since):
    """Files added to a share this week (ctime: when they arrived here; uploads keep their own mtime)."""
    n = size = 0
    root = share_root(sid)
    for dp, ds, fs in os.walk(root):
        if dp == root:
            ds[:] = [d for d in ds if d != TRASH]
        if sid == "usb" and dp == root:
            ds[:] = [d for d in ds if d != BACKUP_ROOT]
        ds[:] = [d for d in ds if not d.startswith(".")]
        for f in fs:
            try:
                st = os.lstat(os.path.join(dp, f))
            except OSError:
                continue
            if st.st_ctime >= since and not f.startswith("."):
                n += 1
                size += st.st_size
    return n, size


def build_summary():
    now = time.time()
    since = now - WEEK
    host = os.uname().nodename
    lines, snap, prev = [], {}, SSTATE.get("snap") or {}
    worst = "ok"
    # storage
    lines.append("STORAGE")
    for sid in SHARES:
        if not mounted(sid):
            lines.append(f"• {SHARES[sid]['name']}: not connected")
            continue
        u = shutil.disk_usage(share_root(sid))
        snap[sid] = u.used
        delta = u.used - prev[sid] if sid in prev else None
        n, b = new_files(sid, since)
        pct = u.used / u.total * 100 if u.total else 0
        lines.append(f"• {SHARES[sid]['name']}: {pct:.0f}% full, {fmt_size(u.free)} free"
                     + (f" ({'+' if delta >= 0 else '−'}{fmt_size(abs(delta))} this week)" if delta is not None and abs(delta) >= 1024 ** 2 else "")
                     + (f"; {n} new file{'s' if n != 1 else ''} ({fmt_size(b)})" if n else ""))
        if pct >= SETTINGS["alerts"]["disk_pct"]:
            worst = "warn"
    # temperatures
    pts = [p for p in METRICS.query(WEEK, 336)["points"] if not p.get("gap")]
    temps = [p["temp"] for p in pts if p.get("temp") is not None]
    if temps:
        hot = sum(1 for t in temps if t >= SETTINGS["alerts"]["temp_c"])
        lines += ["", "TEMPERATURE", f"• CPU averaged {sum(temps) / len(temps):.0f} °C, peaked at {max(temps):.0f} °C"
                  + (f"; above {SETTINGS['alerts']['temp_c']} °C for about {hot / 2:.0f} h" if hot else "")]
        if hot:
            worst = "warn"
    # backups
    lines += ["", "BACKUPS"]
    runs = [r for r in BSTATE.get("runs", []) if r["start"] >= since]
    if BSTATE.get("last_ok"):
        lines.append(f"• Last good backup: {datetime.fromtimestamp(BSTATE['last_ok']).strftime('%a %d %b %H:%M')}"
                     + (f" · {sum(r['ok'] for r in runs)} ok, {sum(not r['ok'] for r in runs)} failed this week" if runs else ""))
        if now - BSTATE["last_ok"] > SETTINGS["backup"]["overdue_days"] * 86400:
            worst = "warn"
    else:
        lines.append("• No backup has run yet. Plug the USB drive into the Pi; it starts by itself.")
        worst = "warn"
    v = BSTATE.get("verify")
    if v and v.get("t", 0) >= since:
        lines.append(f"• Backup check: {v['error']}" if v.get("error") else
                     f"• Backup check: {v['ok']} of {v['checked']} sample files match" + (f", {len(v['bad'])} DON'T" if v["bad"] else " ✓"))
    if SETTINGS["offsite"]["enabled"]:
        o = OSTATE.get("last_ok")
        lines.append(f"• Offsite copy: last {datetime.fromtimestamp(o).strftime('%a %d %b')}" if o else "• Offsite copy: none yet")
    # sign-ins
    ok, failed, ips, people = week_activity(since)
    lines += ["", "SIGN-INS", f"• {ok} sign-in{'s' if ok != 1 else ''} from {ips} address{'es' if ips != 1 else ''}"
              + (f" ({', '.join(people[:5])})" if people else "") + (f"; {failed} failed" if failed else "")]
    # archive suggestions
    r = COLD.get("result")
    if r and r.get("total", 0) >= 1024 ** 3:
        lines += ["", "ROOM TO FREE", f"• {fmt_size(r['total'])} on the NAS hasn't changed in {r['months']} months; "
                  "Dashboard → Storage → Archive suggestions can move it to the archive drive."]
    # alerts
    act = list(ASTATE.get("active", {}).values())
    if act:
        lines += ["", "OPEN ALERTS"] + [f"• {a['title']}" for a in act]
        worst = "warn"
    title = f"Weekly summary · {host}" + (" · all good" if worst == "ok" else "")
    return title, "\n".join(lines), worst, snap


def send_summary(trigger="schedule"):
    title, body, worst, snap = build_summary()
    errors = notify.deliver(SETTINGS["alerts"], title, body, "default" if worst == "ok" else "high",
                            "bar_chart" if worst == "ok" else "bar_chart,warning")
    with lock:
        SSTATE.update(t=time.time(), title=title, body=body, errors=errors, trigger=trigger, snap=snap)
        write_json_file(ALERTS_FILE, ASTATE)
    log("system", "-", "weekly-summary", "; ".join(errors) if errors else "sent")
    return errors


def summary_due(now=None):
    c = SETTINGS["summary"]
    now = datetime.now() if now is None else now
    slot = (now - timedelta(days=(now.weekday() - c["weekday"]) % 7)).replace(hour=c["hour"], minute=0, second=0, microsecond=0)
    if slot > now:
        slot -= timedelta(days=7)
    return c["enabled"] and (SSTATE.get("t") or 0) < slot.timestamp() and now.timestamp() - slot.timestamp() < 2 * 86400


def summary_loop():
    time.sleep(120)
    while True:
        try:
            a = SETTINGS["alerts"]
            if summary_due() and (a["ntfy_url"] or (a["email"]["host"] and a["email"]["to"])):
                send_summary()
        except Exception as e:  # noqa
            print(f"[nas-web] weekly summary: {e}", flush=True)
        time.sleep(300)


class SummaryHandler:
    """Mixed into server.Handler."""

    def get_admin_summary(self):
        title, body, worst, _ = build_summary()
        self.send_json({"settings": SETTINGS["summary"], "preview": {"title": title, "body": body, "level": worst},
                        "last": {k: SSTATE.get(k) for k in ("t", "title", "errors", "trigger")}})

    def post_admin_summary(self):
        d = self.read_json()
        if d.get("op") == "send":
            a = SETTINGS["alerts"]
            if not a["ntfy_url"] and not (a["email"]["host"] and a["email"]["to"]):
                return self.err(400, "set up phone alerts (ntfy) or e-mail first")
            errors = send_summary("manual")
            if errors:
                return self.err(502, "; ".join(errors))
            return self.send_json({"ok": True})
        if d.get("op") == "settings":
            with lock:
                c = SETTINGS["summary"]
                c["enabled"] = bool(d.get("enabled", c["enabled"]))
                c["weekday"] = int(d.get("weekday", c["weekday"])) % 7
                c["hour"] = int(d.get("hour", c["hour"])) % 24
                save_settings()
            log(self.user, self.ip, "settings", "weekly summary " + ("on" if c["enabled"] else "off"))
            return self.send_json({"ok": True})
        self.err(400, "unknown op")


__all__ = [n for n in dir() if not n.startswith("__")]   # everything, so `from x import *` shares it all
