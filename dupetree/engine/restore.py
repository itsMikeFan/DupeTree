"""Restore files from the Windows Recycle Bin by reading its $I index files.

Each deleted file sits in <drive>:\\$Recycle.Bin\\<user SID>\\ as a pair:
  $Ixxxxxx.ext  small index: version, size, deletion time, original path
  $Rxxxxxx.ext  the file content itself
Restoring = moving $R back to the original path and removing $I. This is what
Explorer's "Restore" does, without needing COM or localized verb names.
"""

import os
import struct

_EPOCH_DIFF = 116444736000000000


def parse_index(data):
    """(original_path, size, deleted_unix_time) from the bytes of a $I file, or None."""
    if len(data) < 24:
        return None
    version, size, ft = struct.unpack_from("<qqq", data, 0)
    if version == 1:                       # Windows Vista to 8.1: fixed 260 chars
        raw = data[24:24 + 520]
    elif version == 2:                     # Windows 10 and 11: length-prefixed
        if len(data) < 28:
            return None
        n = struct.unpack_from("<i", data, 24)[0]
        raw = data[28:28 + 2 * n]
    else:
        return None
    path = raw.decode("utf-16-le", "replace").split("\0", 1)[0]
    if not path:
        return None
    return path, size, (ft - _EPOCH_DIFF) / 1e7


def bin_folders(drive_root):
    """The per-user Recycle Bin folders on a drive that this user can read."""
    base = os.path.join(drive_root, "$Recycle.Bin")
    out = []
    try:
        with os.scandir(base) as it:
            for e in it:
                if e.is_dir(follow_symlinks=False):
                    try:
                        os.listdir(e.path)
                        out.append(e.path)
                    except OSError:
                        pass
    except OSError:
        pass
    return out


def find_entries(paths, since=0.0, drive_of=None):
    """Maps original path -> ($I path, $R path) for recycled items deleted at or after
    `since` (unix time). Picks the newest entry when a path was recycled several times."""
    drive_of = drive_of or (lambda p: os.path.splitdrive(p)[0] + "\\")
    wanted = {os.path.normcase(p): p for p in paths}
    drives = {drive_of(p) for p in paths}
    found = {}
    for drive in drives:
        for folder in bin_folders(drive):
            try:
                names = os.listdir(folder)
            except OSError:
                continue
            for name in names:
                if not name.startswith("$I"):
                    continue
                ipath = os.path.join(folder, name)
                try:
                    with open(ipath, "rb") as fh:
                        info = parse_index(fh.read(4096))
                except OSError:
                    continue
                if not info or info[2] < since - 5:
                    continue
                orig = wanted.get(os.path.normcase(info[0]))
                if orig is None:
                    continue
                rpath = os.path.join(folder, "$R" + name[2:])
                prev = found.get(orig)
                if os.path.lexists(rpath) and (prev is None or prev[2] < info[2]):
                    found[orig] = (ipath, rpath, info[2])
    return {k: (v[0], v[1]) for k, v in found.items()}


def restore(paths, since=0.0, drive_of=None):
    """Restores the given original paths. Returns (restored, missing, failed) lists."""
    entries = find_entries(paths, since, drive_of)
    restored, missing, failed = [], [], []
    for p in paths:
        e = entries.get(p)
        if e is None:
            missing.append(p)
            continue
        ipath, rpath = e
        target = p
        if os.path.lexists(target):                 # never overwrite: keep both
            stem, ext = os.path.splitext(p)
            n = 1
            while os.path.lexists(target):
                target = f"{stem} (restored{'' if n == 1 else ' ' + str(n)}){ext}"
                n += 1
        try:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            os.replace(rpath, target)
        except OSError:
            failed.append(p)
            continue
        try:
            os.remove(ipath)
        except OSError:
            pass
        restored.append(target)
    return restored, missing, failed
