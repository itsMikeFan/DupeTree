"""Two-pass content hashing: first/last 64 KB, then full BLAKE2b on matches."""

import hashlib
import os
import time
from collections import defaultdict

from .common import CLOUD_ONLY, Cancelled


class Hasher:
    EDGE = 64 * 1024        # cât citim de la început și de la sfârșit în prima trecere
    CHUNK = 1024 * 1024

    def __init__(self, stop, emit, total):
        self.stop = stop
        self.emit = emit
        self.total = total
        self.done = 0
        self.errors = 0
        self._last = 0.0

    def _check(self):
        if self.stop.is_set():
            raise Cancelled()

    def _credit(self, n):
        self.done += n
        now = time.monotonic()
        if now - self._last > 0.1:
            self._last = now
            self.emit("hash", (self.done, self.total))

    def partial(self, f):
        # Cloud-only files are not opened: reading them would download them from OneDrive.
        if getattr(os.stat(f.path), "st_file_attributes", 0) & CLOUD_ONLY:
            raise OSError("cloud-only file")
        h = hashlib.blake2b(digest_size=20)
        with open(f.path, "rb") as fh:
            if f.size <= 2 * self.EDGE:
                h.update(fh.read())
            else:
                h.update(fh.read(self.EDGE))
                fh.seek(-self.EDGE, os.SEEK_END)
                h.update(fh.read(self.EDGE))
        return h.digest()

    def full(self, f):
        h = hashlib.blake2b(digest_size=20)
        with open(f.path, "rb") as fh:
            while True:
                self._check()
                chunk = fh.read(self.CHUNK)
                if not chunk:
                    break
                h.update(chunk)
                self._credit(len(chunk))
        return h.digest()

    def identical_sets(self, files):
        """files au toți aceeași mărime; întoarce listele de fișiere identice."""
        by_partial = defaultdict(list)
        for f in files:
            self._check()
            try:
                by_partial[self.partial(f)].append(f)
            except OSError:
                self.errors += 1
                self._credit(f.size)
        small = files[0].size <= 2 * self.EDGE   # hash-ul parțial e deja complet
        result = []
        for grp in by_partial.values():
            if len(grp) < 2 or small:
                for f in grp:
                    self._credit(f.size)
                if len(grp) >= 2:
                    result.append(grp)
                continue
            by_full = defaultdict(list)
            for f in grp:
                before = self.done
                try:
                    by_full[self.full(f)].append(f)
                except OSError:
                    self.errors += 1
                    self._credit(max(0, f.size - (self.done - before)))
            result.extend(g for g in by_full.values() if len(g) >= 2)
        return result
