"""Space Map engine: one compact index of every file and folder under a drive or folder.

Items live in flat NumPy arrays (no Python object per file), so a drive with millions of
files stays small in memory and totals, sorting and searches run on whole arrays.
Built either from the NTFS MFT (mft.py, fast, needs admin) or by walking folders here."""

import os
import queue
import re
import shutil
import threading
import time
from array import array

import numpy as np

from .common import CLOUD_ONLY, FILE_TYPES, IS_WIN, Cancelled, FileInfo, is_link

F_DIR, F_HIDDEN, F_SYSTEM, F_CLOUD, F_LINKED, F_PSEUDO, F_GONE = 1, 2, 4, 8, 16, 32, 64
FILE_ATTRIBUTE_HIDDEN, FILE_ATTRIBUTE_SYSTEM = 0x2, 0x4

CATEGORIES = ("video", "images", "audio", "documents", "archives", "programs", "system", "other")
_CAT_OF_EXT = {e: CATEGORIES.index(c) for c, exts in FILE_TYPES.items() for e in exts}
OTHER, SYSTEM = CATEGORIES.index("other"), CATEGORIES.index("system")

# Pseudo folders and rows (not real paths); the UI translates these names.
METADATA, ORPHANS, HIDDEN_SPACE = "NTFS metadata", "Orphaned items", "Not visible to the scan"


class Builder:
    """Collects items while scanning. `key` is what parents point to (the MFT record
    number, or the item's own index for a folder walk)."""

    def __init__(self):
        self.key, self.parent = array("q"), array("q")
        self.flags = array("B")
        self.alloc, self.size = array("q"), array("q")
        self.mtime = array("d")
        self.ext = array("H")
        self.names = []
        self.ext_ids, self.exts = {"": 0}, [""]

    def __len__(self):
        return len(self.names)

    def ext_id(self, name, flags):
        if flags & F_DIR or not name:
            return 0
        dot = name.rfind(".")
        if dot <= 0 or len(name) - dot > 16:
            return 0
        x = name[dot:].lower()
        e = self.ext_ids.get(x)
        if e is None:
            e = len(self.exts) if len(self.exts) < 65535 else 0
            if e:
                self.ext_ids[x] = e
                self.exts.append(x)
        return e

    def add(self, key, parent, name, flags, alloc, size, mtime):
        e = self.ext_id(name, flags)
        n = len(self.names)
        self.key.append(n if key is None else key)
        self.parent.append(parent)
        self.flags.append(flags)
        self.alloc.append(alloc)
        self.size.append(size)
        self.mtime.append(mtime)
        self.ext.append(e)
        self.names.append(name)
        return n


class SpaceIndex:
    """Finished map of one location. Item 0..n-1; `root` is the location itself."""

    def __init__(self, b, root_key, root_path, method, used=0):
        self.root_path, self.method = root_path, method
        self.names, self.exts = b.names, b.exts
        key = np.frombuffer(b.key, dtype=np.int64)
        pkey = np.frombuffer(b.parent, dtype=np.int64)
        self.flags = np.array(b.flags, dtype=np.uint8)
        self.alloc = np.frombuffer(b.alloc, dtype=np.int64).copy()
        self.size = np.frombuffer(b.size, dtype=np.int64).copy()
        self.mtime = np.frombuffer(b.mtime, dtype=np.float64).copy()
        self.ext = np.frombuffer(b.ext, dtype=np.uint16).copy()

        lut = np.full(int(key.max()) + 1, -1, dtype=np.int64)
        lut[key] = np.arange(len(key))
        ok = (pkey >= 0) & (pkey < len(lut))
        self.parent = np.where(ok, lut[np.clip(pkey, 0, len(lut) - 1)], -1)
        self.root = int(lut[root_key])
        del key, pkey, lut
        self.parent[self.root] = -1

        lost = self.parent < 0
        lost[self.root] = False
        self._orphans = None
        if lost.any():
            self.parent[lost] = self._orphan_dir()
        if used and IS_WIN:
            gap = used - int(self.alloc.sum())
            if gap > 0:
                self._append(self.root, HIDDEN_SPACE, F_PSEUDO | F_SYSTEM, gap, gap)
        self.depth = self._depths()
        self._totals()

    # ---------- building ----------
    def _append(self, parent, name, flags, alloc, size):
        self.parent = np.append(self.parent, parent)
        self.flags = np.append(self.flags, np.uint8(flags))
        self.alloc = np.append(self.alloc, alloc)
        self.size = np.append(self.size, size)
        self.mtime = np.append(self.mtime, 0.0)
        self.ext = np.append(self.ext, np.uint16(0))
        self.names.append(name)
        return len(self.names) - 1

    def _orphan_dir(self):
        if self._orphans is None:
            self._orphans = self._append(self.root, ORPHANS, F_DIR | F_PSEUDO, 0, 0)
        return self._orphans

    def _depths(self):
        depth = np.zeros(len(self.parent), dtype=np.int32)
        anc = self.parent.copy()
        for _ in range(4096):
            alive = np.nonzero(anc >= 0)[0]
            if not len(alive):
                return depth
            depth[alive] += 1
            anc[alive] = self.parent[anc[alive]]
        # a corrupt MFT can loop; hang those items under "Orphaned items" and recount
        self.parent[anc >= 0] = self._orphan_dir()
        self.parent[self._orphans] = self.root
        return self._depths()

    def _totals(self):
        n = len(self.parent)
        is_dir = (self.flags & F_DIR) != 0
        self.tree_alloc = self.alloc.copy()
        self.tree_size = self.size.copy()
        self.files = (~is_dir).astype(np.int64)
        self.folders = np.zeros(n, dtype=np.int64)
        by_depth = np.argsort(self.depth, kind="stable")
        bounds = np.searchsorted(self.depth[by_depth], np.arange(int(self.depth.max()) + 2))
        for d in range(int(self.depth.max()), 0, -1):
            idx = by_depth[bounds[d]:bounds[d + 1]]
            p = self.parent[idx]
            np.add.at(self.tree_alloc, p, self.tree_alloc[idx])
            np.add.at(self.tree_size, p, self.tree_size[idx])
            np.add.at(self.files, p, self.files[idx])
            np.add.at(self.folders, p, self.folders[idx] + is_dir[idx])
        self.order = np.lexsort((-self.tree_alloc, self.parent))
        sp = self.parent[self.order]
        ids = np.arange(n)
        self.cs = np.searchsorted(sp, ids, "left")
        self.ce = np.searchsorted(sp, ids, "right")
        self.row = np.zeros(n, dtype=np.int64)
        self.row[self.order] = np.arange(n) - self.cs[np.maximum(sp, 0)]
        self.row[self.root] = 0
        cat_of = np.array([_CAT_OF_EXT.get(e, OTHER) for e in self.exts], dtype=np.uint8)
        self.cat = cat_of[self.ext]
        self.cat[(self.flags & F_SYSTEM) != 0] = SYSTEM
        self._gone = {}

    # ---------- reading ----------
    def __len__(self):
        return len(self.parent)

    def children(self, i):
        return self.order[self.cs[i]:self.ce[i]]

    def is_dir(self, i):
        return bool(self.flags[i] & F_DIR)

    def name(self, i):
        return self.root_path if i == self.root else self.names[i]

    def path(self, i):
        """Full path, or None for pseudo rows (NTFS metadata, orphans, hidden space)."""
        parts = []
        while i != self.root:
            if i < 0 or self.flags[i] & F_PSEUDO:
                return None
            parts.append(self.names[i])
            i = int(self.parent[i])
        return os.path.join(self.root_path, *reversed(parts))

    def ancestors(self, i):
        """[root, ..., i]"""
        out = [i]
        while out[-1] != self.root and self.parent[out[-1]] >= 0:
            out.append(int(self.parent[out[-1]]))
        return out[::-1]

    @property
    def total_files(self):
        return int(self.files[self.root])

    def _live_files(self):
        return ((self.flags & (F_DIR | F_GONE | F_PSEUDO)) == 0)

    def largest(self, n=1000):
        idx = np.nonzero(self._live_files())[0]
        if len(idx) > n:
            idx = idx[np.argpartition(-self.alloc[idx], n)[:n]]
        return idx[np.argsort(-self.alloc[idx], kind="stable")]

    def types(self):
        """[(category, bytes, files, [(ext, bytes, files)])] largest first."""
        m = self._live_files()
        e, a = self.ext[m], self.alloc[m]
        by_ext = np.bincount(e, weights=a, minlength=len(self.exts))
        cnt_ext = np.bincount(e, minlength=len(self.exts))
        out = []
        for c, name in enumerate(CATEGORIES):
            cm = self.cat[m] == c
            if not cm.any():
                continue
            tot = int(a[cm].sum())
            if c == SYSTEM:   # system files go by attribute, not extension
                exts = [("", tot, int(cm.sum()))]
            else:
                ids = np.unique(e[cm])
                exts = sorted(((self.exts[x], int(by_ext[x]), int(cnt_ext[x])) for x in ids),
                              key=lambda t: -t[1])
            out.append((name, tot, int(cm.sum()), exts))
        out.sort(key=lambda t: -t[1])
        return out

    def search(self, query, limit=1000):
        """Items matching every term: words in the name, *.ext, >100MB, <1GB."""
        m = (self.flags & (F_GONE | F_PSEUDO)) == 0
        m[self.root] = False
        words = []
        for t in query.lower().split():
            if t.startswith("*."):
                want = {i for i, x in enumerate(self.exts) if x == t[1:]}
                m &= np.isin(self.ext, list(want)) & ((self.flags & F_DIR) == 0)
            elif t[0] in "<>" and parse_size(t[1:]) is not None:
                v = parse_size(t[1:])
                m &= (self.tree_alloc >= v) if t[0] == ">" else (self.tree_alloc <= v)
            else:
                words.append(t)
        idx = np.nonzero(m)[0]
        if words:
            names = self.names
            idx = np.array([i for i in idx.tolist() if all(w in names[i].lower() for w in words)],
                           dtype=np.int64)
        if not len(idx):
            return idx
        idx = idx[np.argsort(-self.tree_alloc[idx], kind="stable")]
        return idx[:limit]

    # ---------- changes after a cleanup ----------
    def remove(self, i):
        """Item moved to the Recycle Bin: subtract it from every folder above it."""
        if i in self._gone or i == self.root:
            return
        d = (int(self.tree_alloc[i]), int(self.tree_size[i]), int(self.files[i]),
             int(self.folders[i]) + self.is_dir(i))
        self._gone[i] = d
        self._shift(i, -1, d)
        self.flags[i] |= F_GONE

    def restore(self, i):
        d = self._gone.pop(i, None)
        if d is not None:
            self._shift(i, 1, d)
            self.flags[i] &= ~np.uint8(F_GONE)

    def _shift(self, i, sign, d):
        for a in self.ancestors(i)[:-1]:
            self.tree_alloc[a] += sign * d[0]
            self.tree_size[a] += sign * d[1]
            self.files[a] += sign * d[2]
            self.folders[a] += sign * d[3]

    def find(self, path):
        """Item for a full path under this location, or None."""
        rel = os.path.relpath(path, self.root_path)
        if rel.startswith(".."):
            return None
        i = self.root
        for part in [] if rel == "." else re.split(r"[\\/]", rel):
            low = part.lower()
            i = next((int(c) for c in self.children(i) if self.names[c].lower() == low), None)
            if i is None:
                return None
        return i

    # ---------- duplicate finder ----------
    def file_infos(self, roots, min_size, exclude_dirs):
        """FileInfo for files >= min_size under the chosen roots (the duplicate scan)."""
        keys = [os.path.normcase(r).rstrip("\\/") + os.sep for r in roots]
        whole = os.path.normcase(self.root_path).rstrip("\\/") + os.sep in keys
        prefix = {self.root: self.root_path.rstrip("\\/") + os.sep}
        inside = {}

        def dir_prefix(d):
            chain = []
            while d not in prefix:
                if d < 0 or self.flags[d] & F_PSEUDO or len(chain) > 4096:
                    prefix[d] = None
                    break
                chain.append(d)
                d = int(self.parent[d])
            res = prefix[d]
            for c in reversed(chain):
                if res is not None:
                    nm = self.names[c]
                    res = None if nm.lower() in exclude_dirs else res + nm + os.sep
                prefix[c] = res
            return res

        m = ((self.flags & (F_DIR | F_PSEUDO | F_CLOUD)) == 0) & (self.size >= min_size)
        for i in np.nonzero(m)[0].tolist():
            p = int(self.parent[i])
            pre = dir_prefix(p)
            if pre is None:
                continue
            if not whole:
                ok = inside.get(p)
                if ok is None:
                    low = os.path.normcase(pre)
                    ok = inside[p] = any(low.startswith(k) for k in keys)
                if not ok:
                    continue
            yield FileInfo(pre + self.names[i], int(self.size[i]), float(self.mtime[i]))


_SIZE = re.compile(r"^(\d+(?:[.,]\d+)?)\s*(b|kb|mb|gb|tb)?$")


def parse_size(text):
    m = _SIZE.match(text.strip().lower())
    if not m:
        return None
    mult = {"b": 1, "kb": 1 << 10, "mb": 1 << 20, "gb": 1 << 30, "tb": 1 << 40}[m.group(2) or "b"]
    return int(float(m.group(1).replace(",", ".")) * mult)


def cluster_size(root):
    if IS_WIN:
        import ctypes
        spc, bps = ctypes.c_ulong(), ctypes.c_ulong()
        if ctypes.windll.kernel32.GetDiskFreeSpaceW(ctypes.c_wchar_p(root), ctypes.byref(spc),
                                                    ctypes.byref(bps), None, None):
            return spc.value * bps.value or 4096
        return 4096
    try:
        return os.statvfs(root).f_bsize or 4096
    except (OSError, AttributeError):
        return 4096


def walk(root, stop, progress, threads=8):
    """Folder walk with several threads (scandir releases the GIL). Sizes on disk are exact
    where the OS reports blocks, otherwise rounded up to the cluster size."""
    b = Builder()
    b.add(None, -1, root, F_DIR, 0, 0, 0.0)
    cs = cluster_size(root)
    q = queue.Queue()
    q.put((0, root))
    lock = threading.Lock()
    errors = [0]

    def entry_row(e):
        st = e.stat(follow_symlinks=False)
        attrs = getattr(st, "st_file_attributes", 0)
        fl = ((F_HIDDEN if attrs & FILE_ATTRIBUTE_HIDDEN else 0)
              | (F_SYSTEM if attrs & FILE_ATTRIBUTE_SYSTEM else 0))
        if e.is_dir(follow_symlinks=False):
            return e.name, F_DIR | fl, 0, 0, st.st_mtime
        size = st.st_size
        if attrs & CLOUD_ONLY:
            return e.name, fl | F_CLOUD, 0, size, st.st_mtime
        blocks = getattr(st, "st_blocks", None)
        alloc = blocks * 512 if blocks is not None else -(-size // cs) * cs
        return e.name, fl, alloc, size, st.st_mtime

    def work():
        while True:
            item = q.get()
            if item is None:
                q.task_done()
                return
            pid, path = item
            rows = []
            if not stop.is_set():
                try:
                    with os.scandir(path) as it:
                        for e in it:
                            try:
                                if is_link(e):
                                    continue
                                rows.append((e.path,) + entry_row(e))
                            except OSError:
                                errors[0] += 1
                except OSError:
                    errors[0] += 1
            with lock:
                for full, name, fl, alloc, size, mt in rows:
                    i = b.add(None, pid, name, fl, alloc, size, mt)
                    if fl & F_DIR:
                        q.put((i, full))
            q.task_done()

    pool = [threading.Thread(target=work, daemon=True) for _ in range(threads)]
    for t in pool:
        t.start()
    while q.unfinished_tasks:
        progress(None, len(b))
        time.sleep(0.1)
    for _ in pool:
        q.put(None)
    for t in pool:
        t.join()
    if stop.is_set():
        raise Cancelled()
    used = shutil.disk_usage(root).used if _is_drive_root(root) else 0
    ix = SpaceIndex(b, 0, root, "walk", used)
    ix.errors = errors[0]
    return ix


def _is_drive_root(path):
    drv, rest = os.path.splitdrive(path)
    return bool(drv) and rest in ("", "\\", "/")


def map_location(root, fast, stop, progress):
    """SpaceIndex for a drive or folder. Whole NTFS drives use the MFT when we are admin."""
    root = os.path.abspath(root)
    if fast and IS_WIN and _is_drive_root(root):
        from .mft import read_mft
        from .winapi import fs_name, is_admin
        drv = os.path.splitdrive(root)[0].upper()
        if is_admin() and fs_name(drv + "\\") == "NTFS":
            try:
                ix = read_mft(r"\\.\%s" % drv, drv + "\\", stop, progress,
                              shutil.disk_usage(root).used)
                ix.errors = 0
                return ix
            except OSError:
                pass                       # unusual layout or read error: walk instead
    return walk(root, stop, progress)
