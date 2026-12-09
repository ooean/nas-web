"""Page watcher: check web pages on a schedule and send a phone alert when they change, when some
text appears ("In stock") or when it disappears ("Sold out"). Pages that only fill in with
JavaScript can be loaded in headless Chromium instead.

DATA/watches.json: id -> {id, user, name, url, mode, text, only, ignore, js, every, created, paused,
last, changed, status, error, fails, hash, snap, history}"""
from core import *  # noqa: F401,F403
from system import *  # noqa: F401,F403
from alerts import *  # noqa: F401,F403
import difflib
import html.parser

WATCH_FILE = os.path.join(DATA, "watches.json")
WATCHES = read_json_file(WATCH_FILE, {})
WATCH_LOCK = threading.Lock()
WATCH_RUNNING = set()
CHROME_SEM = threading.Semaphore(1)     # one headless browser at a time (about 300 MB each)
WATCH_SEM = threading.Semaphore(3)
MAX_PAGE = 6 * 1024 * 1024
UA = "Mozilla/5.0 (X11; Linux aarch64) pi5-nas page watcher"
MODES = ("any", "appears", "gone")


def save_watches():
    write_json_file(WATCH_FILE, WATCHES)


class _Text(html.parser.HTMLParser):
    """HTML -> plain text lines, roughly as a person reads the page."""
    SKIP = {"script", "style", "noscript", "template", "svg", "head", "iframe", "object"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "header",
             "footer", "nav", "aside", "ul", "ol", "table", "dt", "dd", "pre", "blockquote", "form", "main",
             "figure", "figcaption", "option", "button", "label", "td", "th", "hr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.out.append("\n")
        if tag in ("td", "th", "a"):
            self.out.append(" ")
        if tag == "img" and not self.skip:
            alt = dict(attrs).get("alt")
            if alt:
                self.out.append(f" {alt} ")

    def handle_startendtag(self, tag, attrs):
        if tag == "br" or tag == "hr":
            self.out.append("\n")
        elif tag == "img":
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_lines(markup):
    p = _Text()
    try:
        p.feed(markup)
        p.close()
    except Exception:  # noqa  (broken markup: keep what was parsed)
        pass
    lines = []
    for line in "".join(p.out).split("\n"):
        line = re.sub(r"\s+", " ", line).strip()
        if line and (not lines or lines[-1] != line):
            lines.append(line)
    return lines


def decode_page(raw, ctype=""):
    m = re.search(r"charset=([\w-]+)", ctype or "", re.I) or re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", raw[:4096], re.I)
    enc = m.group(1) if m else None
    if isinstance(enc, bytes):
        enc = enc.decode("ascii", "ignore")
    for e in ([enc] if enc else []) + ["utf-8", "cp949"]:   # cp949: older Korean sites without a charset
        try:
            return raw.decode(e)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", "replace")


def check_url(url):
    u = urllib.parse.urlparse(url.strip())
    if u.scheme not in ("http", "https") or not u.netloc:
        raise BadPath("enter a web address starting with http:// or https://")
    return u.geturl()


def fetch_plain(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
                                               "Accept-Language": "ko,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(MAX_PAGE + 1)
        if len(raw) > MAX_PAGE:
            raise ValueError("page too large")
        return decode_page(raw, r.headers.get("Content-Type", "")), r.geturl()


def chromium_bin():
    return shutil.which("chromium") or shutil.which("chromium-browser") or "/opt/pw-browsers/chromium"


def fetch_browser(url, wait_ms=8000, timeout=60):
    """The page after its JavaScript ran, from headless Chromium."""
    with CHROME_SEM:
        prof = tempfile_dir("chrome-")
        try:
            p = subprocess.run([chromium_bin(), "--headless=new", "--disable-gpu", "--no-sandbox", "--no-first-run",
                                "--disable-extensions", "--mute-audio", "--hide-scrollbars", f"--user-data-dir={prof}",
                                f"--virtual-time-budget={wait_ms}", "--window-size=1280,2000", "--dump-dom", url],
                               capture_output=True, timeout=timeout)
        finally:
            shutil.rmtree(prof, ignore_errors=True)
    if p.returncode != 0 and not p.stdout:
        raise RuntimeError("the browser couldn't load the page")
    return p.stdout.decode("utf-8", "replace"), url


def tempfile_dir(prefix):
    import tempfile
    base = os.path.join(DATA, "tmp")
    os.makedirs(base, exist_ok=True)
    return tempfile.mkdtemp(prefix=prefix, dir=base)


def terms(s):
    return [t.strip().lower() for t in re.split(r"[,\n]", s or "") if t.strip()]


def page_lines(w):
    markup, _ = fetch_browser(w["url"]) if w.get("js") else fetch_plain(w["url"])
    lines = html_to_lines(markup)
    only, ignore = terms(w.get("only")), terms(w.get("ignore"))
    if only:
        lines = [l for l in lines if any(t in l.lower() for t in only)]
    if ignore:
        lines = [l for l in lines if not any(t in l.lower() for t in ignore)]
    return lines[:4000]


def diff_lines(old, new):
    added, removed = [], []
    for op in difflib.ndiff(old, new):
        if op.startswith("+ "):
            added.append(op[2:])
        elif op.startswith("- "):
            removed.append(op[2:])
    return added, removed


def watch_public(w, full=False):
    keys = ("id", "name", "url", "mode", "text", "only", "ignore", "js", "every", "created", "paused", "last", "changed",
            "status", "error", "fails", "present", "lines")
    out = {k: w.get(k) for k in keys}
    out["history"] = (w.get("history") or [])[:20 if full else 1]
    if full:
        out["snap"] = (w.get("snap") or [])[:400]
    return out


def run_watch(wid, notify_change=True):
    """Check one page now. Returns the watch."""
    with WATCH_LOCK:
        w = WATCHES.get(wid)
        if not w or wid in WATCH_RUNNING:
            return w
        WATCH_RUNNING.add(wid)
    try:
        with WATCH_SEM:
            try:
                lines = page_lines(w)
                err = None
            except Exception as e:  # noqa
                lines, err = None, (str(e.reason) if hasattr(e, "reason") else str(e)) or type(e).__name__
        now = time.time()
        alert = None
        with WATCH_LOCK:
            w = WATCHES.get(wid)
            if not w:
                return None
            w["last"] = now
            if err:
                w["fails"] = w.get("fails", 0) + 1
                w["status"], w["error"] = "error", err[:200]
                if w["fails"] == 3:
                    alert = (f"Page watch isn't working: {w['name']}", f"The last 3 checks failed ({err[:120]}).", "warn", "warning")
            else:
                first = w.get("snap") is None
                old = w.get("snap") or []
                w["fails"], w["status"], w["error"] = 0, "ok", None
                w["lines"] = len(lines)
                txt = (w.get("text") or "").lower()
                present = bool(txt) and any(txt in l.lower() for l in lines)
                was = w.get("present")
                w["present"] = present if txt else None
                added, removed = diff_lines(old, lines)
                changed = bool(added or removed) and not first
                if changed:
                    w["snap"] = lines
                    w["changed"] = now
                    w.setdefault("history", []).insert(0, {"t": now, "added": added[:30], "removed": removed[:30],
                                                           "na": len(added), "nr": len(removed)})
                    del w["history"][30:]
                elif first:
                    w["snap"] = lines
                fire = False
                if not first:
                    if w["mode"] == "any":
                        fire = changed
                    elif w["mode"] == "appears":
                        fire = present and was is False
                    elif w["mode"] == "gone":
                        fire = (not present) and was is True
                if fire and notify_change:
                    if w["mode"] == "any":
                        body = "\n".join([f"+ {a[:140]}" for a in added[:4]] + [f"− {r[:140]}" for r in removed[:3]])
                        more = len(added) + len(removed) - min(len(added), 4) - min(len(removed), 3)
                        if more > 0:
                            body += f"\n…and {more} more line{'s' if more > 1 else ''}"
                        alert = (f"Changed: {w['name']}", body or "The page changed.", "info", "eyes")
                    elif w["mode"] == "appears":
                        alert = (f"“{w['text']}” is on {w['name']}", f"It just appeared on the page.\n{w['url']}", "warn", "eyes,tada")
                    else:
                        alert = (f"“{w['text']}” is gone from {w['name']}", f"It's no longer on the page.\n{w['url']}", "warn", "eyes,tada")
            save_watches()
        if alert:
            send_alert(alert[0], alert[1], alert[2], tags=alert[3], click=w["url"])
        return w
    finally:
        WATCH_RUNNING.discard(wid)


def watch_loop():
    time.sleep(45)
    while True:
        try:
            now = time.time()
            with WATCH_LOCK:
                due = [w["id"] for w in WATCHES.values()
                       if not w.get("paused") and w["id"] not in WATCH_RUNNING
                       and now - (w.get("last") or 0) >= max(5, w.get("every") or 60) * 60]
            for wid in due[:6]:
                threading.Thread(target=run_watch, args=(wid,), daemon=True, name="watch").start()
        except Exception as e:  # noqa
            print(f"[nas-web] watch: {e}", flush=True)
        time.sleep(30)


def watch_fields(d, w):
    if "url" in d:
        w["url"] = check_url(d["url"])
    if "name" in d:
        w["name"] = str(d["name"] or "").strip()[:80] or urllib.parse.urlparse(w["url"]).netloc
    if "mode" in d:
        w["mode"] = d["mode"] if d["mode"] in MODES else "any"
    for k in ("text", "only", "ignore"):
        if k in d:
            w[k] = str(d[k] or "").strip()[:300]
    if "js" in d:
        w["js"] = bool(d["js"])
    if "every" in d:
        w["every"] = max(5, min(7 * 1440, int(d["every"] or 60)))
    if w["mode"] != "any" and not w.get("text"):
        raise BadPath("enter the text to look for")


class WatchHandler:
    def _my_watch(self, wid):
        w = WATCHES.get(wid or "")
        if not w or (w["user"] != self.user and not self.is_admin):
            raise FileNotFoundError
        return w

    def get_watch(self):
        q = self.query()
        if q.get("id"):
            return self.send_json(watch_public(self._my_watch(q["id"]), full=True))
        mine = [watch_public(w) for w in WATCHES.values() if w["user"] == self.user]
        mine.sort(key=lambda w: -(w.get("changed") or w.get("created") or 0))
        self.send_json({"watches": mine, "running": [i for i in WATCH_RUNNING]})

    def post_watch(self):
        d = self.read_json()
        op = d.get("op")
        if op == "preview":
            w = {"url": "", "mode": "any"}
            watch_fields({k: v for k, v in d.items() if k in ("url", "only", "ignore", "js")} | {"mode": "any"}, w)
            try:
                lines = page_lines(w)
            except Exception as e:  # noqa
                return self.err(502, f"Couldn't load the page: {getattr(e, 'reason', None) or e}")
            txt = (d.get("text") or "").strip().lower()
            return self.send_json({"lines": lines[:300], "total": len(lines),
                                   "found": any(txt in l.lower() for l in lines) if txt else None})
        if op == "add":
            if sum(1 for w in WATCHES.values() if w["user"] == self.user) >= 50:
                return self.err(400, "that's 50 watches already")
            w = {"id": secrets.token_hex(5), "user": self.user, "created": time.time(), "mode": "any", "every": 60,
                 "status": "new", "snap": None, "history": [], "url": ""}
            watch_fields({"name": ""} | d, w)
            with WATCH_LOCK:
                WATCHES[w["id"]] = w
                save_watches()
            log(self.user, self.ip, "watch-add", w["url"])
            run_watch(w["id"], notify_change=False)
            return self.send_json(watch_public(WATCHES[w["id"]], full=True))
        w = self._my_watch(d.get("id"))
        if op == "edit":
            with WATCH_LOCK:
                before = (w["url"], w.get("only"), w.get("ignore"), w.get("js"))
                watch_fields(d, w)
                if before != (w["url"], w.get("only"), w.get("ignore"), w.get("js")):
                    w["snap"], w["present"] = None, None   # what's watched changed: start again from here
                save_watches()
            threading.Thread(target=run_watch, args=(w["id"], False), daemon=True).start()
        elif op == "check":
            run_watch(w["id"])
        elif op == "pause":
            with WATCH_LOCK:
                w["paused"] = bool(d.get("paused", True))
                save_watches()
        elif op == "delete":
            with WATCH_LOCK:
                WATCHES.pop(w["id"], None)
                save_watches()
            return self.send_json({"ok": True})
        else:
            return self.err(400, "unknown op")
        self.send_json(watch_public(WATCHES[w["id"]], full=True))


__all__ = [n for n in dir() if not n.startswith("__")]
