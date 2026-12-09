"""File operations: moves between drives, the Trash, storage breakdown, thumbnails, share links,
the background indexes (streams, documents, library), upload parts and folder size limits."""
from core import *  # noqa: F401,F403
from system import *  # noqa: F401,F403


# ---------------------------------------------------------------- moves between drives
# A move inside one drive is a rename. Between drives it's copy + check + delete, which can
# take minutes, so it runs here in the background (one at a time) and the page polls it.
# Each item is copied into a hidden ".upload-move-*.part" next to its destination, renamed
# into place once complete, and only then is the original removed: a crash or cancel
# never leaves a half item visible or loses the source.
TRANSFERS = {}          # id -> job
TRANSFER_LOCK = threading.Lock()   # one copy at a time; the others wait their turn
TRANSFER_SEQ = [0]


class TransferCancelled(Exception):
    pass


def transfer_public(j):
    return {k: j[k] for k in ("id", "user", "src_share", "dst_share", "dest", "names", "status", "error",
                              "total", "done", "files", "files_done", "current", "started", "finished", "moved", "left")}


def _copy_file(job, src, dst):
    st = os.lstat(src)
    if stat.S_ISLNK(st.st_mode):
        try:
            os.symlink(os.readlink(src), dst)
            job["copied"][src] = (st.st_size, st.st_mtime_ns)
            job["item_bytes"] += os.lstat(dst).st_size
        except OSError:
            pass
        return
    job["current"] = os.path.basename(src)
    with open(src, "rb") as fi, open(dst, "wb") as fo:
        while True:
            if job["cancel"]:
                raise TransferCancelled
            buf = fi.read(CHUNK * 4)
            if not buf:
                break
            fo.write(buf)
            job["done"] += len(buf)
        fo.flush()
        os.fsync(fo.fileno())
    if os.path.getsize(dst) != st.st_size:
        raise OSError(f"“{os.path.basename(src)}” didn't copy completely")
    try:
        os.utime(dst, ns=(st.st_atime_ns, st.st_mtime_ns))   # keep the real dates
    except OSError:
        pass
    # what was copied, as it was when copying started: only exactly these get removed later
    job["copied"][src] = (st.st_size, st.st_mtime_ns)
    job["item_bytes"] += st.st_size
    job["files_done"] += 1


def _copy_tree(job, src, dst):
    if os.path.isdir(src) and not os.path.islink(src):
        os.mkdir(dst)
        for name in sorted(os.listdir(src)):
            _copy_file_or_tree(job, os.path.join(src, name), os.path.join(dst, name))
        try:
            st = os.stat(src)
            os.utime(dst, ns=(st.st_atime_ns, st.st_mtime_ns))
        except OSError:
            pass
    else:
        _copy_file(job, src, dst)


def _copy_file_or_tree(job, src, dst):
    PARTS[job["tmp"]] = time.time()   # keeps the hidden copy from being cleaned up while it grows
    _copy_tree(job, src, dst)


def _remove_copied(job, full):
    """Delete the originals that were copied, and nothing else: a file added to (or changed in)
    the folder while it was being copied isn't in the copy, so it stays where it is.
    Returns how many were left behind."""
    copied, left = job["copied"], 0

    def drop(p):
        nonlocal left
        try:
            st = os.lstat(p)
        except FileNotFoundError:
            return
        if copied.get(p) == (st.st_size, st.st_mtime_ns):
            os.unlink(p)
        else:
            left += 1

    if os.path.isdir(full) and not os.path.islink(full):
        for dp, dns, fns in os.walk(full, topdown=False):
            for f in fns:
                drop(os.path.join(dp, f))
            for d in dns:
                p = os.path.join(dp, d)
                if os.path.islink(p):
                    drop(p)
                else:
                    try:
                        os.rmdir(p)   # only if empty now
                    except OSError:
                        pass
        try:
            os.rmdir(full)
        except OSError:
            pass
    else:
        drop(full)
    return left


def _track_tmp(tmp, on):
    """Remember (on disk) a hidden half-copy until it's gone, so a crash, a restart or a
    pulled card can't leave it behind forever; the cleanup loop removes it later."""
    with lock:
        if on:
            PARTS[tmp] = time.time()
        else:
            PARTS.pop(tmp, None)
        write_json_file(PARTS_FILE, PARTS)


def _drive_gone(job):
    for sid in (job["src_share"], job["dst_share"]):
        if not mounted(sid):
            return SHARES[sid]["name"]
    return None


def transfer_run(job):
    with TRANSFER_LOCK:
        if job["cancel"]:
            job.update(status="cancelled", finished=time.time())
            return
        job.update(status="running", started=time.time())
        src_root, dst_root = share_root(job["src_share"]), share_root(job["dst_share"])
        try:
            for full in job["paths"]:
                if not (mounted(job["src_share"]) and mounted(job["dst_share"])):
                    raise OSError("a drive was disconnected")
                target = os.path.join(job["dest_full"], os.path.basename(full))
                if os.path.lexists(target):
                    raise FileExistsError(f"“{os.path.basename(full)}” already exists there")
                tmp = os.path.join(job["dest_full"], f".upload-move-{secrets.token_hex(6)}.part")
                job["tmp"] = tmp
                job["item_bytes"] = 0
                _track_tmp(tmp, True)
                try:
                    _copy_file_or_tree(job, full, tmp)
                    # everything read was written (the source may have grown meanwhile; that's
                    # fine: what's new stays in the original place)
                    if tree_size(tmp)[0] != job["item_bytes"]:
                        raise OSError(f"“{os.path.basename(full)}” didn't copy completely")
                    if os.path.lexists(target):   # appeared while copying: never replace it
                        raise FileExistsError(f"“{os.path.basename(full)}” appeared there while copying; nothing was replaced")
                    os.rename(tmp, target)
                    # the copy must be on disk before the original goes: the two drives save
                    # separately, so after a power cut the delete could otherwise "win"
                    os.sync()
                except BaseException:
                    try:
                        rm_any(tmp)
                        _track_tmp(tmp, False)
                    except OSError:
                        pass   # drive gone: stays tracked, removed once it's back
                    raise
                finally:
                    job["tmp"] = None
                _track_tmp(tmp, False)
                # only now (the copy is complete, in place and saved), and only what was copied
                job["left"] += _remove_copied(job, full)
                job["moved"].append(os.path.basename(full))
                log(job["user"], job["ip"], "move",
                    f"{job['src_share']}:/{os.path.relpath(full, src_root)} → {job['dst_share']}:/{os.path.relpath(job['dest_full'], dst_root)}")
            job["status"] = "done"
        except TransferCancelled:
            job["status"] = "cancelled"
        except Exception as e:
            gone = _drive_gone(job)
            msg = (f"{gone} was disconnected" if gone else
                   str(e) if isinstance(e, ValueError) or (isinstance(e, OSError) and not e.filename and str(e)) else
                   f"{e.strerror or 'error'} ({os.path.basename(e.filename)})" if isinstance(e, OSError) and e.filename else "Move failed")
            job.update(status="error", error=msg)
            log(job["user"], job["ip"], "move-failed", f"{job['src_share']} → {job['dst_share']}: {e}")
        finally:
            job.update(finished=time.time(), current=None)
            for sh in (job["src_share"], job["dst_share"]):
                USAGE_CACHE.pop(sh, None)
            LIB.wake.set()
            STREAMS.wake.set()
        # finished jobs are kept a while so the page can show the result
        for jid, j in list(TRANSFERS.items()):
            if j.get("finished") and time.time() - j["finished"] > 3600:
                TRANSFERS.pop(jid, None)


# ---------------------------------------------------------------- trash
# Web deletes:   <share>/.trash/<id>/<name>   + <share>/.trash/<id>.json (original path, who, when)
# Samba deletes: <share>/.trash/samba/<original path>   (vfs_recycle with keeptree, see setup.sh)

def trash_put(share, root, full, user):
    td = os.path.join(root, TRASH)
    os.makedirs(td, exist_ok=True)
    tid = time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3)
    size, n = tree_size(full)
    isdir = os.path.isdir(full) and not os.path.islink(full)
    os.mkdir(os.path.join(td, tid))
    # the record goes first: an item moved in without one would be invisible in the Trash
    # (no way to restore it) and quietly purged later, if the Pi stopped between the two steps
    rec = os.path.join(td, tid + ".json")
    write_json_file(rec, {"name": os.path.basename(full), "path": os.path.relpath(full, root), "t": time.time(),
                          "user": user, "size": size, "files": n, "dir": isdir}, indent=None)
    try:
        os.rename(full, os.path.join(td, tid, os.path.basename(full)))
    except BaseException:
        for x in (rec, os.path.join(td, tid)):
            try:
                rm_any(x)
            except OSError:
                pass
        raise
    USAGE_CACHE.pop(share, None)


def trash_list(root, limit=5000):
    td = os.path.join(root, TRASH)
    items = []
    if not os.path.isdir(td):
        return items
    for fn in os.listdir(td):
        if not fn.endswith(".json"):
            continue
        tid = fn[:-5]
        info = read_json_file(os.path.join(td, fn), None)
        if not info or not os.path.lexists(os.path.join(td, tid, info.get("name", ""))):
            continue
        items.append({"id": "w/" + tid, "name": info["name"], "orig": info.get("path", info["name"]),
                      "t": info.get("t", 0), "user": info.get("user"), "size": info.get("size"),
                      "dir": info.get("dir", False), "via": "web"})
    sd = os.path.join(td, "samba")
    for dp, _, fs in os.walk(sd):
        for f in fs:
            fp = os.path.join(dp, f)
            try:
                st = os.lstat(fp)
            except OSError:
                continue
            rel = os.path.relpath(fp, sd)
            items.append({"id": "s/" + rel, "name": f, "orig": rel, "t": st.st_ctime, "user": None,
                          "size": st.st_size, "dir": False, "via": "samba"})
            if len(items) >= limit:
                break
    items.sort(key=lambda x: -x["t"])
    return items


def trash_locate(root, tid):
    """(stored path, original relative path, cleanup paths) for a trash id."""
    td = os.path.join(root, TRASH)
    kind, _, rest = str(tid).partition("/")
    if kind == "w" and valid_name(rest) and not rest.endswith(".json"):
        info = read_json_file(os.path.join(td, rest + ".json"), None)
        if not info:
            raise FileNotFoundError
        return os.path.join(td, rest, info["name"]), info.get("path", info["name"]), \
            [os.path.join(td, rest), os.path.join(td, rest + ".json")]
    if kind == "s" and rest:
        sd = os.path.join(td, "samba")
        full = os.path.realpath(os.path.join(sd, rest))
        if not full.startswith(sd + os.sep):
            raise BadPath("bad trash id")
        return full, os.path.relpath(full, sd), []
    raise BadPath("bad trash id")


def _prune_empty(path, stop):
    while path.startswith(stop + os.sep):
        try:
            os.rmdir(path)
        except OSError:
            return
        path = os.path.dirname(path)


def trash_restore(root, tid):
    src, orig, cleanup = trash_locate(root, tid)
    dest = os.path.realpath(os.path.join(root, orig))
    if not dest.startswith(root + os.sep) or os.path.relpath(dest, root).split(os.sep)[0] == TRASH:
        dest = os.path.join(root, os.path.basename(src))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    dest = free_name(dest)
    os.rename(src, dest)
    for c in cleanup:
        rm_any(c)
    _prune_empty(os.path.dirname(src), os.path.join(root, TRASH, "samba"))
    return os.path.relpath(dest, root)


def trash_delete(root, tid):
    src, _, cleanup = trash_locate(root, tid)
    rm_any(src)
    for c in cleanup:
        rm_any(c)
    _prune_empty(os.path.dirname(src), os.path.join(root, TRASH, "samba"))


def trash_purge(root, days):
    cutoff = time.time() - days * 86400
    n = 0
    for it in trash_list(root, limit=10 ** 7):
        if it["t"] < cutoff:
            try:
                trash_delete(root, it["id"])
                n += 1
            except (OSError, BadPath):
                pass
    # leftovers: id folders without their .json
    td = os.path.join(root, TRASH)
    if os.path.isdir(td):
        for fn in os.listdir(td):
            p = os.path.join(td, fn)
            try:
                if fn != "samba" and not fn.endswith(".json") and not os.path.exists(p + ".json"):
                    if os.lstat(p).st_mtime < cutoff:
                        rm_any(p)
                elif fn.endswith(".json") and not os.path.exists(p[:-5]) and os.lstat(p).st_mtime < cutoff:
                    os.unlink(p)   # a record whose item is gone
            except OSError:
                pass
    return n



FILE_TYPES = {
    "photos": "jpg jpeg png gif webp heic heif bmp tif tiff raw dng cr2 cr3 nef arw orf rw2 avif svg psd",
    "videos": "mp4 mov m4v mkv avi webm mts m2ts 3gp wmv mpg mpeg ts flv",
    "music": "mp3 m4a aac flac wav ogg opus wma aiff alac mid",
    "documents": "pdf doc docx odt rtf txt md xls xlsx ods csv ppt pptx odp pps ppsx key pages numbers hwp hwpx epub",
    "archives": "zip rar 7z tar gz tgz bz2 xz zst iso dmg img apk ipa exe msi deb pkg",
}
TYPE_OF = {e: k for k, v in FILE_TYPES.items() for e in v.split()}


def file_type(name):
    """photos / videos / music / documents / archives / other, from the extension."""
    return TYPE_OF.get(os.path.splitext(name)[1].lower().lstrip("."), "other")


def usage_map(share, force=False):
    c = USAGE_CACHE.get(share)
    if c and not force and time.time() - c["t"] < 600:
        return c
    root = share_root(share)
    dirs, kids, types = {}, {}, {}
    for dp, ds, fs in os.walk(root):
        rel = os.path.relpath(dp, root)
        rel = "" if rel == "." else rel
        if rel == "":
            ds[:] = [d for d in ds if d != TRASH]
        kids[rel] = list(ds)
        size, ty = 0, {}
        for f in fs:
            try:
                b = os.lstat(os.path.join(dp, f)).st_size
            except OSError:
                continue
            size += b
            t = file_type(f)
            ty[t] = ty.get(t, 0) + b
        dirs[rel] = [size, len(fs)]
        types[rel] = ty
    for rel in sorted(dirs, key=lambda r: r.count(os.sep) + (1 if r else 0), reverse=True):
        if rel:
            parent = os.path.dirname(rel)
            par = dirs.get(parent)
            if par:
                par[0] += dirs[rel][0]
                par[1] += dirs[rel][1]
                pt = types[parent]
                for t, b in types[rel].items():
                    pt[t] = pt.get(t, 0) + b
    trash = tree_size(os.path.join(root, TRASH))[0] if os.path.isdir(os.path.join(root, TRASH)) else 0
    c = {"t": time.time(), "dirs": dirs, "kids": kids, "types": types, "trash": trash}
    USAGE_CACHE[share] = c
    return c


# ---------------------------------------------------------------- thumbnails

THUMBS = os.path.join(DATA, "thumbs")
THUMB_SEM = threading.Semaphore(2)
THUMB_EXT = {"jpg", "jpeg", "png", "gif", "webp", "bmp", "tif", "tiff"}


def thumbnail(full, size=360):
    """A cached JPEG of an image, fitting in size x size (360 for grids, bigger for album viewers)."""
    if Image is None:
        return None
    st = os.stat(full)
    key = hashlib.sha1(f"{full}|{st.st_mtime_ns}|{st.st_size}{'' if size == 360 else '|' + str(size)}".encode()).hexdigest()
    out = os.path.join(THUMBS, key[:2], key + ".jpg")
    if os.path.exists(out):
        return out
    if os.path.exists(out + ".fail") or st.st_size > 300 * 1024 * 1024:
        return None
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with THUMB_SEM:
        if os.path.exists(out):
            return out
        try:
            with Image.open(full) as im:
                im.draft("RGB", (size * 2, size * 2))
                im = ImageOps.exif_transpose(im)
                im.thumbnail((size, size))
                if im.mode not in ("RGB", "L"):
                    bg = Image.new("RGB", im.size, (255, 255, 255))
                    bg.paste(im.convert("RGBA"), mask=im.convert("RGBA").split()[-1])
                    im = bg
                tmp = out + f".{threading.get_ident()}.tmp"
                im.save(tmp, "JPEG", quality=78 if size <= 360 else 84, optimize=True)
                os.replace(tmp, out)
            return out
        except Exception:
            open(out + ".fail", "w").close()
            return None


# ---------------------------------------------------------------- share links

LINKS_FILE = os.path.join(DATA, "links.json")
LINKS = read_json_file(LINKS_FILE, {})  # token -> {share, path, user, created, exp, pw, downloads, dir}


def save_links():
    write_json_file(LINKS_FILE, LINKS, backup=True)


def link_key():
    """Secret for the 'unlocked' cookie of password-protected albums (made once, kept in DATA)."""
    p = os.path.join(DATA, "link.key")
    try:
        with open(p, "rb") as f:
            k = f.read()
        if len(k) >= 32:
            return k
    except OSError:
        pass
    k = secrets.token_bytes(32)
    with open(p, "wb") as f:
        os.chmod(p, 0o600)
        f.write(k)
    return k


def live_link(tok):
    l = LINKS.get(tok) if isinstance(tok, str) else None
    if not l or (l.get("exp") and l["exp"] < time.time()):
        return None
    if sharer_access(l["user"], l["share"]) == "none":
        return None
    return l


def keep_mtime(path, q):
    """Give an uploaded file the modified time it had on the uploader's device
    (the browser sends File.lastModified in ms), instead of the upload time."""
    try:
        t = int(q.get("mtime", "")) / 1000
    except ValueError:
        return
    if 315532800 < t < time.time() + 86400:  # 1980 .. tomorrow; ignore junk
        try:
            os.utime(path, (t, t))
        except OSError:
            pass

# ---------------------------------------------------------------- resumable uploads

STREAMS = stream_mod.Streams(os.path.join(DATA, "stream"))
DOCS = docview.Docs(os.path.join(DATA, "docview"))
LIB = library_mod.Library(os.path.join(DATA, "library.db"), lambda: {s: share_root(s) for s in SHARES if mounted(s)}, DOCS,
                          skip={"usb": {BACKUP_ROOT}})

IMPORT_WAKE = threading.Event()   # set when something lands in a phone inbox (see imports.py)

PARTS_FILE = os.path.join(DATA, "parts.json")
PARTS = read_json_file(PARTS_FILE, {})  # part file path -> last write time (for cleanup)


def copy_any(src, dst):
    if os.path.isdir(src) and not os.path.islink(src):
        shutil.copytree(src, dst, symlinks=True)
    else:
        shutil.copy2(src, dst, follow_symlinks=False)


# ---------------------------------------------------------------- folder size limits

class QuotaExceeded(Exception):
    pass


def quota_folders(share, full):
    """(folder, limit, key) for every limit that covers this path."""
    root = share_root(share)
    for key, limit in list(SETTINGS["quotas"].items()):
        s, _, rel = key.partition(":")
        if s != share:
            continue
        folder = os.path.realpath(os.path.join(root, rel.strip("/")))
        if full == folder or full.startswith(folder + os.sep):
            yield folder, limit, key


def quota_check(share, full, incoming, exclude_from=None):
    """Raise QuotaExceeded if adding `incoming` bytes at `full` goes over a folder's limit.
    exclude_from: the source of a move; limits that already contain it are skipped (nothing grows)."""
    for folder, limit, key in quota_folders(share, full):
        if exclude_from and (exclude_from == folder or exclude_from.startswith(folder + os.sep)):
            continue
        used = tree_size(folder)[0] if os.path.isdir(folder) else 0
        if used + incoming > limit:
            name = os.path.basename(folder) or SHARES[share]["name"]
            left = max(0, limit - used)
            raise QuotaExceeded(f"“{name}” is limited to {fmt_size(limit)} and has {fmt_size(left)} left")




__all__ = [n for n in dir() if not n.startswith("__")]   # everything, so `from x import *` shares it all
