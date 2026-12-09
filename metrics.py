"""Long-term system metrics: one averaged row per minute in SQLite, kept 90 days."""
import os
import sqlite3
import threading
import time

FIELDS = ("cpu", "mem", "temp", "ntemp", "rx", "tx", "dr", "dw", "fan")
KEEP = 90 * 86400


class Metrics:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.buf = []
        with self._db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS samples (t INTEGER PRIMARY KEY, "
                       + ", ".join(f"{f} REAL" for f in FIELDS) + ")")
            have = {r[1] for r in db.execute("PRAGMA table_info(samples)")}
            for f in FIELDS:  # columns added in later versions
                if f not in have:
                    db.execute(f"ALTER TABLE samples ADD COLUMN {f} REAL")
        os.chmod(path, 0o600)
        self.last_prune = 0

    def _db(self):
        return sqlite3.connect(self.path, timeout=10)

    def add(self, sample):
        """Feed every live sample; writes a 1-minute average when the minute rolls over."""
        minute = int(sample["t"] // 60) * 60
        with self.lock:
            if self.buf and int(self.buf[0]["t"] // 60) * 60 != minute:
                rows, self.buf = self.buf, []
                self._write(int(rows[0]["t"] // 60) * 60, rows)
            self.buf.append(sample)

    def _write(self, t, rows):
        avg = []
        for f in FIELDS:
            vals = [r[f] for r in rows if r.get(f) is not None]
            avg.append(sum(vals) / len(vals) if vals else None)
        try:
            with self._db() as db:
                db.execute(f"INSERT OR REPLACE INTO samples VALUES (?{', ?' * len(FIELDS)})", [t, *avg])
                if time.time() - self.last_prune > 3600:
                    db.execute("DELETE FROM samples WHERE t < ?", (time.time() - KEEP,))
                    self.last_prune = time.time()
        except sqlite3.Error:
            pass

    def query(self, seconds, points=360):
        start = time.time() - seconds
        bucket = max(60, int(seconds / points) // 60 * 60)
        cols = ", ".join(f"avg({f}) AS {f}" for f in FIELDS)
        with self._db() as db:
            rows = db.execute(f"SELECT (t / {bucket}) * {bucket} + {bucket} / 2 AS bt, {cols} FROM samples "
                              "WHERE t >= ? GROUP BY t / ? ORDER BY bt", (start, bucket)).fetchall()
        out = []
        prev = None
        for r in rows:
            # a gap longer than 3 buckets (Pi was off): insert a break so charts don't draw across it
            if prev is not None and r[0] - prev > bucket * 3:
                out.append({"t": prev + bucket, "gap": True})
            out.append(dict(zip(("t",) + FIELDS, r)))
            prev = r[0]
        return {"bucket": bucket, "points": out}
