"""Background file library for nas-web: capture dates for the photo timeline, document text for
full-text search, and content hashes for the duplicate finder. One SQLite file, stdlib only
(Pillow is optional, for photo dates).

Rows are keyed by (share, path relative to the share root) and remember (size, mtime) so a file
is only re-read when it changes. A file that moved (same name, size and mtime, new folder) keeps
its rows, so moving folders around never re-reads anything."""

import hashlib
import html
import json
import os
import re
import sqlite3
import stat
import subprocess
import threading
import time
import zipfile
from datetime import datetime, timezone

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None

IMAGE_EXT = {"jpg", "jpeg", "png", "gif", "webp", "bmp", "tif", "tiff", "heic", "heif"}
VIDEO_EXT = {"mp4", "m4v", "mov", "mkv", "webm", "avi", "3gp", "mts", "m2ts"}
TEXT_EXT = {"txt", "md", "csv", "log", "json", "xml", "html", "htm", "rtf", "ini", "conf", "yaml", "yml"}
OOXML = {"docx": r"word/(document|header\d*|footer\d*)\.xml", "xlsx": r"xl/sharedStrings\.xml",
         "pptx": r"ppt/slides/slide\d+\.xml"}
ODF = {"odt", "ods", "odp"}
LEGACY = {"doc", "xls", "ppt", "pps", "ppsx"}        # through LibreOffice -> PDF (the viewer caches those)
DOC_EXT = set(OOXML) | ODF | LEGACY | TEXT_EXT | {"pdf", "hwp", "hwpx"}
MAX_TEXT = 2_000_000      # characters kept per document
MAX_DOC = 200 * 1024 ** 2  # bigger documents aren't read


def ext_of(name):
    return os.path.splitext(name)[1].lower().lstrip(".")


def kind_of(name):
    e = ext_of(name)
    return "image" if e in IMAGE_EXT else "video" if e in VIDEO_EXT else "doc" if e in DOC_EXT else None


def strip_tags(s):
    s = re.sub(r"<(br|/p|/tr|/h\d|/li|hr)[^>]*>", "\n", s, flags=re.I)
    s = re.sub(r"</t[dh]>", "\t", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(s)


def xml_text(data):
    s = data.decode("utf-8", "replace")
    s = re.sub(r"</(w:p|a:p|text:p|text:h)>", "\n", s)
    s = re.sub(r"<(w:tab|text:tab)/>", "\t", s)
    return html.unescape(re.sub(r"<[^>]+>", "", s))


def parse_when(s):
    """EXIF 'YYYY:MM:DD HH:MM:SS' or ISO 8601 -> epoch seconds (naive times are local)."""
    if not s:
        return None
    s = str(s).strip().replace("\0", "")
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S.%f",
                "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            d = datetime.strptime(s.replace("Z", "+0000"), fmt)
            t = d.timestamp()
            return t if 315532800 < t < time.time() + 86400 * 2 else None   # 1980 .. now: ignore 0000:00:00 etc.
        except ValueError:
            continue
    return None


def capture_time(full):
    """(when a photo or video was taken, where that came from: 'exif' / 'video'), or (None, 'mtime')."""
    kind = kind_of(full)
    try:
        if kind == "image" and Image is not None and ext_of(full) not in ("heic", "heif"):
            with Image.open(full) as im:
                ex = im.getexif()
                t = parse_when(ex.get_ifd(0x8769).get(36867)) or parse_when(ex.get(306))
                if t:
                    return t, "exif"
        elif kind == "video":
            p = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_entries",
                                "format_tags:stream_tags", full], capture_output=True, timeout=60)
            info = json.loads(p.stdout or b"{}")
            tags = dict((info.get("format") or {}).get("tags") or {})
            for s in info.get("streams") or []:
                for k, v in (s.get("tags") or {}).items():
                    tags.setdefault(k, v)
            low = {k.lower(): v for k, v in tags.items()}
            # Apple's tag carries the local offset; creation_time is UTC
            t = parse_when(low.get("com.apple.quicktime.creationdate")) or parse_when(low.get("creation_time"))
            if t:
                return t, "video"
    except Exception:  # noqa  unreadable files just fall back to the file date
        pass
    return None, "mtime"


class Library:
    def __init__(self, db_path, roots, docs=None, skip=None):
        """roots(): {share id: root folder} to index now. skip: {share id: {top-level folder names to leave out}}
        (the USB backup copies: they're meant to be duplicates of the NAS)."""
        self.roots, self.docs, self.skip = roots, docs, skip or {}
        self.db = sqlite3.connect(db_path, check_same_thread=False, timeout=30)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.lock = threading.RLock()
        with self.lock:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS media (share TEXT, path TEXT, size INT, mtime REAL, kind TEXT,
                    taken REAL, src TEXT, PRIMARY KEY (share, path));
                CREATE TABLE IF NOT EXISTS docmeta (share TEXT, path TEXT, size INT, mtime REAL, status TEXT,
                    PRIMARY KEY (share, path));
                CREATE VIRTUAL TABLE IF NOT EXISTS doctext USING fts5(share UNINDEXED, path UNINDEXED, body,
                    tokenize='trigram');
                CREATE TABLE IF NOT EXISTS hashes (share TEXT, path TEXT, size INT, mtime REAL, quick TEXT,
                    full TEXT, PRIMARY KEY (share, path));
                CREATE INDEX IF NOT EXISTS media_taken ON media (share, taken);
            """)
        self.wake = threading.Event()
        self.state = {"running": False, "phase": None, "done": 0, "todo": 0, "last": None, "error": None}
        self.dupes = {}      # share -> {"running", "progress", "groups", "t", "error"}

    # ------------------------------------------------------------------ indexing
    def run(self):
        try:
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 15)  # this thread only
        except (OSError, AttributeError):
            pass
        time.sleep(40)
        while True:
            try:
                self.index_all()
            except Exception as e:  # noqa
                self.state["error"] = f"{type(e).__name__}: {e}"
                print(f"[nas-web] library: {e}", flush=True)
            self.wake.wait(1800)
            self.wake.clear()
            time.sleep(15)   # let a burst of uploads / moves finish first

    def walk(self, root, share=None):
        """{rel path: (size, mtime)} for every file, without the trash, hidden folders or upload parts."""
        out = {}
        skip = self.skip.get(share, ())
        for dp, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith(".") and not (dp == root and d in skip)]
            for n in files:
                if n.startswith(".") or n.endswith(".part"):
                    continue
                full = os.path.join(dp, n)
                try:
                    st = os.lstat(full)
                except OSError:
                    continue
                if stat.S_ISREG(st.st_mode):
                    out[os.path.relpath(full, root)] = (st.st_size, st.st_mtime)
        return out

    def _sync_table(self, table, share, files, want):
        """Drop rows of gone files (re-using them for moved files); return the rel paths to (re)read."""
        with self.lock:
            rows = {p: (s, m) for p, s, m in self.db.execute(f"SELECT path, size, mtime FROM {table} WHERE share=?", (share,))}
        gone = {p: sm for p, sm in rows.items() if p not in files}
        moved_from = {}
        for p, sm in gone.items():
            moved_from.setdefault((os.path.basename(p),) + sm, p)
        todo = []
        with self.lock:
            for p, (size, mtime) in files.items():
                if not want(p):
                    continue
                old = rows.get(p)
                if old and old[0] == size and abs(old[1] - mtime) < 1:
                    continue
                src = None if old else moved_from.pop((os.path.basename(p), size, mtime), None)
                if src:
                    self.db.execute(f"UPDATE {table} SET path=? WHERE share=? AND path=?", (p, share, src))
                    if table == "docmeta":
                        self.db.execute("UPDATE doctext SET path=? WHERE share=? AND path=?", (p, share, src))
                    gone.pop(src, None)
                else:
                    todo.append(p)
            for p in gone:
                self.db.execute(f"DELETE FROM {table} WHERE share=? AND path=?", (share, p))
                if table == "docmeta":
                    self.db.execute("DELETE FROM doctext WHERE share=? AND path=?", (share, p))
            self.db.commit()
        return todo

    def index_all(self):
        self.state.update(running=True, error=None, done=0, todo=0)
        try:
            for share, root in self.roots().items():
                files = self.walk(root, share)
                # a drive unplugged during the walk looks empty: don't take that as
                # "everything was deleted" and throw away its whole index
                if share not in self.roots() or not os.path.isdir(root):
                    continue
                media = self._sync_table("media", share, files, lambda p: kind_of(p) in ("image", "video"))
                docs = self._sync_table("docmeta", share, files,
                                        lambda p: kind_of(p) == "doc" and files[p][0] <= MAX_DOC)
                self.state["todo"] += len(media) + len(docs)
                self.state["phase"] = "photos"
                for p in media:
                    self.index_media(share, root, p, *files[p])
                    self.state["done"] += 1
                self.state["phase"] = "documents"
                for p in docs:
                    self.index_doc(share, root, p, *files[p])
                    self.state["done"] += 1
                with self.lock:   # hashes of files that are gone
                    have = {p for (p,) in self.db.execute("SELECT path FROM hashes WHERE share=?", (share,))}
                    for p in have - files.keys():
                        self.db.execute("DELETE FROM hashes WHERE share=? AND path=?", (share, p))
                    self.db.commit()
            self.state["last"] = time.time()
        finally:
            self.state.update(running=False, phase=None)

    def index_media(self, share, root, rel, size, mtime):
        taken, src = capture_time(os.path.join(root, rel))
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO media VALUES (?,?,?,?,?,?,?)",
                            (share, rel, size, mtime, kind_of(rel), taken or mtime, src))
            self.db.commit()

    def doc_text(self, full):
        e = ext_of(full)
        if e in TEXT_EXT:
            with open(full, "rb") as f:
                raw = f.read(MAX_TEXT * 2)
            for enc in ("utf-8", "cp949", "latin-1"):
                try:
                    t = raw.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            return strip_tags(t) if e in ("html", "htm", "xml") else re.sub(r"\\[a-z]+-?\d* ?|[{}]", " ", t) if e == "rtf" else t
        if e in OOXML or e in ODF:
            parts = []
            with zipfile.ZipFile(full) as z:
                names = ["content.xml"] if e in ODF else sorted(
                    (n for n in z.namelist() if re.fullmatch(OOXML[e], n)),
                    key=lambda n: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", n)])
                for n in names:
                    if z.getinfo(n).file_size < 100 * 1024 ** 2:
                        parts.append(xml_text(z.read(n)))
            return "\n".join(parts)
        if e in ("hwp", "hwpx"):
            if self.docs is None:
                return ""
            info = self.docs.info(full)
            if "html" in info:
                return strip_tags(info["html"])
            pdf = self.docs.pdf_for(full)   # HWP 3 goes through LibreOffice
        elif e == "pdf":
            pdf = full
        else:   # legacy Office
            if self.docs is None:
                return ""
            pdf = self.docs.pdf_for(full)
        p = subprocess.run(["pdftotext", "-q", "-l", "500", "-enc", "UTF-8", pdf, "-"], capture_output=True, timeout=300)
        return p.stdout.decode("utf-8", "replace")

    def index_doc(self, share, root, rel, size, mtime):
        full = os.path.join(root, rel)
        try:
            body, status = self.doc_text(full), "ok"
        except Exception as e:  # noqa
            body, status = "", f"error: {type(e).__name__}"
        body = re.sub(r"[ \t\u00a0]+", " ", re.sub(r"\n\s*\n+", "\n", body or "")).strip()[:MAX_TEXT]
        with self.lock:
            self.db.execute("DELETE FROM doctext WHERE share=? AND path=?", (share, rel))
            if body:
                self.db.execute("INSERT INTO doctext (share, path, body) VALUES (?,?,?)", (share, rel, body))
            self.db.execute("INSERT OR REPLACE INTO docmeta VALUES (?,?,?,?,?)",
                            (share, rel, size, mtime, status if body or status != "ok" else "empty"))
            self.db.commit()

    # ------------------------------------------------------------------ queries
    def summary(self):
        with self.lock:
            m = dict(self.db.execute("SELECT kind, COUNT(*) FROM media GROUP BY kind").fetchall())
            d = self.db.execute("SELECT COUNT(*), SUM(status='ok') FROM docmeta").fetchone()
        return {**self.state, "images": m.get("image", 0), "videos": m.get("video", 0),
                "docs": d[0] or 0, "docs_with_text": d[1] or 0}

    def timeline(self, share, base=""):
        q = "SELECT path, kind, taken, size, src FROM media WHERE share=?"
        args = [share]
        if base:
            q += " AND (path LIKE ? ESCAPE '\\')"
            args.append(base.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "/%")
        with self.lock:
            rows = self.db.execute(q + " ORDER BY taken DESC LIMIT 20000", args).fetchall()
        return [{"path": p, "kind": k, "taken": t, "size": s, "exif": src != "mtime"} for p, k, t, s, src in rows]

    def search_text(self, share, term, base="", limit=100):
        term = term.strip()
        if not term:
            return []
        like = base.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "/%" if base else "%"
        words = term.split()
        longw, short = [w for w in words if len(w) >= 3], [w for w in words if len(w) < 3]
        with self.lock:
            if longw:   # trigram index for words of 3+ characters; shorter ones are checked on the matches
                fts = " AND ".join('"' + w.replace('"', '""') + '"' for w in longw)
                rows = self.db.execute(
                    "SELECT path, snippet(doctext, 2, char(1), char(2), '…', 24), body FROM doctext "
                    "WHERE doctext MATCH ? AND share=? AND path LIKE ? ESCAPE '\\' ORDER BY rank LIMIT ?",
                    (fts, share, like, limit * 3)).fetchall()
                if short:
                    rows = [r for r in rows if all(w.lower() in r[2].lower() for w in short)]
                return [(p, s) for p, s, _ in rows[:limit]]
            rows = self.db.execute(
                "SELECT path, body FROM doctext WHERE share=? AND path LIKE ? ESCAPE '\\' AND instr(lower(body), lower(?)) > 0 LIMIT ?",
                (share, like, term, limit)).fetchall()
        out = []
        for p, body in rows:
            i = body.lower().find(term.lower())
            a, b = max(0, i - 60), i + len(term) + 60
            out.append((p, ("…" if a else "") + body[a:i] + "\x01" + body[i:i + len(term)] + "\x02" + body[i + len(term):b] + ("…" if b < len(body) else "")))
        return out

    # ------------------------------------------------------------------ duplicates
    def _hash(self, full, size, quick):
        h = hashlib.sha256()
        with open(full, "rb") as f:
            if quick:   # first and last MB + the size: tells most different files apart without reading them
                h.update(str(size).encode())
                h.update(f.read(1 << 20))
                if size > 2 << 20:
                    f.seek(-(1 << 20), 2)
                    h.update(f.read(1 << 20))
            else:
                while True:
                    b = f.read(4 << 20)
                    if not b:
                        break
                    h.update(b)
        return h.hexdigest()

    def find_dupes(self, share, root, min_size=1):
        st = self.dupes.setdefault(share, {})
        if st.get("running"):
            return False
        st.update(running=True, progress=0.0, error=None, phase="Listing files")

        def work():
            try:
                files = self.walk(root, share)
                by_size = {}
                for p, (size, mtime) in files.items():
                    if size >= min_size:
                        by_size.setdefault(size, []).append(p)
                cands = [ps for ps in by_size.values() if len(ps) > 1]
                with self.lock:
                    cache = {p: (s, m, q, f) for p, s, m, q, f in
                             self.db.execute("SELECT path, size, mtime, quick, full FROM hashes WHERE share=?", (share,))}
                total = sum(files[p][0] for ps in cands for p in ps) or 1
                done = 0

                def get(p, which):
                    size, mtime = files[p]
                    c = cache.get(p)
                    if not c or c[0] != size or abs(c[1] - mtime) >= 1:
                        c = (size, mtime, None, None)
                    val = c[2] if which == "quick" else c[3]
                    if val is None:
                        val = self._hash(os.path.join(root, p), size, which == "quick")
                        c = (size, mtime, val, c[3]) if which == "quick" else (size, mtime, c[2], val)
                        cache[p] = c
                        with self.lock:
                            self.db.execute("INSERT OR REPLACE INTO hashes VALUES (?,?,?,?,?,?)", (share, p, *c))
                    return val

                groups = []
                st["phase"] = "Comparing files"
                for ps in cands:
                    quick = {}
                    for p in ps:
                        try:
                            quick.setdefault(get(p, "quick"), []).append(p)
                        except OSError:
                            pass
                    for qs in quick.values():
                        if len(qs) < 2:
                            continue
                        full = {}
                        for p in qs:
                            try:
                                full.setdefault(get(p, "full") if files[p][0] > 2 << 20 else get(p, "quick"), []).append(p)
                            except OSError:
                                pass
                        for fs in full.values():
                            if len(fs) > 1:
                                size = files[fs[0]][0]
                                items = sorted(({"path": p, "mtime": files[p][1]} for p in fs), key=lambda x: (x["mtime"], len(x["path"])))
                                groups.append({"size": size, "wasted": size * (len(fs) - 1), "items": items})
                    done += sum(files[p][0] for p in ps)
                    st["progress"] = done / total
                    with self.lock:
                        self.db.commit()
                groups.sort(key=lambda g: -g["wasted"])
                st.update(groups=groups, t=time.time(), files=len(files))
            except Exception as e:  # noqa
                st["error"] = f"{type(e).__name__}: {e}"
            finally:
                with self.lock:
                    self.db.commit()
                st.update(running=False, progress=1.0, phase=None)

        threading.Thread(target=work, daemon=True, name="dupes").start()
        return True
