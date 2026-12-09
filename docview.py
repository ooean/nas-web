"""In-browser document viewing.

* HWP 5 (한글) files are read here with the standard library only (OLE compound file +
  zlib record streams) and turned into simple HTML: paragraphs, tables and text boxes.
* HWPX files are zip + XML and get the same treatment.
* Word / Excel / PowerPoint / OpenDocument / RTF / old HWP 3 are converted to PDF by
  LibreOffice (one at a time, cached by name+size+mtime).
* PDF pages are rasterised by pdftoppm so they scroll on every browser (iPad Safari
  only shows the first page of a PDF inside an iframe).
"""
import hashlib
import html
import os
import re
import shutil
import struct
import subprocess
import tempfile
import threading
import time
import zipfile
import zlib
import xml.etree.ElementTree as ET

OFFICE_EXT = {"doc", "docx", "odt", "rtf", "xls", "xlsx", "ods", "ppt", "pptx", "odp", "pps", "ppsx"}
HWP_EXT = {"hwp", "hwpx"}
VIEW_EXT = OFFICE_EXT | HWP_EXT | {"pdf"}


class DocError(Exception):
    pass


# ------------------------------------------------------------------ OLE compound file
class Cfb:
    FREE, END = 0xFFFFFFFF, 0xFFFFFFFE

    def __init__(self, data):
        if data[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
            raise DocError("not an OLE file")
        self.d = data
        self.ss = 1 << struct.unpack_from("<H", data, 0x1E)[0]
        self.mss = 1 << struct.unpack_from("<H", data, 0x20)[0]
        (nfat, dir_start, _, self.cutoff, mfat_start, nmfat, difat_start, ndifat) = struct.unpack_from("<IIIIIIII", data, 0x2C)
        difat = list(struct.unpack_from("<109I", data, 0x4C))
        s, per = difat_start, self.ss // 4 - 1
        for _ in range(ndifat):
            if s >= self.END:
                break
            vals = struct.unpack_from(f"<{per + 1}I", self.sector(s))
            difat += vals[:per]
            s = vals[per]
        fat = []
        for s in difat[:nfat]:
            fat += struct.unpack_from(f"<{self.ss // 4}I", self.sector(s))
        self.fat = fat
        dirs = self.chain(dir_start, self.fat, self.sector)
        self.entries = []
        for i in range(0, len(dirs) - 127, 128):
            e = dirs[i:i + 128]
            nlen = struct.unpack_from("<H", e, 64)[0]
            name = e[:max(0, nlen - 2)].decode("utf-16-le", "replace")
            typ = e[66]
            left, right, child = struct.unpack_from("<III", e, 68)
            start, size = struct.unpack_from("<II", e, 116)
            self.entries.append((name, typ, left, right, child, start, size))
        root = self.entries[0]
        self.ministream = self.chain(root[5], self.fat, self.sector)[:root[6]]
        self.minifat = []
        if nmfat:
            mf = self.chain(mfat_start, self.fat, self.sector)
            self.minifat = list(struct.unpack_from(f"<{len(mf) // 4}I", mf))

    def sector(self, n):
        o = (n + 1) * self.ss
        return self.d[o:o + self.ss]

    def minisector(self, n):
        return self.ministream[n * self.mss:(n + 1) * self.mss]

    @staticmethod
    def chain(start, table, read):
        out, seen = [], set()
        while start < Cfb.END and start < len(table) and start not in seen:
            seen.add(start)
            out.append(read(start))
            start = table[start]
        return b"".join(out)

    def children(self, idx):
        out, stack = {}, [self.entries[idx][4]]
        while stack:
            i = stack.pop()
            if i >= len(self.entries):
                continue
            e = self.entries[i]
            out[e[0]] = i
            stack += [e[2], e[3]]
        return out

    def find(self, path):
        idx = 0
        for part in path.split("/"):
            idx = self.children(idx).get(part)
            if idx is None:
                return None
        return idx

    def read(self, path):
        idx = self.find(path)
        if idx is None:
            return None
        _, typ, _, _, _, start, size = self.entries[idx]
        if size < self.cutoff:
            return self.chain(start, self.minifat, self.minisector)[:size]
        return self.chain(start, self.fat, self.sector)[:size]

    def list(self, path):
        idx = self.find(path)
        return [] if idx is None else list(self.children(idx))


# ------------------------------------------------------------------ HWP 5
PARA_HEADER, PARA_TEXT, CTRL_HEADER, LIST_HEADER = 66, 67, 71, 72
EXT_CTRL = {1, 2, 3, 11, 12, 14, 15, 16, 17, 18, 21, 22, 23}
CHAR_CTRL = {0, 10, 13, 24, 25, 26, 27, 28, 29, 30, 31}
CTRL_MARK = "\ufffe"
SHAPE_PICTURE = 85
IMG_EXT = {"png", "jpg", "jpeg", "gif", "bmp", "webp"}
GAP = '<p class="gap"></p>'


def descendants(rec):
    for k in rec.kids:
        yield k
        yield from descendants(k)


class Rec:
    __slots__ = ("tag", "level", "data", "kids")

    def __init__(self, tag, level, data):
        self.tag, self.level, self.data, self.kids = tag, level, data, []


def hwp_records(buf):
    root, stack, i = Rec(-1, -1, b""), [], 0
    while i + 4 <= len(buf):
        h = struct.unpack_from("<I", buf, i)[0]
        i += 4
        tag, level, size = h & 0x3FF, (h >> 10) & 0x3FF, h >> 20
        if size == 0xFFF:
            size = struct.unpack_from("<I", buf, i)[0]
            i += 4
        r = Rec(tag, level, buf[i:i + size])
        i += size
        while stack and stack[-1].level >= level:
            stack.pop()
        (stack[-1] if stack else root).kids.append(r)
        stack.append(r)
    return root


def para_text(data):
    out, i, n = [], 0, len(data) // 2
    units = struct.unpack_from(f"<{n}H", data)
    while i < n:
        c = units[i]
        if c >= 32:
            out.append(chr(c))
            i += 1
        elif c in CHAR_CTRL:
            if c == 10:
                out.append("\n")
            elif c == 24 or c == 30:
                out.append("-" if c == 24 else " ")
            elif c == 31:
                out.append(" ")
            i += 1
        else:
            if c == 9:
                out.append("\t")
            elif c in EXT_CTRL:
                out.append(CTRL_MARK)
            i += 8
    s = "".join(out)
    try:  # surrogate pairs
        s = s.encode("utf-16", "surrogatepass").decode("utf-16")
    except UnicodeError:
        pass
    return s


def ctrl_id(rec):
    return rec.data[:4][::-1].decode("latin-1") if len(rec.data) >= 4 else ""


def paras_in(rec):
    for k in rec.kids:
        if k.tag == PARA_HEADER:
            yield k
        else:
            yield from paras_in(k)


def esc_text(s):
    s = s.strip("\r")
    return html.escape(s).replace("\t", "&emsp;").replace("\n", "<br>")


def render_para(p, out, ctx):
    text = "".join(para_text(k.data) for k in p.kids if k.tag == PARA_TEXT)
    ctrls = [k for k in p.kids if k.tag == CTRL_HEADER]
    parts = text.split(CTRL_MARK)
    buf = parts[0]
    blocks = []
    for j, rest in enumerate(parts[1:]):
        c = ctrls[j] if j < len(ctrls) else None
        cid = ctrl_id(c) if c else ""
        if cid == "tbl ":
            blocks.append(("p", buf)); buf = ""
            blocks.append(("tbl", c))
        elif cid == "gso ":
            blocks.append(("p", buf)); buf = ""
            blocks.append(("box", c))
        buf += rest
    blocks.append(("p", buf))
    wrote = False
    for kind, v in blocks:
        if kind == "p":
            if v.strip():
                out.append(f"<p>{esc_text(v)}</p>")
                wrote = True
        elif kind == "tbl":
            render_table(v, out, ctx); wrote = True
        else:
            inner = []
            for q in paras_in(v):
                render_para(q, inner, ctx)
            inner = [x for x in inner if x != GAP]
            pics = [r for r in descendants(v) if r.tag == SHAPE_PICTURE and len(r.data) >= 73]
            for r in pics:
                name = ctx["bins"].get(struct.unpack_from("<H", r.data, 71)[0])
                if name and name.rsplit(".", 1)[-1].lower() in IMG_EXT:
                    out.append(f'<img data-bin="{html.escape(name)}" alt="">')
                    wrote = True
            if inner:
                out.append('<div class="box">' + "".join(inner) + "</div>")
                wrote = True
            elif not pics:
                out.append('<div class="obj">Embedded object — open the file in Hangul to see it</div>')
                wrote = True
    if not wrote:
        out.append(GAP)


def render_table(c, out, ctx):
    cells, cur = [], None
    for k in c.kids:
        if k.tag == LIST_HEADER:
            d = k.data
            col, row, cs, rs = struct.unpack_from("<4H", d, 8) if len(d) >= 16 else (0, len(cells), 1, 1)
            cur = {"row": row, "col": col, "cs": max(cs, 1), "rs": max(rs, 1), "paras": [q for q in k.kids if q.tag == PARA_HEADER]}
            cells.append(cur)
        elif k.tag == PARA_HEADER and cur is not None:
            cur["paras"].append(k)
    if not cells:
        return
    rows = {}
    for cell in cells:
        rows.setdefault(cell["row"], []).append(cell)
    out.append("<table>")
    for r in sorted(rows):
        out.append("<tr>")
        for cell in sorted(rows[r], key=lambda x: x["col"]):
            inner = []
            for q in cell["paras"]:
                render_para(q, inner, ctx)
            span = (f' colspan="{cell["cs"]}"' if cell["cs"] > 1 else "") + (f' rowspan="{cell["rs"]}"' if cell["rs"] > 1 else "")
            out.append(f"<td{span}>" + "".join(x for x in inner if x != GAP) + "</td>")
        out.append("</tr>")
    out.append("</table>")


def hwp5_html(path):
    with open(path, "rb") as f:
        data = f.read()
    if data.startswith(b"HWP Document File V3"):
        raise DocError("hwp3")
    ole = Cfb(data)
    hdr = ole.read("FileHeader") or b""
    if not hdr.startswith(b"HWP Document File"):
        raise DocError("not a HWP file")
    props = struct.unpack_from("<I", hdr, 36)[0]
    compressed, locked, dist = props & 1, props & 2, props & 4
    out = []
    ctx = {"bins": {}}
    for n in ole.list("BinData"):
        m = re.match(r"BIN([0-9A-Fa-f]{4})\.", n)
        if m:
            ctx["bins"][int(m[1], 16)] = n
    if not (locked or dist):
        names = sorted((n for n in ole.list("BodyText") if n.startswith("Section")), key=lambda n: int(n[7:] or 0))
        for n in names:
            raw = ole.read("BodyText/" + n) or b""
            if compressed:
                raw = zlib.decompress(raw, -15)
            for p in hwp_records(raw).kids:
                if p.tag == PARA_HEADER:
                    render_para(p, out, ctx)
            out.append('<hr class="section">')
        if out:
            out.pop()
    if not any(x.startswith(("<p>", "<table", "<div")) for x in out):
        prv = ole.read("PrvText")
        if not prv:
            raise DocError("this document is locked")
        note = '<p class="note">Only the preview text could be read (the document is password-protected or distribution-only).</p>' if (locked or dist) else ""
        out = [note] + [f"<p>{esc_text(l)}</p>" if l.strip() else GAP for l in prv.decode("utf-16-le", "replace").split("\r\n")]
    return "".join(out)


# ------------------------------------------------------------------ HWPX
def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _hwpx_para(p, out):
    buf = []

    def flush():
        s = "".join(buf)
        buf.clear()
        if s.strip():
            out.append(f"<p>{esc_text(s)}</p>")
            return True
        return False

    wrote = False

    def walk(el):
        nonlocal wrote
        for ch in el:
            t = _local(ch.tag)
            if t == "t":
                buf.append(ch.text or "")
                for g in ch:
                    gt = _local(g.tag)
                    buf.append("\t" if gt == "tab" else "\n" if gt == "lineBreak" else "")
                    buf.append(g.tail or "")
            elif t == "tbl":
                wrote = flush() or wrote
                _hwpx_table(ch, out)
                wrote = True
            elif t == "img" and ch.get("binaryItemIDRef"):
                wrote = flush() or wrote
                out.append(f'<img data-bin="{html.escape(ch.get("binaryItemIDRef"))}" alt="">')
                wrote = True
            elif t == "lineBreak":
                buf.append("\n")
            elif t == "tab":
                buf.append("\t")
            elif t == "p":
                wrote = flush() or wrote
                _hwpx_para(ch, out)
            elif t in ("header", "footer", "footNote", "endNote", "secPr", "ctrl"):
                continue
            else:
                walk(ch)
    walk(p)
    wrote = flush() or wrote
    if not wrote:
        out.append(GAP)


def _hwpx_table(tbl, out):
    out.append("<table>")
    for tr in tbl:
        if _local(tr.tag) != "tr":
            continue
        out.append("<tr>")
        for tc in tr:
            if _local(tc.tag) != "tc":
                continue
            cs = rs = 1
            inner = []
            for ch in tc:
                t = _local(ch.tag)
                if t == "cellSpan":
                    cs, rs = int(ch.get("colSpan", 1)), int(ch.get("rowSpan", 1))
                elif t == "subList":
                    for p in ch:
                        if _local(p.tag) == "p":
                            _hwpx_para(p, inner)
            span = (f' colspan="{cs}"' if cs > 1 else "") + (f' rowspan="{rs}"' if rs > 1 else "")
            out.append(f"<td{span}>" + "".join(x for x in inner if x != GAP) + "</td>")
        out.append("</tr>")
    out.append("</table>")


def hwpx_html(path):
    out = []
    with zipfile.ZipFile(path) as z:
        secs = sorted((n for n in z.namelist() if re.match(r"Contents/section\d+\.xml$", n)), key=lambda n: int(re.findall(r"\d+", n)[-1]))
        if not secs:
            raise DocError("not a HWPX file")
        for n in secs:
            if z.getinfo(n).file_size > 200 * 1024 * 1024:
                raise DocError("document too large")
            root = ET.fromstring(z.read(n))
            for p in root:
                if _local(p.tag) == "p":
                    _hwpx_para(p, out)
            out.append('<hr class="section">')
    if out:
        out.pop()
    return "".join(out)


# ------------------------------------------------------------------ conversions + cache
class Docs:
    def __init__(self, cache_dir):
        self.dir = cache_dir
        os.makedirs(self.dir, exist_ok=True)
        self.lo_lock = threading.Lock()
        self.render_sem = threading.Semaphore(2)
        self.key_locks = {}
        self.klock = threading.Lock()

    def key(self, full):
        st = os.stat(full)
        return hashlib.sha1(f"{os.path.basename(full)}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:20]

    def _lock_for(self, key):
        with self.klock:
            return self.key_locks.setdefault(key, threading.Lock())

    def info(self, full):
        """{'html': ...} for HWP/HWPX, {'pages': [[w, h], ...]} for everything shown as pages."""
        ext = os.path.splitext(full)[1].lower().lstrip(".")
        if ext not in VIEW_EXT:
            raise DocError("no viewer for this file type")
        if ext in HWP_EXT:
            key = self.key(full)
            cached = os.path.join(self.dir, key + ".html")
            if os.path.exists(cached):
                with open(cached, encoding="utf-8") as f:
                    return {"html": f.read()}
            try:
                body = hwpx_html(full) if ext == "hwpx" or zipfile.is_zipfile(full) else hwp5_html(full)
            except DocError as e:
                if str(e) != "hwp3":
                    raise
                body = None  # HWP 3: LibreOffice can read these
            except (struct.error, zlib.error, ET.ParseError, zipfile.BadZipFile, IndexError, ValueError) as e:
                raise DocError(f"couldn't read this document ({type(e).__name__})")
            if body is not None:
                tmp = cached + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    f.write(body)
                os.replace(tmp, cached)
                return {"html": body}
        return {"pages": self.page_sizes(self.pdf_for(full))}

    def pdf_for(self, full):
        if full.lower().endswith(".pdf"):
            return full
        key = self.key(full)
        out = os.path.join(self.dir, key + ".pdf")
        with self._lock_for(key):
            if os.path.exists(out):
                return out
            with self.lo_lock, tempfile.TemporaryDirectory(dir=self.dir) as tmp:
                src = os.path.join(tmp, "doc" + os.path.splitext(full)[1].lower())
                try:
                    os.link(full, src)
                except OSError:
                    shutil.copyfile(full, src)
                profile = "file://" + os.path.join(self.dir, "lo-profile")
                try:
                    subprocess.run(["soffice", f"-env:UserInstallation={profile}", "--headless", "--norestore", "--nologo",
                                    "--convert-to", "pdf", "--outdir", tmp, src],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=240, check=False)
                except subprocess.TimeoutExpired:
                    raise DocError("the conversion took too long")
                res = os.path.join(tmp, "doc.pdf")
                if not os.path.exists(res):
                    raise DocError("LibreOffice couldn't open this file")
                os.replace(res, out)
            self.prune()
            return out

    def page_sizes(self, pdf):
        r = subprocess.run(["pdfinfo", "-f", "1", "-l", "100000", pdf], capture_output=True, text=True, timeout=60)
        sizes = [[float(m[1]), float(m[2])] for m in re.finditer(r"^Page\s+\d+\s+size:\s+([\d.]+)\s+x\s+([\d.]+)", r.stdout, re.M)]
        rot = [int(m[1]) % 180 for m in re.finditer(r"^Page\s+\d+\s+rot:\s+(\d+)", r.stdout, re.M)]
        sizes = [[h, w] if i < len(rot) and rot[i] == 90 else [w, h] for i, (w, h) in enumerate(sizes)]
        if not sizes:
            if r.returncode:
                raise DocError("couldn't read this PDF" + (" (it's password-protected)" if "ncrypt" in r.stderr or "assword" in r.stderr else ""))
            raise DocError("this PDF has no pages")
        return sizes

    def page_image(self, full, page, width):
        pdf = self.pdf_for(full)
        key = self.key(full)
        out = os.path.join(self.dir, f"{key}-p{page}-{width}.jpg")
        if os.path.exists(out):
            return out
        with self.render_sem:
            if os.path.exists(out):
                return out
            prefix = out[:-4] + ".tmp"
            subprocess.run(["pdftoppm", "-f", str(page), "-l", str(page), "-scale-to-x", str(width), "-scale-to-y", "-1",
                            "-jpeg", "-jpegopt", "quality=82", "-aa", "yes", "-aaVector", "yes", "-singlefile", pdf, prefix],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120, check=False)
            if not os.path.exists(prefix + ".jpg"):
                raise DocError("couldn't draw this page")
            os.replace(prefix + ".jpg", out)
        return out

    def prune(self, max_bytes=2 * 1024 ** 3, max_age=60 * 86400):
        files = []
        for n in os.listdir(self.dir):
            p = os.path.join(self.dir, n)
            if os.path.isfile(p):
                st = os.stat(p)
                files.append((st.st_atime, st.st_size, p))
        files.sort()
        total, now = sum(f[1] for f in files), time.time()
        for at, size, p in files:
            if total > max_bytes or now - at > max_age:
                try:
                    os.remove(p)
                    total -= size
                except OSError:
                    pass


def embedded_image(path, name):
    """Bytes of a picture stored inside a HWP/HWPX file (name from data-bin)."""
    if not re.fullmatch(r"[\w.-]{1,64}", name):
        raise DocError("bad name")
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            cands = [n for n in z.namelist() if n.startswith("BinData/") and os.path.splitext(n[8:])[0] == name]
            if not cands or cands[0].rsplit(".", 1)[-1].lower() not in IMG_EXT:
                raise DocError("no such picture")
            return cands[0].rsplit(".", 1)[-1].lower(), z.read(cands[0])
    if name.rsplit(".", 1)[-1].lower() not in IMG_EXT:
        raise DocError("no such picture")
    with open(path, "rb") as f:
        ole = Cfb(f.read())
    raw = ole.read("BinData/" + name)
    if raw is None:
        raise DocError("no such picture")
    try:
        raw = zlib.decompress(raw, -15)
    except zlib.error:
        pass
    return name.rsplit(".", 1)[-1].lower(), raw
