"""SQLite store for scan results and cleanup history (powers History and Undo)."""

import json
import os
import sqlite3
import time

from .common import FileInfo, Group


def data_dir():
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    d = os.path.join(base, "DupeTree")
    os.makedirs(d, exist_ok=True)
    return d


SCHEMA = """
CREATE TABLE IF NOT EXISTS scans (
  id INTEGER PRIMARY KEY, at REAL, roots TEXT, mode TEXT,
  files INTEGER, groups INTEGER, reclaimable INTEGER, elapsed REAL);
CREATE TABLE IF NOT EXISTS scan_files (
  scan_id INTEGER, grp INTEGER, kind TEXT, risk TEXT, path TEXT, size INTEGER, mtime REAL);
CREATE INDEX IF NOT EXISTS scan_files_scan ON scan_files(scan_id);
CREATE TABLE IF NOT EXISTS cleanups (
  id INTEGER PRIMARY KEY, at REAL, files INTEGER, bytes INTEGER);
CREATE TABLE IF NOT EXISTS cleanup_items (
  cleanup_id INTEGER, path TEXT, size INTEGER, status TEXT);
CREATE INDEX IF NOT EXISTS cleanup_items_c ON cleanup_items(cleanup_id);
"""

KEEP_SCANS = 10


class Store:
    def __init__(self, path=None):
        self.path = path or os.path.join(data_dir(), "dupetree.db")
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.executescript(SCHEMA)

    # ---------- scans ----------
    def save_scan(self, roots, mode, groups, stats):
        c = self.db.cursor()
        c.execute("INSERT INTO scans(at, roots, mode, files, groups, reclaimable, elapsed) "
                  "VALUES (?,?,?,?,?,?,?)",
                  (time.time(), json.dumps(roots), mode, stats.get("files", 0), len(groups),
                   sum(g.wasted for g in groups if g.kind == "identic"),
                   stats.get("elapsed", 0.0)))
        sid = c.lastrowid
        c.executemany("INSERT INTO scan_files VALUES (?,?,?,?,?,?,?)",
                      ((sid, n, g.kind, g.risk, f.path, f.size, f.mtime)
                       for n, g in enumerate(groups) for f in g.files))
        old = [r[0] for r in c.execute("SELECT id FROM scans ORDER BY id DESC LIMIT -1 OFFSET ?",
                                       (KEEP_SCANS,))]
        for o in old:
            c.execute("DELETE FROM scan_files WHERE scan_id=?", (o,))
            c.execute("DELETE FROM scans WHERE id=?", (o,))
        self.db.commit()
        return sid

    def scans(self):
        rows = self.db.execute("SELECT id, at, roots, mode, files, groups, reclaimable, elapsed "
                               "FROM scans ORDER BY id DESC").fetchall()
        return [dict(id=r[0], at=r[1], roots=json.loads(r[2]), mode=r[3], files=r[4],
                     groups=r[5], reclaimable=r[6], elapsed=r[7]) for r in rows]

    def load_scan(self, sid):
        groups, cur, cur_n = [], None, None
        for n, kind, risk, path, size, mtime in self.db.execute(
                "SELECT grp, kind, risk, path, size, mtime FROM scan_files "
                "WHERE scan_id=? ORDER BY grp", (sid,)):
            if n != cur_n:
                cur = Group(os.path.basename(path), kind, [])
                cur.risk = risk
                groups.append(cur)
                cur_n = n
            cur.files.append(FileInfo(path, size, mtime))
        # drop files that are gone since the scan
        for g in groups:
            g.files = [f for f in g.files if os.path.lexists(f.path)]
        return [g for g in groups if len(g.files) >= 2]

    # ---------- cleanups ----------
    def add_cleanup(self, items):
        """items: [(path, size, status)] with status "recycled" or "failed"."""
        done = [i for i in items if i[2] == "recycled"]
        c = self.db.cursor()
        c.execute("INSERT INTO cleanups(at, files, bytes) VALUES (?,?,?)",
                  (time.time(), len(done), sum(i[1] for i in done)))
        cid = c.lastrowid
        c.executemany("INSERT INTO cleanup_items VALUES (?,?,?,?)",
                      ((cid, p, s, st) for p, s, st in items))
        self.db.commit()
        return cid

    def cleanups(self):
        rows = self.db.execute("SELECT id, at, files, bytes FROM cleanups ORDER BY id DESC").fetchall()
        out = []
        for cid, at, files, size in rows:
            left = self.db.execute("SELECT COUNT(*) FROM cleanup_items WHERE cleanup_id=? "
                                   "AND status='recycled'", (cid,)).fetchone()[0]
            out.append(dict(id=cid, at=at, files=files, bytes=size, restorable=left))
        return out

    def cleanup_items(self, cid):
        return [dict(path=p, size=s, status=st) for p, s, st in self.db.execute(
            "SELECT path, size, status FROM cleanup_items WHERE cleanup_id=?", (cid,))]

    def cleanup_time(self, cid):
        r = self.db.execute("SELECT at FROM cleanups WHERE id=?", (cid,)).fetchone()
        return r[0] if r else 0.0

    def mark_restored(self, cid, paths):
        self.db.executemany("UPDATE cleanup_items SET status='restored' "
                            "WHERE cleanup_id=? AND path=?", ((cid, p) for p in paths))
        self.db.commit()
