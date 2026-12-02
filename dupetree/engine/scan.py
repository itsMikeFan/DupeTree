"""Folder walking and per-drive choice between MFT and normal scan."""

import os
import time
from collections import defaultdict

from .common import (IS_WIN, CLOUD_ONLY, IO_REPARSE_TAG_MOUNT_POINT,
                     IO_REPARSE_TAG_SYMLINK, Cancelled, FileInfo)
from .mft import read_mft, mft_file_infos
from .winapi import is_admin, fs_name


def normalize_roots(roots):
    """Elimină locațiile duble și pe cele aflate în interiorul altora
    (altfel același fișier ar apărea ca „duplicat” al lui însuși)."""
    norm = []
    for r in roots:
        p = os.path.abspath(r)
        if p not in norm:
            norm.append(p)

    def key(p):
        return os.path.normcase(p).rstrip("\\/") + os.sep

    keep = []
    for p in norm:
        if not any(q != p and key(p).startswith(key(q)) and key(p) != key(q) for q in norm):
            keep.append(p)
    return keep


def _is_link(entry):
    try:
        if entry.is_symlink():
            return True
        is_junction = getattr(entry, "is_junction", None)  # Python 3.12+
        if is_junction is not None and is_junction():
            return True
        if IS_WIN:
            st = entry.stat(follow_symlinks=False)
            if getattr(st, "st_reparse_tag", 0) in (IO_REPARSE_TAG_MOUNT_POINT,
                                                    IO_REPARSE_TAG_SYMLINK):
                return True
    except OSError:
        return True
    return False


def scan_files(roots, opts, stop, emit, stats):
    """Parcurge folderele și produce FileInfo pentru fișierele >= min_size."""
    last = 0.0
    for root in roots:
        stack = [root]
        while stack:
            if stop.is_set():
                raise Cancelled()
            folder = stack.pop()
            try:
                with os.scandir(folder) as it:
                    for e in it:
                        try:
                            if e.is_dir(follow_symlinks=False):
                                if e.name.lower() in opts.exclude_dirs or _is_link(e):
                                    continue
                                stack.append(e.path)
                            elif e.is_file(follow_symlinks=False):
                                st = e.stat(follow_symlinks=False)
                                stats["files"] += 1
                                if getattr(st, "st_file_attributes", 0) & CLOUD_ONLY:
                                    stats["cloud"] += 1
                                    continue
                                if st.st_size >= opts.min_size:
                                    yield FileInfo(e.path, st.st_size, st.st_mtime)
                        except OSError:
                            stats["errors"] += 1
            except OSError:
                stats["errors"] += 1
            now = time.monotonic()
            if now - last > 0.15:
                last = now
                emit("scan", (stats["files"], folder))


def collect_files(roots, opts, stop, emit, stats):
    """Alege pentru fiecare partiție metoda: MFT (rapid) sau parcurgere de foldere."""
    slow, by_drive = [], defaultdict(list)
    fast_ok = opts.fast and IS_WIN and is_admin()
    for r in roots:
        drive = os.path.splitdrive(r)[0]
        if fast_ok and len(drive) == 2 and fs_name(drive + "\\") == "NTFS":
            by_drive[drive.upper()].append(r)
        else:
            slow.append(r)
    for drive, drive_roots in by_drive.items():
        counted = stats["files"]
        try:
            dirs, files = read_mft(r"\\.\%s" % drive, opts.min_size, stop, emit, stats, drive)
        except OSError:
            stats["files"] = counted
            slow.extend(drive_roots)                 # nu merge MFT -> metoda normală
            continue
        stats["mft"].append(drive)
        yield from mft_file_infos(dirs, files, drive + "\\", drive_roots, opts.exclude_dirs)
    if slow:
        yield from scan_files(slow, opts, stop, emit, stats)
