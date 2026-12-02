"""Grouping by name / size / content and the full scan pipeline."""

import os
import re
import time
from collections import defaultdict

from .common import Group
from .hashing import Hasher
from .risk import annotate
from .scan import collect_files

# "photo - Copy.jpg", "photo - Copie (2).jpg", "photo (1).jpg" -> "photo.jpg"
_SUFFIX_RE = re.compile(
    r"(?:\s*-\s*(?:copy|copie|copiere|kopie)(?:\s*\(\d+\))?|\s*\(\d+\))$",
    re.IGNORECASE)
_PREFIX_RE = re.compile(r"^(?:copy of|copie a lui|copie a)\s+", re.IGNORECASE)


def name_key(filename, ignore_copy_suffix):
    stem, ext = os.path.splitext(filename)
    if ignore_copy_suffix:
        original = stem
        stem = _PREFIX_RE.sub("", stem)
        prev = None
        while prev != stem:
            prev = stem
            stem = _SUFFIX_RE.sub("", stem)
        if not stem.strip():
            stem = original
    return (stem.strip() + ext).lower()


def cluster_by_size(files, tolerance_pct):
    """Împarte fișierele cu același nume în grupuri de mărime apropiată."""
    files = sorted(files, key=lambda f: f.size)
    clusters, cur = [], [files[0]]
    for f in files[1:]:
        base = cur[0].size
        if f.size - base <= base * tolerance_pct / 100.0:
            cur.append(f)
        else:
            clusters.append(cur)
            cur = [f]
    clusters.append(cur)
    return [c for c in clusters if len(c) >= 2]
def make_title(files):
    names = []
    for f in files:
        n = os.path.basename(f.path)
        if n not in names:
            names.append(n)
    if len(names) == 1:
        return names[0]
    extra = len(names) - 1
    return f"{names[0]}   (+{extra} other name{'' if extra == 1 else 's'})"


def run_scan(roots, opts, stop, emit):
    stats = {"files": 0, "errors": 0, "cloud": 0, "mft": []}
    started = time.monotonic()
    groups = []

    if opts.mode == "content":
        by_size = defaultdict(list)
        for f in collect_files(roots, opts, stop, emit, stats):
            by_size[f.size].append(f)
        emit("phase", "group")
        candidates = [lst for lst in by_size.values() if len(lst) >= 2]
        del by_size
        emit("candidates", sum(len(lst) for lst in candidates))
        emit("phase", "verify")
        hasher = Hasher(stop, emit, sum(f.size for lst in candidates for f in lst))
        for lst in candidates:
            for s in hasher.identical_sets(lst):
                groups.append(Group(make_title(s), "identic", s))
        stats["errors"] += hasher.errors

    else:
        by_name = defaultdict(list)
        for f in collect_files(roots, opts, stop, emit, stats):
            by_name[name_key(os.path.basename(f.path), opts.ignore_copy_suffix)].append(f)
        emit("phase", "group")
        clusters = []
        for lst in by_name.values():
            if len(lst) >= 2:
                clusters.extend(cluster_by_size(lst, opts.tolerance_pct))
        del by_name
        emit("candidates", sum(len(c) for c in clusters))

        if not opts.verify_hash:
            for c in clusters:
                kind = "egal" if c[0].size == c[-1].size else "apropiat"
                groups.append(Group(make_title(c), kind, c))
        else:
            emit("phase", "verify")
            plan, total = [], 0
            for c in clusters:
                by_size = defaultdict(list)
                for f in c:
                    by_size[f.size].append(f)
                same = [lst for lst in by_size.values() if len(lst) >= 2]
                total += sum(f.size for lst in same for f in lst)
                plan.append((c, same))
            hasher = Hasher(stop, emit, total)
            for c, same in plan:
                ident = []
                for lst in same:
                    ident.extend(hasher.identical_sets(lst))
                in_ident = {id(f) for s in ident for f in s}
                for s in ident:
                    groups.append(Group(make_title(s), "identic", s))
                rest = [f for f in c if id(f) not in in_ident]
                if len(rest) >= 2:
                    groups.append(Group(make_title(rest), "diferit", rest))
            stats["errors"] += hasher.errors

    annotate(groups)
    groups.sort(key=lambda g: g.wasted, reverse=True)
    stats["elapsed"] = time.monotonic() - started
    return groups, stats


def verify_groups(groups, stop, emit):
    """Hashes name-and-size groups so they can be confirmed before a cleanup.
    Returns new groups: identical sets become "identic", the rest "diferit"."""
    plan, total = [], 0
    for g in groups:
        by_size = defaultdict(list)
        for f in g.files:
            by_size[f.size].append(f)
        same = [lst for lst in by_size.values() if len(lst) >= 2]
        total += sum(f.size for lst in same for f in lst)
        plan.append((g, same))
    hasher = Hasher(stop, emit, total)
    out = []
    for g, same in plan:
        ident = []
        for lst in same:
            ident.extend(hasher.identical_sets(lst))
        in_ident = {id(f) for s in ident for f in s}
        for s in ident:
            out.append(Group(make_title(s), "identic", s))
        rest = [f for f in g.files if id(f) not in in_ident]
        if len(rest) >= 2:
            out.append(Group(make_title(rest), "diferit", rest))
    annotate(out)
    return out
