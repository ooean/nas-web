"""Read later: save a web page as a clean, offline article (text + its images, kept on the Pi) plus
a PDF of the whole page, so it survives the original being changed or deleted. Full-text search.

DATA/reading.db: items + an FTS5 index. DATA/reading/<id>/: article.html, images, page.pdf"""
from core import *  # noqa: F401,F403
from system import *  # noqa: F401,F403
from watch import *  # noqa: F401,F403   (page fetching, decoding, headless Chromium)
import concurrent.futures
import html.parser
import sqlite3

READ_DB = os.path.join(DATA, "reading.db")
READ_DIR = os.path.join(DATA, "reading")
READ_JOBS = set()
READ_SEM = threading.Semaphore(2)
os.makedirs(READ_DIR, exist_ok=True)


def read_db():
    db = sqlite3.connect(READ_DB, timeout=10)
    db.row_factory = sqlite3.Row
    return db


with read_db() as _db:
    _db.execute("PRAGMA journal_mode=WAL")
    _db.execute("CREATE TABLE IF NOT EXISTS items (n INTEGER PRIMARY KEY, id TEXT UNIQUE, user TEXT, url TEXT, title TEXT, "
                "site TEXT, author TEXT, published TEXT, excerpt TEXT, image TEXT, added REAL, read_at REAL, starred INTEGER DEFAULT 0, "
                "words INTEGER, status TEXT, error TEXT, pdf INTEGER DEFAULT 0, how TEXT)")
    _db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(title, body, site, tokenize='unicode61 remove_diacritics 2')")
os.chmod(READ_DB, 0o600)


# ------------------------------------------------------------------ a small DOM
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
CLOSES_P = {"p", "div", "ul", "ol", "table", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "section",
            "article", "figure", "dl", "hr", "header", "footer", "aside", "nav", "form", "main"}


class N:
    __slots__ = ("tag", "attrs", "kids", "parent", "score")

    def __init__(self, tag, attrs=None, parent=None):
        self.tag, self.attrs, self.kids, self.parent, self.score = tag, attrs or {}, [], parent, None

    def iter(self):
        stack = [self]
        while stack:
            n = stack.pop()
            yield n
            stack.extend(k for k in reversed(n.kids) if isinstance(k, N))

    def text(self):
        out = []
        stack = [self]
        while stack:
            n = stack.pop()
            if isinstance(n, str):
                out.append(n)
            else:
                stack.extend(reversed(n.kids))
        return re.sub(r"\s+", " ", "".join(out)).strip()

    def remove(self):
        if self.parent and self in self.parent.kids:
            self.parent.kids.remove(self)
        self.parent = None


class _Dom(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = N("#root")
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        if tag in CLOSES_P and self.cur.tag == "p":
            self.cur = self.cur.parent or self.root
        if tag == "li" and self.cur.tag == "li":
            self.cur = self.cur.parent or self.root
        n = N(tag, {k: (v or "") for k, v in attrs}, self.cur)
        self.cur.kids.append(n)
        if tag not in VOID:
            self.cur = n

    def handle_startendtag(self, tag, attrs):
        self.cur.kids.append(N(tag, {k: (v or "") for k, v in attrs}, self.cur))

    def handle_endtag(self, tag):
        n = self.cur
        while n is not None and n.tag != tag:
            n = n.parent
        if n is not None and n.parent is not None:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.kids.append(data)


def parse_html(markup):
    p = _Dom()
    try:
        p.feed(markup)
        p.close()
    except Exception:  # noqa
        pass
    return p.root


# ------------------------------------------------------------------ article extraction
DROP_TAGS = {"script", "style", "noscript", "iframe", "form", "nav", "footer", "aside", "svg", "button", "input", "select",
             "textarea", "template", "object", "embed", "canvas", "dialog", "header", "link", "meta", "head", "title"}
NEG = re.compile(r"comment|share|social|sns|related|recommend|sidebar|footer|foot\b|nav|menu|subscribe|newsletter|\bad\b|ads\b|"
                 r"advert|banner|promo|sponsor|cookie|consent|popup|modal|breadcrumb|\btags?\b|byline-?share|author-?box|outbrain|"
                 r"taboola|widget|rank|popular|most-?read|reply|login|signup|toolbar|pagination|copyright|hidden|skip|reflist|references|"
                 r"footnote|navbox|catlinks|editsection|noprint|mw-jump|\btoc\b|sister|portal", re.I)
POS = re.compile(r"article|body|content|entry|main|page|post|text|blog|story|news|view|dic_area|newsct|read", re.I)
BLOCKISH = {"p", "pre", "td", "blockquote", "li", "dd"}


def cls_id(n):
    return f"{n.attrs.get('class', '')} {n.attrs.get('id', '')} {n.attrs.get('itemprop', '')} {n.attrs.get('role', '')}"


def is_hidden(n):
    st = n.attrs.get("style", "").replace(" ", "").lower()
    return "display:none" in st or "visibility:hidden" in st or "hidden" in n.attrs or n.attrs.get("aria-hidden") == "true"


def link_density(n):
    total = len(n.text()) or 1
    links = sum(len(a.text()) for a in n.iter() if a.tag == "a")
    return links / total


def meta_info(root):
    m = {}
    for n in root.iter():
        if n.tag == "meta":
            k = (n.attrs.get("property") or n.attrs.get("name") or n.attrs.get("itemprop") or "").lower()
            if k and n.attrs.get("content"):
                m.setdefault(k, n.attrs["content"].strip())
        elif n.tag == "title" and "title" not in m:
            m["title"] = n.text()
        elif n.tag == "time" and n.attrs.get("datetime"):
            m.setdefault("time", n.attrs["datetime"])
        elif n.tag == "link" and "canonical" in n.attrs.get("rel", "").lower():
            m.setdefault("canonical", n.attrs.get("href", ""))
    ld = {}
    for n in root.iter():
        if n.tag == "script" and "ld+json" in n.attrs.get("type", ""):
            try:
                data = json.loads("".join(k for k in n.kids if isinstance(k, str)))
            except ValueError:
                continue
            items = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
            for it in items:
                if isinstance(it, dict) and str(it.get("@type", "")).lower().endswith(("article", "posting", "newsarticle", "blogposting")):
                    ld = it
                    break
    return m, ld


def ld_author(ld):
    a = ld.get("author")
    if isinstance(a, list):
        a = a[0] if a else None
    if isinstance(a, dict):
        return a.get("name")
    return a if isinstance(a, str) else None


def pick_article(root):
    for n in list(root.iter()):
        if n is root:
            continue
        if n.tag in DROP_TAGS or is_hidden(n):
            n.remove()
            continue
        ci = cls_id(n)
        if n.tag not in ("body", "html", "article", "main") and NEG.search(ci) and not POS.search(ci):
            n.remove()
    body = next((n for n in root.iter() if n.tag == "body"), root)
    # direct hits first: elements that say they're the article body
    for n in body.iter():
        ip = n.attrs.get("itemprop", "")
        if ip == "articleBody" or n.attrs.get("id") in ("dic_area", "articleBodyContents", "articeBody", "article-view-content-div", "newsct_article"):
            if len(n.text()) > 200:
                return n
    cands = []

    def bump(n, s):
        if n is None or n is root:
            return
        if n.score is None:
            n.score = {"div": 5, "article": 10, "section": 3, "main": 5, "pre": 3, "td": 3, "blockquote": 3,
                       "ol": -3, "ul": -3, "dl": -3, "form": -3, "h1": -5, "h2": -5, "h3": -5, "th": -5}.get(n.tag, 0)
            ci = cls_id(n)
            n.score += (25 if POS.search(ci) else 0) - (25 if NEG.search(ci) else 0)
            cands.append(n)
        n.score += s
    for n in body.iter():
        direct = "".join(k for k in n.kids if isinstance(k, str)).strip()
        if n.tag in BLOCKISH or (n.tag in ("div", "section", "span", "font") and len(direct) >= 60):
            t = n.text() if n.tag in BLOCKISH else direct
            if len(t) < 25 or (n.tag in BLOCKISH and link_density(n) > 0.5):
                continue
            s = 1 + len(re.findall(r"[,，、]", t)) + min(len(t) / 100, 3)
            if n.tag == "li":   # list items count for less: lists of links, references, menus
                s /= 3
            if n.tag in BLOCKISH:
                bump(n.parent, s)
                bump(n.parent.parent if n.parent else None, s / 2)
            else:
                bump(n, s)
                bump(n.parent, s / 2)
    if not cands:
        return body
    for c in cands:
        c.score *= (1 - link_density(c))
    top = max(cands, key=lambda c: c.score)
    # bring in siblings that also look like article text (split articles, intro paragraphs)
    if top.parent is not None:
        keep = []
        thr = max(10, top.score * 0.2)
        for sib in top.parent.kids:
            if not isinstance(sib, N):
                continue
            if sib is top or (sib.score is not None and sib.score >= thr) or (sib.tag == "p" and len(sib.text()) > 80 and link_density(sib) < 0.25):
                keep.append(sib)
        if len(keep) > 1:
            wrap = N("div")
            wrap.kids = keep
            return wrap
    return top


KEEP = {"p", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "blockquote", "pre", "code", "em", "strong", "b", "i", "u", "s",
        "sub", "sup", "a", "img", "figure", "figcaption", "br", "hr", "table", "thead", "tbody", "tr", "td", "th", "caption",
        "dl", "dt", "dd", "div", "picture", "mark", "small", "q", "abbr", "time", "kbd"}
RENAME = {"h1": "h2", "section": "div", "article": "div", "main": "div", "center": "div", "font": "span", "big": "strong", "tt": "code"}
UNWRAP = {"span", "picture", "label", "nobr", "o:p"}


def img_src(n, base):
    a = n.attrs
    for k in ("data-src", "data-original", "data-lazy-src", "data-url", "data-lazy", "src"):
        v = a.get(k, "").strip()
        if v and not v.startswith("data:"):
            return urllib.parse.urljoin(base, v)
    for k in ("data-srcset", "srcset"):
        v = a.get(k, "").strip()
        if v:
            parts = [p.strip().split(" ")[0] for p in v.split(",") if p.strip()]
            if parts:
                return urllib.parse.urljoin(base, parts[-1])
    return None


def serialize(n, base, imgs, out):
    """Safe HTML: only KEEP tags, only a few attributes, links made absolute, images collected."""
    for k in n.kids:
        if isinstance(k, str):
            out.append(html_escape(k).replace("&#x27;", "'"))
            continue
        tag = RENAME.get(k.tag, k.tag)
        if tag == "img":
            w, hh = k.attrs.get("width", ""), k.attrs.get("height", "")
            if (w.isdigit() and int(w) <= 2) or (hh.isdigit() and int(hh) <= 2):
                continue
            src = img_src(k, base)
            if src and src.startswith(("http://", "https://")):
                if src not in imgs:
                    imgs[src] = f"{len(imgs):02d}"
                alt = html_escape(k.attrs.get("alt", ""))
                out.append(f'<img src="asset:{imgs[src]}" alt="{alt}" loading="lazy">')
            continue
        if tag in UNWRAP or tag not in KEEP:
            serialize(k, base, imgs, out)
            if tag not in UNWRAP and tag in ("li", "tr"):
                out.append(" ")
            continue
        if tag in ("br", "hr"):
            out.append(f"<{tag}>")
            continue
        attrs = ""
        if tag == "a":
            href = urllib.parse.urljoin(base, k.attrs.get("href", "").strip())
            if href.startswith(("http://", "https://", "mailto:")):
                attrs = f' href="{html_escape(href)}" target="_blank" rel="noopener noreferrer"'
        elif tag in ("td", "th"):
            for at in ("colspan", "rowspan"):
                if k.attrs.get(at, "").isdigit():
                    attrs += f' {at}="{k.attrs[at]}"'
        elif tag == "ol" and k.attrs.get("start", "").isdigit():
            attrs = f' start="{k.attrs["start"]}"'
        inner = []
        serialize(k, base, imgs, inner)
        inner = "".join(inner)
        if tag in ("p", "div", "li", "figure", "blockquote", "h2", "h3", "h4", "h5", "h6", "a", "strong", "em", "b", "i",
                   "span", "figcaption", "td") and not re.sub(r"<(?!img)[^>]+>|\s|&nbsp;", "", inner):
            continue   # empty after cleaning
        out.append(f"<{tag}{attrs}>{inner}</{tag}>")


def fetch_images(imgs, folder):
    """Download the article's images next to it. Returns {key: filename} for the ones that worked."""
    got = {}

    def one(item):
        url, key = item
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "image/*"})
            with urllib.request.urlopen(req, timeout=20) as r:
                ct = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                data = r.read(10 * 1024 * 1024 + 1)
            if len(data) > 10 * 1024 * 1024 or len(data) < 200:
                return None
            ext = {"image/jpeg": "jpg", "image/png": "png", "image/gif": "gif", "image/webp": "webp", "image/avif": "avif"}.get(ct)
            if not ext:
                sig = data[:12]
                ext = "jpg" if sig[:3] == b"\xff\xd8\xff" else "png" if sig[:4] == b"\x89PNG" else "gif" if sig[:3] == b"GIF" \
                    else "webp" if sig[8:12] == b"WEBP" else None
            if not ext:
                return None
            name = f"{key}.{ext}"
            with open(os.path.join(folder, name), "wb") as f:
                f.write(data)
            return key, name
        except Exception:  # noqa
            return None
    with concurrent.futures.ThreadPoolExecutor(6) as ex:
        for r in ex.map(one, list(imgs.items())[:60]):
            if r:
                got[r[0]] = r[1]
    return got


def extract(markup, url):
    root = parse_html(markup)
    m, ld = meta_info(root)
    base = url
    for n in root.iter():
        if n.tag == "base" and n.attrs.get("href"):
            base = urllib.parse.urljoin(url, n.attrs["href"])
            break
    title = (m.get("og:title") or m.get("twitter:title") or ld.get("headline") or m.get("title") or "").strip()
    art = pick_article(root)
    imgs, out = {}, []
    serialize(art, base, imgs, out)
    body = "".join(out)
    import html as _html
    text = re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", body))).strip()
    if len(text) < 300 and isinstance(ld.get("articleBody"), str) and len(ld["articleBody"]) > len(text):
        text = ld["articleBody"].strip()
        body = "".join(f"<p>{html_escape(p.strip())}</p>" for p in re.split(r"\n\s*\n|\n", text) if p.strip())
        imgs = {}
    lead = m.get("og:image") or m.get("twitter:image")
    if isinstance(ld.get("image"), (str, dict, list)) and not lead:
        li = ld["image"]
        li = li[0] if isinstance(li, list) and li else li
        lead = li.get("url") if isinstance(li, dict) else li if isinstance(li, str) else None
    if lead:
        lead = urllib.parse.urljoin(base, lead)
        if lead not in imgs:
            imgs[lead] = "lead"
    site = m.get("og:site_name") or urllib.parse.urlparse(url).netloc.removeprefix("www.")
    if title and site and title.endswith(site) and len(title) > len(site) + 3:
        title = title[: -len(site)].rstrip(" -|·:")
    m2 = re.match(r"^(.{12,}?)\s+[-|–—·:]\s+([^-|–—·:]{2,40})$", title or "")
    if m2 and re.sub(r"\W", "", m2.group(2).lower()) in urllib.parse.urlparse(url).netloc.replace(".", "").lower():
        title = m2.group(1)   # "Raspberry Pi - Wikipedia" on wikipedia.org
    return {"title": title or site, "site": site, "author": (m.get("author") or m.get("article:author") or ld_author(ld) or "")[:120],
            "published": (m.get("article:published_time") or ld.get("datePublished") or m.get("time") or m.get("date") or "")[:40],
            "excerpt": (m.get("og:description") or m.get("description") or text[:300])[:400].strip(),
            "body": body, "text": text, "imgs": imgs, "lead": lead}


def save_pdf(iid, url):
    folder = os.path.join(READ_DIR, iid)
    with CHROME_SEM:
        prof = tempfile_dir("chrome-")
        try:
            subprocess.run([chromium_bin(), "--headless=new", "--disable-gpu", "--no-sandbox", "--no-first-run", "--disable-extensions",
                            "--mute-audio", f"--user-data-dir={prof}", "--no-pdf-header-footer", "--virtual-time-budget=6000",
                            f"--print-to-pdf={os.path.join(folder, 'page.pdf')}", url], capture_output=True, timeout=90)
        except (OSError, subprocess.SubprocessError):
            pass
        finally:
            shutil.rmtree(prof, ignore_errors=True)
    ok = os.path.isfile(os.path.join(folder, "page.pdf")) and os.path.getsize(os.path.join(folder, "page.pdf")) > 1000
    with read_db() as db:
        db.execute("UPDATE items SET pdf=? WHERE id=?", (1 if ok else 0, iid))


def save_article(iid):
    with read_db() as db:
        row = db.execute("SELECT * FROM items WHERE id=?", (iid,)).fetchone()
    if not row or iid in READ_JOBS:
        return
    READ_JOBS.add(iid)
    url = row["url"]
    folder = os.path.join(READ_DIR, iid)
    os.makedirs(folder, exist_ok=True)
    try:
        with READ_SEM:
            how, art, err = "plain", None, None
            try:
                markup, final = fetch_plain(url)
                art = extract(markup, final)
            except Exception as e:  # noqa
                err = str(getattr(e, "reason", None) or e)
            if art is None or len(art["text"]) < 500:
                try:   # blocked, or the page builds itself with JavaScript: ask a real browser
                    markup, final = fetch_browser(url, wait_ms=6000)
                    art2 = extract(markup, final)
                    if art is None or len(art2["text"]) > len(art["text"]):
                        art, how = art2, "browser"
                except Exception as e:  # noqa
                    err = err or str(e)
            if art is None:
                with read_db() as db:
                    db.execute("UPDATE items SET status='error', error=? WHERE id=?", (f"Couldn't load the page: {err}"[:300], iid))
                return
            got = fetch_images(art["imgs"], folder)
            body = re.sub(r'<img src="asset:(\w+)"([^>]*)>', lambda mm: f'<img src="asset:{got[mm.group(1)]}"{mm.group(2)}>' if mm.group(1) in got else "", art["body"])
            with open(os.path.join(folder, "article.html"), "w", encoding="utf-8") as f:
                f.write(body)
            image = got.get("lead") or next((got[k] for k in sorted(got) if k != "lead"), None)
            words = len(art["text"].split())
            with read_db() as db:
                db.execute("UPDATE items SET title=?, site=?, author=?, published=?, excerpt=?, image=?, words=?, status='ok', "
                           "error=NULL, how=? WHERE id=?", (art["title"][:300], art["site"][:120], art["author"], art["published"],
                                                            art["excerpt"], image, words, how, iid))
                n = db.execute("SELECT n FROM items WHERE id=?", (iid,)).fetchone()[0]
                db.execute("DELETE FROM items_fts WHERE rowid=?", (n,))
                db.execute("INSERT INTO items_fts(rowid, title, body, site) VALUES (?,?,?,?)", (n, art["title"], art["text"], art["site"]))
        save_pdf(iid, url)
    except Exception as e:  # noqa
        with read_db() as db:
            db.execute("UPDATE items SET status='error', error=? WHERE id=?", (f"{type(e).__name__}: {e}"[:300], iid))
    finally:
        READ_JOBS.discard(iid)


def read_resume():
    """At start: finish saves that were cut off by a restart."""
    time.sleep(20)
    with read_db() as db:
        ids = [r[0] for r in db.execute("SELECT id FROM items WHERE status='saving'")]
    for iid in ids:
        threading.Thread(target=save_article, args=(iid,), daemon=True).start()


READER_CSS = """
:root{--bg:#fbfaf7;--fg:#1f2328;--mut:#6b6f76;--ln:#2563eb;--rule:#e6e3dc;--code:#f1efe9}
:root[data-t=dark]{--bg:#16181d;--fg:#e4e6eb;--mut:#9aa0aa;--ln:#7aa7ff;--rule:#2b2f37;--code:#22262e}
:root[data-t=sepia]{--bg:#f4ecd8;--fg:#3b2f20;--mut:#7a6a55;--ln:#8a4b12;--rule:#e2d5b8;--code:#ebe0c6}
html{background:var(--bg);color:var(--fg);-webkit-text-size-adjust:100%}
body{margin:0;padding:28px 22px 80px;font:var(--fs,19px)/1.7 ui-serif,Georgia,"Noto Serif KR","Nanum Myeongjo",serif}
body.sans{font-family:system-ui,-apple-system,"Apple SD Gothic Neo","Noto Sans KR",sans-serif}
article{max-width:680px;margin:0 auto;word-break:keep-all;overflow-wrap:anywhere}
h1{font-size:1.75em;line-height:1.25;margin:.2em 0 .35em;letter-spacing:-.01em}
.meta{color:var(--mut);font:14px/1.5 system-ui,sans-serif;margin-bottom:2em;padding-bottom:1.2em;border-bottom:1px solid var(--rule)}
.meta a{color:var(--mut)}
h2,h3,h4{line-height:1.3;margin:1.6em 0 .5em}
p{margin:0 0 1.1em}
a{color:var(--ln)}
img{max-width:100%;height:auto;display:block;margin:1.2em auto;border-radius:6px}
figure{margin:1.4em 0}figcaption{color:var(--mut);font-size:.8em;text-align:center}
blockquote{margin:1.2em 0;padding:.2em 1em;border-left:3px solid var(--rule);color:var(--mut)}
pre,code{font:.85em/1.5 ui-monospace,Menlo,monospace;background:var(--code);border-radius:4px}
code{padding:.1em .3em}pre{padding:12px;overflow:auto}pre code{padding:0;background:none}
table{border-collapse:collapse;max-width:100%;display:block;overflow:auto;font-size:.85em}
td,th{border:1px solid var(--rule);padding:4px 8px}
hr{border:0;border-top:1px solid var(--rule);margin:2em 0}
.lead{margin:0 0 1.6em}
"""


class ReadingHandler:
    def _item(self, iid):
        with read_db() as db:
            row = db.execute("SELECT * FROM items WHERE id=? AND user=?", (iid or "", self.user)).fetchone()
        if not row:
            raise FileNotFoundError
        return dict(row)

    def get_reading(self):
        q = self.query()
        f, s = q.get("filter", "unread"), (q.get("q") or "").strip()
        where, args = ["i.user=?"], [self.user]
        if f == "unread":
            where.append("i.read_at IS NULL")
        elif f == "read":
            where.append("i.read_at IS NOT NULL")
        elif f == "starred":
            where.append("i.starred=1")
        with read_db() as db:
            if s:
                terms_ = [t for t in re.findall(r"[\wㄱ-힝]+", s)][:8]
                if not terms_:
                    rows = []
                else:
                    match = " ".join(f'"{t}"*' for t in terms_)
                    rows = db.execute("SELECT i.*, snippet(items_fts, 1, '[[', ']]', '…', 14) AS snip FROM items_fts JOIN items i ON i.n = items_fts.rowid "
                                      f"WHERE items_fts MATCH ? AND {' AND '.join(where)} ORDER BY rank LIMIT 100", [match] + args).fetchall()
            else:
                rows = db.execute(f"SELECT i.* FROM items i WHERE {' AND '.join(where)} ORDER BY i.added DESC LIMIT 500", args).fetchall()
            counts = dict(db.execute("SELECT 'unread', count(*) FROM items WHERE user=? AND read_at IS NULL UNION ALL "
                                     "SELECT 'starred', count(*) FROM items WHERE user=? AND starred=1 UNION ALL "
                                     "SELECT 'all', count(*) FROM items WHERE user=?", (self.user,) * 3).fetchall())
        items = [dict(r) for r in rows]
        for it in items:
            it.pop("n", None)
            it["saving"] = it["status"] == "saving" or it["id"] in READ_JOBS
        self.send_json({"items": items, "counts": counts})

    def post_reading(self):
        d = self.read_json()
        op = d.get("op")
        if op == "add":
            url = check_url(str(d.get("url") or ""))
            with read_db() as db:
                old = db.execute("SELECT id FROM items WHERE user=? AND url=?", (self.user, url)).fetchone()
                if old:
                    db.execute("UPDATE items SET read_at=NULL, added=? WHERE id=?", (time.time(), old[0]))
                    return self.send_json({"ok": True, "id": old[0], "existing": True})
                iid = secrets.token_hex(6)
                host = urllib.parse.urlparse(url).netloc.removeprefix("www.")
                db.execute("INSERT INTO items (id, user, url, title, site, added, status) VALUES (?,?,?,?,?,?, 'saving')",
                           (iid, self.user, url, str(d.get("title") or "")[:300] or url, host, time.time()))
            threading.Thread(target=save_article, args=(iid,), daemon=True, name="reading").start()
            log(self.user, self.ip, "reading-add", url)
            return self.send_json({"ok": True, "id": iid})
        it = self._item(d.get("id"))
        with read_db() as db:
            if op == "read":
                db.execute("UPDATE items SET read_at=? WHERE id=?", (time.time() if d.get("read", True) else None, it["id"]))
            elif op == "star":
                db.execute("UPDATE items SET starred=? WHERE id=?", (1 if d.get("star", True) else 0, it["id"]))
            elif op == "retry":
                db.execute("UPDATE items SET status='saving', error=NULL WHERE id=?", (it["id"],))
                threading.Thread(target=save_article, args=(it["id"],), daemon=True, name="reading").start()
            elif op == "delete":
                db.execute("DELETE FROM items_fts WHERE rowid=?", (it["n"],))
                db.execute("DELETE FROM items WHERE id=?", (it["id"],))
                shutil.rmtree(os.path.join(READ_DIR, it["id"]), ignore_errors=True)
            else:
                return self.err(400, "unknown op")
        self.send_json({"ok": True})

    def get_reading_item(self):
        it = self._item(self.query().get("id"))
        it.pop("n", None)
        self.send_json(it)

    def get_reading_view(self):
        """The article as its own page, for a sandboxed frame: no scripts can run in it (CSP)."""
        q = self.query()
        it = self._item(q.get("id"))
        try:
            with open(os.path.join(READ_DIR, it["id"], "article.html"), encoding="utf-8") as f:
                body = f.read()
        except OSError:
            body = f"<p>{html_escape(it.get('error') or 'This page is still being saved…')}</p>"
        # the article's own heading repeats the title shown above it
        m = re.match(r"\s*(?:<div>\s*)*<h[2-4][^>]*>(.*?)</h[2-4]>", body, re.S)
        if m and re.sub(r"\W+", "", re.sub(r"<[^>]+>", "", m.group(1))).lower() == re.sub(r"\W+", "", it["title"]).lower():
            body = body[:m.start(1)].rsplit("<h", 1)[0] + body[m.end():]
        aurl = f"/api/reading/asset?id={it['id']}&f="
        # the page's lead picture goes on top unless the article already shows it
        lead = ""
        if it.get("image") and f"asset:{it['image']}" not in body:
            lead = f'<img class="lead" src="{aurl}{html_escape(it["image"])}" alt="">'
        body = re.sub(r'src="asset:([\w.]+)"', lambda m: f'src="{aurl}{m.group(1)}"', body)
        theme = q.get("theme") if q.get("theme") in ("light", "dark", "sepia") else "light"
        size = max(14, min(28, int(q.get("size") or 19)))
        meta = " · ".join(html_escape(x) for x in (it["site"], it.get("author"), (it.get("published") or "")[:10]) if x)
        mins = max(1, round((it.get("words") or 0) / 220))
        page = (f'<!doctype html><html data-t="{theme}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                f'<meta name="referrer" content="no-referrer"><title>{html_escape(it["title"])}</title><style>{READER_CSS}</style></head>'
                f'<body class="{"sans" if q.get("font") == "sans" else ""}" style="--fs:{size}px"><article><h1>{html_escape(it["title"])}</h1>'
                f'<div class="meta">{meta}{" · " if meta else ""}{mins} min read · <a href="{html_escape(it["url"])}" target="_blank" rel="noopener noreferrer">original</a></div>'
                f'{lead}{body}</article></body></html>').encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; "
                                                    "base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(page)

    def get_reading_asset(self):
        q = self.query()
        it = self._item(q.get("id"))
        name = os.path.basename(q.get("f") or "")
        if name == "page.pdf":
            path, ctype = os.path.join(READ_DIR, it["id"], "page.pdf"), "application/pdf"
        elif re.fullmatch(r"(\d\d|lead)\.(jpg|png|gif|webp|avif)", name):
            path, ctype = os.path.join(READ_DIR, it["id"], name), mimetypes.guess_type(name)[0] or "image/jpeg"
        else:
            raise FileNotFoundError
        size = os.path.getsize(path)
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "private, max-age=604800")
        self.send_header("X-Content-Type-Options", "nosniff")
        if ctype == "application/pdf":
            fn = re.sub(r"[^\w\s.-]", "", it["title"])[:80].strip() or "page"
            self.send_header("Content-Disposition", f"inline; filename*=UTF-8''{urllib.parse.quote(fn)}.pdf")
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(path, "rb") as f:
            shutil.copyfileobj(f, self.wfile, 256 * 1024)


__all__ = [n for n in dir() if not n.startswith("__")]
