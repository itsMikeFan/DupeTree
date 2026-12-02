"""Results state shared by the screens: groups, filters, keepers, the cleanup basket.
No Qt imports, so the rules can be unit tested."""

import os
import re

from .engine.common import FILE_TYPES

FILTER_TYPES = FILE_TYPES
KEEP_RULES = ("oldest", "newest", "shortest", "longest")
BIG_BYTES, BIG_COUNT = 10 * 1024 ** 3, 10_000      # Space Map items that need one more confirmation


def ext(path):
    return os.path.splitext(path)[1].lower()


_DRIVE = re.compile(r"^([A-Za-z]:)|^(\\\\[^\\/]+[\\/][^\\/]+)")


def drive(path):
    """"C:" for "C:\\x", the share for UNC paths, "/" otherwise (works on any OS)."""
    m = _DRIVE.match(path)
    if not m:
        return "/"
    return m.group(1).upper() if m.group(1) else m.group(2)


class Session:
    def __init__(self):
        self.groups = []
        self.stats = {}
        self.roots = []
        self.mode = "name"
        self.scan_id = None
        self.keep_rule = "oldest"
        self.preferred_drive = None          # e.g. "C:" overrides keep_rule when present
        self.keeper = {}                     # id(group) -> FileInfo
        self.checked = {}                    # id(FileInfo) -> (FileInfo, group)
        self.unlocked = set()                # id(group) the user allowed despite risk
        self.lock_risky = True
        self.filters = dict(kinds={"identic", "egal", "apropiat", "diferit"}, hide_risky=False,
                            min_bytes=0, type=None, drive=None, text="")
        self.sort = "size"
        self.last_cleanup = None             # [(group, FileInfo)] for undo

    # ---------- loading ----------
    def set_results(self, groups, stats, roots, mode, scan_id=None):
        self.groups, self.stats, self.roots, self.mode, self.scan_id = groups, stats, roots, mode, scan_id
        for g in groups:
            g.files.sort(key=lambda f: f.mtime)
        self.checked.clear()
        self.unlocked.clear()
        self.last_cleanup = None
        self.apply_keep_rule()

    # ---------- keepers ----------
    def _pick(self, g):
        files = g.files
        if self.preferred_drive:
            on = [f for f in files if drive(f.path) == self.preferred_drive]
            if on:
                files = on
        if self.keep_rule == "newest":
            return max(files, key=lambda f: f.mtime)
        if self.keep_rule == "shortest":
            return min(files, key=lambda f: (len(f.path), f.mtime))
        if self.keep_rule == "longest":
            return max(files, key=lambda f: (len(f.path), -f.mtime))
        return min(files, key=lambda f: f.mtime)

    def apply_keep_rule(self, rule=None, preferred_drive=False):
        if rule:
            self.keep_rule = rule
        if preferred_drive is not False:
            self.preferred_drive = preferred_drive
        for g in self.groups:
            self.set_keeper(g, self._pick(g))

    def set_keeper(self, g, f):
        self.keeper[id(g)] = f
        self.checked.pop(id(f), None)        # the keeper is never in the basket

    def keep_label(self):
        from .i18n import tr
        base = {"oldest": "oldest", "newest": "newest", "shortest": "shortest path",
                "longest": "longest path"}[self.keep_rule]
        if self.preferred_drive:
            return tr("on {drive}", drive=self.preferred_drive)
        return tr(base)

    def is_keeper(self, g, f):
        return self.keeper.get(id(g)) is f

    # ---------- locking ----------
    def locked(self, g):
        return self.lock_risky and g.risk is not None and id(g) not in self.unlocked

    def unlock(self, g):
        self.unlocked.add(id(g))

    # ---------- basket ----------
    def can_check(self, g, f):
        return not self.is_keeper(g, f) and not self.locked(g)

    def toggle(self, g, f):
        if id(f) in self.checked:
            del self.checked[id(f)]
            return True
        if not self.can_check(g, f):
            return False
        self.checked[id(f)] = (f, g)
        return True

    def add_space_item(self, path, size, mtime, risk=None, count=1):
        """A file or folder picked on Space Map: a one-item group of kind "space".
        Returns False when it is already in the basket."""
        from .engine.common import FileInfo, Group
        if any(f.path == path for f, _ in self.checked.values()):
            return False
        f = FileInfo(path, size, mtime)
        g = Group(re.split(r"[\\/]", path.rstrip("\\/"))[-1] or path, "space", [f])
        g.risk, g.count = risk, count
        self.checked[id(f)] = (f, g)
        return True

    def is_checked(self, f):
        return id(f) in self.checked

    def clear_basket(self):
        self.checked.clear()

    def basket(self):
        return list(self.checked.values())

    def basket_bytes(self):
        return sum(f.size for f, _ in self.checked.values())

    def smart_select(self, groups, include_likely=False):
        """Checks every non-keeper in identical (and optionally same-name-and-size) groups
        that are not locked. Never touches different-content or similar-size groups."""
        ok = {"identic", "egal"} if include_likely else {"identic"}
        n = 0
        for g in groups:
            if g.kind not in ok or self.locked(g):
                continue
            for f in g.files:
                if not self.is_keeper(g, f) and id(f) not in self.checked:
                    self.checked[id(f)] = (f, g)
                    n += 1
        return n

    # ---------- filtering ----------
    def visible_groups(self):
        fl = self.filters
        text = fl["text"].lower().strip()
        types = FILTER_TYPES.get(fl["type"]) if fl["type"] not in (None, "other") else None
        all_types = set().union(*FILTER_TYPES.values())
        out = []
        for g in self.groups:
            if g.kind not in fl["kinds"]:
                continue
            if fl["hide_risky"] and g.risk:
                continue
            if g.wasted < fl["min_bytes"]:
                continue
            e = ext(g.files[0].path)
            if types is not None and e not in types:
                continue
            if fl["type"] == "other" and e in all_types:
                continue
            if fl["drive"] and not any(drive(f.path) == fl["drive"] for f in g.files):
                continue
            if text and text not in g.title.lower():
                continue
            out.append(g)
        if self.sort == "name":
            out.sort(key=lambda g: g.title.lower())
        elif self.sort == "copies":
            out.sort(key=lambda g: (-len(g.files), -g.wasted))
        # "size": groups already sorted by wasted
        return out

    # ---------- summaries ----------
    def reclaimable(self, confirmed_only=True):
        return sum(g.wasted for g in self.groups if g.kind == "identic" or not confirmed_only)

    def by_drive(self):
        """Reclaimable bytes per drive in identical groups (all copies but the keeper)."""
        out = {}
        for g in self.groups:
            if g.kind != "identic":
                continue
            k = self.keeper.get(id(g))
            for f in g.files:
                if f is not k:
                    out[drive(f.path)] = out.get(drive(f.path), 0) + f.size
        return sorted(out.items())

    # ---------- review ----------
    def review(self):
        """Basket grouped by group with the warnings the Review gate shows."""
        by_group = {}
        for f, g in self.checked.values():
            by_group.setdefault(id(g), (g, []))[1].append(f)
        items = list(by_group.values())
        items.sort(key=lambda gf: -sum(f.size for f in gf[1]))
        warn = dict(
            no_copy=[g for g, fs in items if len(fs) >= len(g.files) and g.kind != "space"],
            space=[g for g, fs in items if g.kind == "space"],
            big=[g for g, fs in items if g.kind == "space"
                 and (fs[0].size >= BIG_BYTES or getattr(g, "count", 1) >= BIG_COUNT)],
            unverified=[g for g, fs in items if g.kind in ("egal", "apropiat")],
            different=[g for g, fs in items if g.kind == "diferit"],
            risky=[g for g, fs in items if g.risk],
        )
        return items, warn

    def remove_from_basket(self, groups):
        ids = {id(g) for g in groups}
        for k, (f, g) in list(self.checked.items()):
            if id(g) in ids:
                del self.checked[k]

    def keep_one(self, groups):
        for g in groups:
            k = self.keeper.get(id(g)) or g.files[0]
            self.set_keeper(g, k)

    def replace_groups(self, old, new):
        """After verifying: swap the old groups for the hashed result, keep checks on
        files that are still in an identical group."""
        old_ids = {id(g) for g in old}
        checked_files = {id(f) for f, g in self.checked.values() if id(g) in old_ids}
        self.remove_from_basket(old)
        self.groups = [g for g in self.groups if id(g) not in old_ids] + new
        self.groups.sort(key=lambda g: g.wasted, reverse=True)
        for g in new:
            g.files.sort(key=lambda f: f.mtime)
            self.set_keeper(g, self._pick(g))
            if g.kind == "identic":
                for f in g.files:
                    if id(f) in checked_files and self.can_check(g, f):
                        self.checked[id(f)] = (f, g)

    def remove_files(self, removed):
        """removed: [(FileInfo, group)] that are gone from disk."""
        self.last_cleanup = list(removed)
        for f, g in removed:
            self.checked.pop(id(f), None)
            g.files = [x for x in g.files if x is not f]
        dead = {id(g) for g in self.groups if len(g.files) < 2}
        self.groups = [g for g in self.groups if id(g) not in dead]

    def restore_files(self, pairs):
        """Puts restored files back into their groups (undo)."""
        for f, g in pairs:
            if f not in g.files:
                g.files.append(f)
                g.files.sort(key=lambda x: x.mtime)
            if g not in self.groups and len(g.files) >= 2:
                self.groups.append(g)
        self.groups.sort(key=lambda g: g.wasted, reverse=True)
