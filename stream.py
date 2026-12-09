"""Streaming copies of big videos.

Phone videos are often 4K HEVC at 60-150 Mbit/s, which stalls over Wi-Fi or the internet.
In the background (nice 19, idle I/O) ffmpeg makes a 1080p/30 H.264 copy at about 5 Mbit/s,
tone-mapping HDR to normal colours, plus a poster frame used as the video's thumbnail.

Copies live in <data>/stream/<key>.mp4, where the key comes from the file's name, size and
mtime, so moving or renaming a folder doesn't throw a finished copy away.
"""
import hashlib
import json
import os
import shutil
import signal
import subprocess
import threading
import time

VIDEO_EXT = {"mp4", "mov", "m4v", "mkv", "avi", "webm", "mts", "m2ts", "3gp", "wmv", "mpg", "mpeg", "ts", "flv"}
MIN_SIZE = 20 * 1024 * 1024          # smaller videos stream fine as they are
MAX_BITRATE = 12_000_000             # above this the original is too heavy to stream
MAX_SIDE = 1920
EASY_CONTAINERS = {"mp4", "m4v", "mov"}


def is_video(name):
    return os.path.splitext(name)[1].lower().lstrip(".") in VIDEO_EXT


def make_key(full, st=None):
    st = st or os.stat(full)
    return hashlib.sha1(f"{os.path.basename(full)}|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()[:24]


# PQ (HDR10, BT.2020) -> SDR BT.709 lookup table: Hable curve on luminance, then gamut mapping.
# Much faster on the Pi than ffmpeg's float tonemap chain, and looks the same.
def write_hdr_lut(path, n=33):
    m1, m2, c1, c2, c3 = 2610 / 16384, 2523 / 4096 * 128, 3424 / 4096, 2413 / 4096 * 32, 2392 / 4096 * 32

    def pq(e):
        p = e ** (1 / m2)
        return 10000 * (max(p - c1, 0) / (c2 - c3 * p)) ** (1 / m1)

    def hable(x):
        a, b, c, d, e, f = .15, .5, .1, .2, .02, .3
        return ((x * (a * x + c * b) + d * e) / (x * (a * x + b) + d * f)) - e / f

    ref, white = 203.0, hable(1000.0 / 203.0)
    mat = [[1.6605, -0.5876, -0.0728], [-0.1246, 1.1329, -0.0083], [-0.0182, -0.1006, 1.1187]]

    def oetf(v):
        v = min(max(v, 0.0), 1.0)
        return 4.5 * v if v < 0.018 else 1.099 * v ** 0.45 - 0.099

    rows = [f"LUT_3D_SIZE {n}"]
    for b in range(n):
        for g in range(n):
            for r in range(n):
                rgb = [pq(v / (n - 1)) / ref for v in (r, g, b)]
                lin = [sum(mat[i][j] * rgb[j] for j in range(3)) for i in range(3)]
                y = max(0.2627 * rgb[0] + 0.6780 * rgb[1] + 0.0593 * rgb[2], 1e-6)
                s = hable(y) / white / y
                rows.append(" ".join(f"{oetf(c * s):.6f}" for c in lin))
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write("\n".join(rows) + "\n")
    os.replace(tmp, path)


class _Running:
    """A conversion started by an earlier run of the server (it kept going through the restart).
    It isn't our child, so poll() checks /proc instead of waiting on it."""

    def __init__(self, pid, part):
        self.pid, self.part = pid, part

    def poll(self):
        try:
            with open(f"/proc/{self.pid}/cmdline", "rb") as f:
                alive = self.part.encode() in f.read()
            with open(f"/proc/{self.pid}/stat") as f:
                alive = alive and f.read().rsplit(")", 1)[1].split()[0] != "Z"
        except OSError:
            alive = False
        return None if alive else 0


def tail(path, n=4096):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - n))
            return f.read().decode(errors="replace")
    except OSError:
        return ""


class Streams:
    def __init__(self, folder):
        self.dir = folder
        os.makedirs(folder, exist_ok=True)
        self.index_file = os.path.join(folder, "index.json")
        try:
            with open(self.index_file) as f:
                self.index = json.load(f)
        except (OSError, ValueError):
            self.index = {}
        self.paused = bool(self.index.pop("_paused", False))
        self.hold = None        # why work is on hold ("hot", "schedule"), or None; set by the server
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.current = None     # {"key", "name", "progress", "started"}
        self.todo = 0
        self.proc = None
        self.last_scan = None
        self.adopt = None       # a conversion that kept running while the server restarted
        try:
            with open(os.path.join(folder, "job.json")) as f:
                job = json.load(f)
            if _Running(int(job["pid"]), job["part"]).poll() is None:
                self.adopt = job
        except (OSError, ValueError, KeyError, TypeError):
            pass
        keep = os.path.basename(self.adopt["part"]) if self.adopt else None
        for f in os.listdir(folder):  # half-written copies from a restart
            if f.endswith((".part", ".progress", ".err")) and not (keep and f.startswith(keep)):
                try:
                    os.unlink(os.path.join(folder, f))
                except OSError:
                    pass
        if not self.adopt:
            self._job_done()

    # ---- state
    def available(self):
        return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))

    def save(self):
        tmp = self.index_file + ".tmp"
        with open(tmp, "w") as f:
            json.dump({**self.index, "_paused": self.paused}, f)
        os.replace(tmp, self.index_file)

    def copy_path(self, key):
        return os.path.join(self.dir, key + ".mp4")

    def poster_path(self, key):
        return os.path.join(self.dir, key + ".jpg")

    def status(self, full, st):
        """For the file list: 'ready', 'working', 'pending' or None (play the original)."""
        if not is_video(full) or st.st_size < MIN_SIZE:
            return None
        k = make_key(full, st)
        e = self.index.get(k)
        if e and e.get("status") == "done":
            return "ready" if os.path.exists(self.copy_path(k)) else None
        if e or not self.available():
            return None                     # skipped (fine as is) or failed
        if self.current and self.current["key"] == k:
            return "working"
        return "pending"

    def ready_copy(self, full):
        try:
            k = make_key(full)
        except OSError:
            return None
        p = self.copy_path(k)
        return p if self.index.get(k, {}).get("status") == "done" and os.path.exists(p) else None

    def poster(self, full):
        try:
            k = make_key(full)
        except OSError:
            return None
        p = self.poster_path(k)
        return p if os.path.exists(p) else None

    def summary(self):
        vals = [v for k, v in self.index.items() if not k.startswith("_")]
        size = sum(v.get("bytes") or 0 for v in vals)
        return {"available": self.available(), "paused": self.paused, "hold": self.hold,
                "done": sum(v.get("status") == "done" for v in vals),
                "skipped": sum(v.get("status") == "skip" for v in vals),
                "failed": [{"name": v.get("name"), "error": v.get("error", "")[-300:]} for v in vals if v.get("status") == "failed"],
                "todo": self.todo, "bytes": size, "last_scan": self.last_scan,
                "current": dict(self.current) if self.current else None}

    def set_paused(self, paused):
        self.paused = paused
        with self.lock:
            self.save()
        if paused and self.proc and self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
                os.killpg(self.proc.pid, signal.SIGCONT)   # a frozen (held) ffmpeg must wake up to exit
            except OSError:
                pass
        self.wake.set()

    def set_hold(self, reason):
        """Freeze (SIGSTOP) the running conversion while reason is set, continue it when cleared.
        Nothing is lost: ffmpeg picks up exactly where it stopped."""
        if reason == self.hold:
            return
        was, self.hold = self.hold, reason
        if self.proc and self.proc.poll() is None and bool(was) != bool(reason):
            try:
                os.killpg(self.proc.pid, signal.SIGSTOP if reason else signal.SIGCONT)
            except OSError:
                pass
        if self.current is not None:
            self.current["held"] = reason
        if not reason:
            self.wake.set()

    def retry_failed(self):
        with self.lock:
            for k in [k for k, v in self.index.items() if not k.startswith("_") and v.get("status") == "failed"]:
                self.index.pop(k)
            self.save()
        self.wake.set()

    # ---- worker
    def run(self, roots):
        """roots(): list of share root folders to look for videos in."""
        if self.adopt:
            try:
                self.finish_adopted(self.adopt)
            except Exception as e:  # noqa
                print(f"[nas-web] streams: picking up the running conversion failed: {e}", flush=True)
            self.adopt = None
        time.sleep(20)
        while True:
            try:
                if self.available() and not self.paused:
                    self.scan(roots())
            except Exception as e:  # noqa
                print(f"[nas-web] streams: {e}", flush=True)
            self.wake.wait(900)
            self.wake.clear()

    def scan(self, roots):
        found = []
        for root in roots:
            for dp, dirs, files in os.walk(root):
                if dp == root:
                    dirs[:] = [d for d in dirs if d != ".trash"]
                dirs[:] = [d for d in dirs if not d.startswith(".")]
                for n in files:
                    if n.startswith(".") or not is_video(n):
                        continue
                    full = os.path.join(dp, n)
                    try:
                        st = os.stat(full)
                    except OSError:
                        continue
                    if st.st_size >= MIN_SIZE:
                        found.append((st.st_mtime, full, st))
        seen = set()
        todo = []
        for mtime, full, st in sorted(found, reverse=True):   # newest first
            k = make_key(full, st)
            seen.add(k)
            if k not in self.index:
                todo.append((full, k))
        self.todo = len(todo)
        for full, k in todo:
            if self.paused:
                break
            self.process(full, k)
            self.todo -= 1
        self.todo = 0 if not self.paused else self.todo
        self.last_scan = time.time()
        # forget copies of videos that are gone (deleted, or changed so the key moved on)
        if not self.paused:
            with self.lock:
                for k in [k for k in self.index if not k.startswith("_") and k not in seen]:
                    self.index.pop(k)
                    for p in (self.copy_path(k), self.poster_path(k)):
                        try:
                            os.unlink(p)
                        except OSError:
                            pass
                self.save()

    def probe(self, full):
        out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", full],
                             capture_output=True, timeout=120)
        if out.returncode:
            raise RuntimeError(out.stderr.decode(errors="replace").strip() or "ffprobe failed")
        return json.loads(out.stdout)

    def process(self, full, k):
        while self.hold and not self.paused:   # too hot / outside the allowed hours: wait before starting
            time.sleep(5)
        if self.paused:
            return
        name = os.path.basename(full)
        self.current = {"key": k, "name": name, "progress": 0.0, "started": time.time()}
        try:
            result = self.convert(full, k)
        except Exception as e:  # noqa
            result = {"status": "failed", "error": str(e)}
        finally:
            self.current = None
        if result is None:      # paused part-way: try again later
            return
        result["name"] = name
        result["t"] = time.time()
        with self.lock:
            self.index[k] = result
            self.save()

    def convert(self, full, k):
        info = self.probe(full)
        v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"
                  and not (s.get("disposition") or {}).get("attached_pic")), None)
        if not v:
            return {"status": "skip", "why": "no video"}
        has_audio = any(s.get("codec_type") == "audio" for s in info["streams"])
        dur = float(info.get("format", {}).get("duration") or v.get("duration") or 0)
        size = os.path.getsize(full)
        rate = float(info.get("format", {}).get("bit_rate") or 0) or (size * 8 / dur if dur else 0)
        w, h = int(v.get("width") or 0), int(v.get("height") or 0)
        rot = 0
        for sd in v.get("side_data_list") or []:
            if "rotation" in sd:
                rot = int(float(sd["rotation"])) % 360
        if rot in (90, 270):
            w, h = h, w
        trc = v.get("color_transfer") or ""
        pq, hlg = trc == "smpte2084", trc == "arib-std-b67"
        codec, pix = v.get("codec_name"), v.get("pix_fmt") or "yuv420p"
        try:
            num, den = (v.get("avg_frame_rate") or v.get("r_frame_rate") or "30/1").split("/")
            fps = float(num) / float(den or 1)
        except (ValueError, ZeroDivisionError):
            fps = 30
        ext = os.path.splitext(full)[1].lower().lstrip(".")
        if not (rate > MAX_BITRATE or max(w, h) > MAX_SIDE or codec != "h264" or ext not in EASY_CONTAINERS
                or pq or hlg or pix != "yuv420p"):
            self.make_poster(full, k, dur)
            return {"status": "skip", "why": "plays fine as it is"}

        # fit inside 1920x1080 (or 1080x1920 for portrait), even sizes
        scale = min(1.0, MAX_SIDE / max(w, h), 1080 / min(w, h)) if w and h else 1.0
        tw, th = max(2, int(w * scale) // 2 * 2), max(2, int(h * scale) // 2 * 2)
        lut = os.path.join(self.dir, "hdr10.cube")
        if pq and not os.path.exists(lut):
            write_hdr_lut(lut)

        def chain(hw):
            f = []
            if fps > 31:
                f.append("fps=30")
            if hw:
                f += ["hwdownload", f"format={'yuv420p10le' if '10' in pix else 'yuv420p'}"]
            if rot:  # ffmpeg's auto-rotate is off (it can't handle hardware frames); rotate here
                f.append({90: "transpose=cclock", 270: "transpose=clock", 180: "hflip,vflip"}.get(rot, "null"))
            if pq:
                f += [f"scale={tw}:{th}:flags=bilinear:in_color_matrix=bt2020:in_range=tv", "format=gbrp10le",
                      f"lut3d=file={lut}:interp=tetrahedral", "scale=out_color_matrix=bt709:out_range=tv",
                      "format=yuv420p"]
            elif hlg:
                f += [f"zscale=w={tw}:h={th}:t=linear:npl=100", "format=gbrpf32le", "zscale=p=bt709",
                      "tonemap=hable:desat=0", "zscale=t=bt709:m=bt709:r=tv", "format=yuv420p"]
            else:
                f += [f"scale={tw}:{th}:flags=bilinear", "format=yuv420p"]
            f.append("setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv")
            return ",".join(f)

        part = self.copy_path(k) + ".part"
        nice = ["nice", "-n", "19"] + (["ionice", "-c", "3"] if shutil.which("ionice") else [])

        def run(hw):
            # the rotation is applied in the filter chain; clear the display flag so players don't turn it again
            cmd = nice + ["ffmpeg", "-hide_banner", "-v", "error", "-nostats", "-y", "-noautorotate"]
            if rot:
                cmd += ["-display_rotation:v:0", "0"]
            if hw:
                cmd += ["-hwaccel", "drm", "-hwaccel_output_format", "drm_prime"]
            cmd += ["-i", full, "-map", "0:v:0"] + (["-map", "0:a:0"] if has_audio else []) + [
                "-vf", chain(hw), "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                "-maxrate", "6M", "-bufsize", "12M", "-profile:v", "high", "-level", "4.1", "-g", "60",
                "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-sn", "-dn", "-map_metadata", "-1",
                "-movflags", "+faststart", "-f", "mp4", "-progress", part + ".progress", part]
            # progress and errors go to files, not pipes: if the server restarts, ffmpeg keeps
            # going (a pipe with no reader would kill it) and the next start picks it up
            with open(part + ".err", "wb") as errf:
                self.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=errf,
                                             start_new_session=True)
            self._job_save({"pid": self.proc.pid, "key": k, "full": full, "part": part, "dur": dur, "size": size,
                            "name": os.path.basename(full), "started": self.current["started"] if self.current else time.time()})
            if self.hold:   # a hold arrived while starting
                try:
                    os.killpg(self.proc.pid, signal.SIGSTOP)
                except OSError:
                    pass
            while self.proc.poll() is None:
                self._progress(part, dur)
                time.sleep(1)
            rc = self.proc.wait()
            err = tail(part + ".err", 8000).strip()
            for x in (part + ".progress", part + ".err"):
                try:
                    os.unlink(x)
                except OSError:
                    pass
            return rc, err

        hw = codec == "hevc" and not hlg     # the Pi 5 decodes HEVC in hardware (~6x faster)
        try:
            rc, err = run(hw)
            if rc and hw and not self.paused:
                rc, err = run(False)
        finally:
            self.proc = None
            self._job_done()
        if rc:
            try:
                os.unlink(part)
            except OSError:
                pass
            if self.paused:
                return None
            raise RuntimeError(err or f"ffmpeg exited with {rc}")
        os.replace(part, self.copy_path(k))
        self.make_poster(self.copy_path(k), k, dur)
        return {"status": "done", "bytes": os.path.getsize(self.copy_path(k)), "src_bytes": size,
                "secs": round(time.time() - self.current["started"]) if self.current else None}

    # ---- a conversion that outlives a restart
    def _job_save(self, job):
        tmp = os.path.join(self.dir, "job.json.tmp")
        with open(tmp, "w") as f:
            json.dump(job, f)
        os.replace(tmp, os.path.join(self.dir, "job.json"))

    def _job_done(self):
        try:
            os.unlink(os.path.join(self.dir, "job.json"))
        except OSError:
            pass

    def _progress(self, part, dur):
        if not dur or not self.current:
            return None
        t = tail(part + ".progress", 2048)
        i = t.rfind("out_time_us=")
        if i >= 0:
            try:
                self.current["progress"] = min(1.0, int(t[i + 12:].split("\n", 1)[0]) / 1e6 / dur)
            except ValueError:
                pass
        return t

    def complete(self, path, dur):
        """Is this a whole, playable copy (ffmpeg wasn't stopped part-way)?"""
        try:
            info = self.probe(path)
        except Exception:  # noqa
            return False
        got = float((info.get("format") or {}).get("duration") or 0)
        return any(s.get("codec_type") == "video" for s in info.get("streams", [])) and (not dur or got >= dur - max(1.5, dur * 0.01))

    def finish_adopted(self, job):
        """Follow a conversion started before the restart until it ends, then keep the copy if it's whole."""
        k, part, dur = job["key"], job["part"], float(job.get("dur") or 0)
        self.current = {"key": k, "name": job.get("name", ""), "progress": 0.0, "started": job.get("started", time.time()),
                        "adopted": True}
        self.proc = _Running(int(job["pid"]), part)
        print(f"[nas-web] streams: still converting {job.get('name')} from before the restart; following it", flush=True)
        try:   # the previous run may have left it frozen (too hot); hold it again only if it still is
            os.killpg(self.proc.pid, signal.SIGSTOP if self.hold else signal.SIGCONT)
        except OSError:
            pass
        try:
            last = ""
            while self.proc.poll() is None:
                last = self._progress(part, dur) or last
                time.sleep(1)
            time.sleep(0.5)
            last = tail(part + ".progress", 2048) or last
            ok = os.path.exists(part) and "progress=end" in last and self.complete(part, dur)
            if ok:
                os.replace(part, self.copy_path(k))
                self.make_poster(self.copy_path(k), k, dur)
                with self.lock:
                    self.index[k] = {"status": "done", "bytes": os.path.getsize(self.copy_path(k)), "src_bytes": job.get("size"),
                                     "secs": round(time.time() - self.current["started"]), "name": job.get("name"), "t": time.time()}
                    self.save()
            else:   # stopped part-way: the next scan converts it again from the start
                try:
                    os.unlink(part)
                except OSError:
                    pass
        finally:
            for x in (part + ".progress", part + ".err"):
                try:
                    os.unlink(x)
                except OSError:
                    pass
            self.proc, self.current = None, None
            self._job_done()

    def make_poster(self, src, k, dur):
        at = min(3.0, dur * 0.1) if dur else 0
        tmp = self.poster_path(k) + ".tmp.jpg"
        subprocess.run(["nice", "-n", "19", "ffmpeg", "-v", "error", "-y", "-ss", f"{at:.2f}", "-i", src,
                        "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "4", tmp],
                       capture_output=True, timeout=300)
        if os.path.exists(tmp):
            os.replace(tmp, self.poster_path(k))
