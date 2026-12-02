#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
DupeTree — găsește fișiere duplicate pe toate hard-urile tale (Windows).

Rulare: instalează Python 3.8+ de pe python.org, apoi dublu-click pe dupetree.pyw.
Nu are nevoie de pachete suplimentare și nici de drepturi de administrator.

Cum caută:
  • „Nume + mărime”: grupează fișierele cu același nume (opțional ignorând sufixe
    ca „ - Copy”, „ - Copie”, „(1)”) și mărime egală sau apropiată (toleranță în %).
    Opțional verifică și conținutul prin hash, ca să știi sigur care sunt identice.
  • „Doar conținut”: găsește fișiere identice chiar dacă au nume diferite
    (grupează după mărime exactă, apoi compară prin hash).
Ștergerea se face doar în Recycle Bin, ca să poți reveni.
"""

import csv
import ctypes
import hashlib
import os
import queue
import re
import struct
import subprocess
import sys
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

IS_WIN = sys.platform == "win32"

# Atribute Windows pentru fișiere „doar în cloud” (OneDrive etc.). Citirea lor
# ar declanșa descărcarea, așa că le sărim.
FILE_ATTRIBUTE_OFFLINE = 0x1000
FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x40000
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x400000
CLOUD_ONLY = (FILE_ATTRIBUTE_OFFLINE | FILE_ATTRIBUTE_RECALL_ON_OPEN
              | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS)
# Junction-uri și symlink-uri spre foldere: le sărim, altfel am scana de două ori
# (sau la infinit).
IO_REPARSE_TAG_MOUNT_POINT = 0xA0000003
IO_REPARSE_TAG_SYMLINK = 0xA000000C

DEFAULT_EXCLUDES = ("$Recycle.Bin, System Volume Information, Windows, Program Files, "
                    "Program Files (x86), ProgramData, AppData, $WinREAgent")

KIND_LABELS = {
    "identic": "Identice (confirmat prin hash)",
    "egal": "Nume + mărime egală (neverificat)",
    "apropiat": "Nume + mărime apropiată (neverificat)",
    "diferit": "Același nume, conținut diferit",
}


# ----------------------------------------------------------------------------
# Logica de căutare (fără interfață)
# ----------------------------------------------------------------------------

class Cancelled(Exception):
    pass


class FileInfo:
    __slots__ = ("path", "size", "mtime")

    def __init__(self, path, size, mtime):
        self.path = path
        self.size = size
        self.mtime = mtime


class Group:
    def __init__(self, title, kind, files):
        self.title = title
        self.kind = kind
        self.files = files

    @property
    def wasted(self):
        """Spațiul eliberat dacă păstrezi o singură copie (cea mai mare)."""
        if len(self.files) < 2:
            return 0
        return sum(f.size for f in self.files) - max(f.size for f in self.files)


@dataclass
class Options:
    mode: str = "name"              # "name" sau "content"
    tolerance_pct: float = 0.0      # toleranța de mărime, în procente
    min_size: int = 100 * 1024      # fișierele mai mici sunt ignorate
    ignore_copy_suffix: bool = True
    verify_hash: bool = True
    exclude_dirs: set = field(default_factory=set)  # nume de foldere, lowercase
    fast: bool = False              # citește MFT direct pe partițiile NTFS (cere admin)


# „poza - Copy.jpg”, „poza - Copie (2).jpg”, „poza (1).jpg” -> „poza.jpg”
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


# ----------------------------------------------------------------------------
# Scanare rapidă: citim direct tabela MFT a partiției NTFS (ca WizTree).
# Un singur citit secvențial al MFT-ului în loc să deschidem fiecare folder.
# ----------------------------------------------------------------------------

_MFT_HDR = struct.Struct("<IHHQHHHHIIQ").unpack_from   # antetul unei înregistrări FILE
_ATTR_HDR = struct.Struct("<IIBBH").unpack_from        # tip, lungime, non-rezident, lungime nume
_RES_HDR = struct.Struct("<IH").unpack_from            # lungime valoare, offset valoare
_U16 = struct.Struct("<H").unpack_from
_U32 = struct.Struct("<I").unpack_from
_U64 = struct.Struct("<Q").unpack_from
_MASK48 = (1 << 48) - 1
_FILE_SIG = 0x454C4946          # "FILE"
_ROOT_REC = 5                   # folderul rădăcină
_EPOCH_DIFF = 116444736000000000  # FILETIME (1601) -> Unix (1970), în unități de 100 ns
MFT_CHUNK = 8 * 1024 * 1024


def _data_runs(b, pos, end):
    """Decodează lista de „data runs” -> [(lcn sau None dacă e sparse, nr. clustere)]."""
    runs, lcn = [], 0
    while pos < end and b[pos]:
        h = b[pos]
        ls, os_ = h & 0xF, h >> 4
        pos += 1
        length = int.from_bytes(b[pos:pos + ls], "little")
        pos += ls
        if os_:
            lcn += int.from_bytes(b[pos:pos + os_], "little", signed=True)
            pos += os_
            runs.append((lcn, length))
        else:
            runs.append((None, length))
    return runs


def _fixup(buf, off, rs):
    """Aplică „update sequence” (ultimii 2 octeți din fiecare bloc de 512)."""
    usa_off, usa_cnt = _U16(buf, off + 4)[0], _U16(buf, off + 6)[0]
    usn = buf[off + usa_off:off + usa_off + 2]
    for i in range(1, usa_cnt):
        p = off + (i << 9) - 2
        if p + 2 > off + rs or buf[p:p + 2] != usn:
            return False
        q = off + usa_off + (i << 1)
        buf[p:p + 2] = buf[q:q + 2]
    return True


def _parse_records(buf, usable, rs, first_recno, min_size, dirs, files, pending, ext, stats):
    for off in range(0, usable, rs):
        (sig, _uo, _uc, _lsn, _seq, _links, a_off, flags,
         _used, _alloc, base) = _MFT_HDR(buf, off)
        if sig != _FILE_SIG or not flags & 1:
            continue                                 # înregistrare goală sau ștearsă
        rn = first_recno + off // rs
        if rn < 24 and rn != _ROOT_REC:
            continue                                 # fișierele de sistem NTFS ($MFT, $LogFile…)
        if not _fixup(buf, off, rs):
            continue
        name, ns, parent, size, mtime, fattr = None, 9, 0, None, 0.0, 0
        p, end = off + a_off, off + rs
        while p + 16 <= end:
            atype, alen, nonres, nlen, _noff = _ATTR_HDR(buf, p)
            if atype == 0xFFFFFFFF or alen == 0:
                break
            if atype == 0x10 and not nonres:          # $STANDARD_INFORMATION
                v = p + _RES_HDR(buf, p + 0x10)[1]
                mtime = (_U64(buf, v + 8)[0] - _EPOCH_DIFF) / 1e7
                fattr = _U32(buf, v + 0x20)[0]
            elif atype == 0x30 and not nonres:        # $FILE_NAME
                v = p + _RES_HDR(buf, p + 0x10)[1]
                fns = buf[v + 0x41]
                if name is None or (ns == 2 and fns != 2):   # numele lung bate numele DOS 8.3
                    ln = buf[v + 0x40]
                    name = buf[v + 0x42:v + 0x42 + 2 * ln].decode("utf-16-le", "replace")
                    ns = fns
                    parent = _U64(buf, v)[0] & _MASK48
            elif atype == 0x80 and nlen == 0:          # $DATA nenumit = conținutul fișierului
                if nonres:
                    if _U64(buf, p + 0x10)[0] == 0:    # doar prima bucată are mărimea reală
                        size = _U64(buf, p + 0x30)[0]
                else:
                    size = _RES_HDR(buf, p + 0x10)[0]
            p += alen

        base &= _MASK48
        is_dir = flags & 2
        if base:                                      # înregistrare de extensie a altui fișier
            if name is not None or size is not None:
                ext.append((base, name, ns, parent, size))
            continue
        if is_dir:
            if rn == _ROOT_REC:
                dirs[rn] = (rn, "")
            elif name is not None:
                dirs[rn] = (parent, name)
            else:
                pending[rn] = [parent, name, ns, size, mtime, fattr, True]
            continue
        stats["files"] += 1
        if name is not None and size is not None:
            if size >= min_size and not fattr & CLOUD_ONLY:
                files.append((parent, name, size, mtime))
        else:
            pending[rn] = [parent, name, ns, size, mtime, fattr, False]


def read_mft(device, min_size, stop, emit, stats, label, chunk=MFT_CHUNK):
    """Citește MFT-ul unui volum. Întoarce (dirs, files):
    dirs = {nr_inregistrare: (parinte, nume)}, files = [(parinte, nume, mărime, mtime)]."""
    with open(device, "rb", buffering=0) as vol:
        boot = vol.read(512)
        if boot[3:11] != b"NTFS    ":
            raise OSError("partiția nu este NTFS")
        bps = _U16(boot, 0x0B)[0]
        spc = boot[0x0D]
        if spc > 0x80:
            spc = 1 << (256 - spc)
        cs = bps * spc
        cpr = struct.unpack_from("<b", boot, 0x40)[0]
        rs = cpr * cs if cpr > 0 else 1 << -cpr

        vol.seek(_U64(boot, 0x30)[0] * cs)
        rec0 = bytearray(vol.read(max(rs, cs)))
        if _U32(rec0, 0)[0] != _FILE_SIG or not _fixup(rec0, 0, rs):
            raise OSError("MFT ilizibil")
        runs, mft_size = None, 0
        p = _U16(rec0, 0x14)[0]
        while p + 16 <= rs:
            atype, alen, nonres, nlen, _ = _ATTR_HDR(rec0, p)
            if atype == 0xFFFFFFFF or alen == 0:
                break
            if atype == 0x80 and nlen == 0 and nonres:
                mft_size = _U64(rec0, p + 0x30)[0]
                runs = _data_runs(rec0, p + _U16(rec0, p + 0x20)[0], p + alen)
                break
            p += alen
        if not runs:
            raise OSError("nu găsesc datele MFT")
        # shortcut: un MFT extrem de fragmentat își ține restul listei de bucăți într-un
        # $ATTRIBUTE_LIST pe care nu-l citim; dacă se întâmplă, unele fișiere lipsesc.

        total = max(1, mft_size // rs)
        dirs, files, pending, ext = {}, [], {}, []
        buf = bytearray()
        recno, last = 0, 0.0
        for lcn, length in runs:
            if recno >= total:
                break
            if lcn is None:                           # bucată sparse: nu conține înregistrări
                recno += length * cs // rs
                buf.clear()
                continue
            pos, remaining = lcn * cs, length * cs
            while remaining > 0 and recno < total:
                if stop.is_set():
                    raise Cancelled()
                n = min(chunk, remaining)
                vol.seek(pos)
                data = vol.read(n)
                if not data:
                    break
                pos += n
                remaining -= n
                buf += data
                usable = min(len(buf) - len(buf) % rs, (total - recno) * rs)
                _parse_records(buf, usable, rs, recno, min_size, dirs, files, pending, ext, stats)
                recno += usable // rs
                del buf[:usable]
                now = time.monotonic()
                if now - last > 0.15:
                    last = now
                    emit("scan", (stats["files"], f"{label}  citesc MFT… {min(100, recno * 100 // total)}%"))

    # completăm fișierele ale căror nume/mărime stau în înregistrări de extensie
    for b, name, ns, parent, size in ext:
        e = pending.get(b)
        if e is None:
            continue
        if name is not None and (e[1] is None or (e[2] == 2 and ns != 2)):
            e[0], e[1], e[2] = parent, name, ns
        if size is not None and e[3] is None:
            e[3] = size
    for rn, (parent, name, _ns, size, mtime, fattr, is_dir) in pending.items():
        if name is None:
            continue
        if is_dir:
            dirs[rn] = (parent, name)
        elif size is not None and size >= min_size and not fattr & CLOUD_ONLY:
            files.append((parent, name, size, mtime))
    return dirs, files


def mft_file_infos(dirs, files, drive_root, roots, exclude_dirs):
    """Transformă rezultatul MFT în FileInfo cu căi complete, filtrat după locațiile alese."""
    drive_root = drive_root.rstrip("\\/") + "\\"
    keys = [os.path.normcase(r).rstrip("\\/") + "\\" for r in roots]
    whole = os.path.normcase(drive_root) in keys
    prefix = {_ROOT_REC: drive_root}
    inside = {}

    def dir_prefix(d):
        chain, cur, res = [], d, None
        while cur in dirs or cur in prefix:
            if cur in prefix:
                res = prefix[cur]
                break
            if len(chain) > 4096:                    # protecție la cicluri (MFT corupt)
                break
            chain.append(cur)
            cur = dirs[cur][0]
        for c in reversed(chain):
            if res is not None:
                nm = dirs[c][1]
                res = None if nm.lower() in exclude_dirs else res + nm + "\\"
            prefix[c] = res
        return prefix.get(d)

    for parent, name, size, mtime in files:
        pre = dir_prefix(parent)
        if pre is None:
            continue                                 # folder exclus sau orfan
        if not whole:
            ok = inside.get(parent)
            if ok is None:
                low = os.path.normcase(pre)
                ok = inside[parent] = any(low.startswith(k) for k in keys)
            if not ok:
                continue
        yield FileInfo(pre + name, size, mtime)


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
        # Nu deschidem fișiere „doar în cloud”: citirea lor le-ar descărca din OneDrive.
        if getattr(os.stat(f.path), "st_file_attributes", 0) & CLOUD_ONLY:
            raise OSError("fișier doar în cloud")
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


def make_title(files):
    names = []
    for f in files:
        n = os.path.basename(f.path)
        if n not in names:
            names.append(n)
    if len(names) == 1:
        return names[0]
    extra = len(names) - 1
    return f"{names[0]}   (+{extra} {'alt nume' if extra == 1 else 'alte nume'})"


def run_scan(roots, opts, stop, emit):
    stats = {"files": 0, "errors": 0, "cloud": 0, "mft": []}
    started = time.monotonic()
    groups = []

    if opts.mode == "content":
        by_size = defaultdict(list)
        for f in collect_files(roots, opts, stop, emit, stats):
            by_size[f.size].append(f)
        candidates = [lst for lst in by_size.values() if len(lst) >= 2]
        del by_size
        emit("phase", "Verific conținutul…")
        hasher = Hasher(stop, emit, sum(f.size for lst in candidates for f in lst))
        for lst in candidates:
            for s in hasher.identical_sets(lst):
                groups.append(Group(make_title(s), "identic", s))
        stats["errors"] += hasher.errors

    else:
        by_name = defaultdict(list)
        for f in collect_files(roots, opts, stop, emit, stats):
            by_name[name_key(os.path.basename(f.path), opts.ignore_copy_suffix)].append(f)
        clusters = []
        for lst in by_name.values():
            if len(lst) >= 2:
                clusters.extend(cluster_by_size(lst, opts.tolerance_pct))
        del by_name

        if not opts.verify_hash:
            for c in clusters:
                kind = "egal" if c[0].size == c[-1].size else "apropiat"
                groups.append(Group(make_title(c), kind, c))
        else:
            emit("phase", "Verific conținutul…")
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

    groups.sort(key=lambda g: g.wasted, reverse=True)
    stats["elapsed"] = time.monotonic() - started
    return groups, stats


# ----------------------------------------------------------------------------
# Funcții Windows
# ----------------------------------------------------------------------------

def list_drives():
    if not IS_WIN:
        return ["/"]
    drives = []
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    for i in range(26):
        if mask & (1 << i):
            root = f"{chr(65 + i)}:\\"
            # 2 = amovibil (stick, HDD extern pe USB), 3 = fix
            if ctypes.windll.kernel32.GetDriveTypeW(root) in (2, 3):
                drives.append(root)
    return drives


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def fs_name(root):
    """Sistemul de fișiere al partiției: „NTFS”, „exFAT”, „FAT32”…"""
    buf = ctypes.create_unicode_buffer(32)
    ok = ctypes.windll.kernel32.GetVolumeInformationW(
        ctypes.c_wchar_p(root), None, 0, None, None, None, buf, 32)
    return buf.value if ok else ""


def relaunch_as_admin(args):
    """Repornește aplicația cu drepturi de administrator (apare fereastra UAC)."""
    # ca .exe (PyInstaller) se repornește direct exe-ul; ca script, Python + calea scriptului
    script = [] if getattr(sys, "frozen", False) else [os.path.abspath(sys.argv[0])]
    params = subprocess.list2cmdline(script + list(args))
    return ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1) > 32


def send_to_recycle_bin(paths):
    """Mută fișierele în Recycle Bin. Dacă un disc nu are Recycle Bin
    (unele stick-uri), Windows întreabă înainte de ștergerea definitivă."""
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("wFunc", wintypes.UINT),
            ("pFrom", wintypes.LPCWSTR),
            ("pTo", wintypes.LPCWSTR),
            ("fFlags", ctypes.c_ushort),
            ("fAnyOperationsAborted", wintypes.BOOL),
            ("hNameMappings", ctypes.c_void_p),
            ("lpszProgressTitle", wintypes.LPCWSTR),
        ]

    FO_DELETE = 3
    FOF_SILENT = 0x0004
    FOF_NOCONFIRMATION = 0x0010
    FOF_ALLOWUNDO = 0x0040
    FOF_WANTNUKEWARNING = 0x4000

    buf = ctypes.create_unicode_buffer("\0".join(paths) + "\0\0")
    op = SHFILEOPSTRUCTW()
    op.hwnd = None
    op.wFunc = FO_DELETE
    op.pFrom = ctypes.cast(buf, wintypes.LPCWSTR)
    op.pTo = None
    op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_WANTNUKEWARNING
    return ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))


def open_in_explorer(path):
    if IS_WIN:
        subprocess.Popen(f'explorer /select,"{path}"')
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(path)])


# ----------------------------------------------------------------------------
# Formatare
# ----------------------------------------------------------------------------

def fmt_size(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}".replace(".", ",")
        n /= 1024


def fmt_int(n):
    return f"{n:,}".replace(",", ".")


def fmt_time(t):
    try:
        return datetime.fromtimestamp(t).strftime("%d.%m.%Y %H:%M")
    except (OSError, ValueError, OverflowError):
        return "?"


def shorten(s, n):
    return s if len(s) <= n else "…" + s[-(n - 1):]


# ----------------------------------------------------------------------------
# Interfața
# ----------------------------------------------------------------------------

class App(tk.Tk):
    MAX_GROUPS_SHOWN = 10000

    def __init__(self):
        super().__init__()
        self.title("DupeTree — fișiere duplicate")
        self.geometry("1200x760")
        self.minsize(980, 600)
        self.q = queue.Queue()
        self.stop_event = threading.Event()
        self.worker = None
        self.groups = []
        self.item_file = {}    # iid rând fișier -> FileInfo
        self.item_group = {}   # iid rând grup -> Group
        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._poll)

    # ---------- construire UI ----------
    def _build_ui(self):
        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        self.bold_font = tkfont.nametofont("TkDefaultFont").copy()
        self.bold_font.configure(weight="bold")
        pad = {"padx": 6, "pady": 3}

        top = ttk.Frame(self)
        top.pack(fill="x", padx=10, pady=(10, 4))

        loc = ttk.LabelFrame(top, text="Locații de scanat")
        loc.pack(side="left", fill="both", expand=True)
        self.roots_list = tk.Listbox(loc, height=6, selectmode="extended", activestyle="none")
        self.roots_list.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=6)
        btns = ttk.Frame(loc)
        btns.pack(side="left", fill="y", padx=6, pady=6)
        ttk.Button(btns, text="Adaugă folder…", command=self._add_folder).pack(fill="x")
        ttk.Button(btns, text="Adaugă toate partițiile", command=self._add_drives).pack(fill="x", pady=4)
        ttk.Button(btns, text="Elimină selectate", command=self._remove_roots).pack(fill="x")

        opt = ttk.LabelFrame(top, text="Opțiuni")
        opt.pack(side="left", fill="both", padx=(10, 0))
        self.mode = tk.StringVar(value="name")
        ttk.Label(opt, text="Caută după:").grid(row=0, column=0, sticky="w", **pad)
        ttk.Radiobutton(opt, text="Nume + mărime", variable=self.mode, value="name",
                        command=self._mode_changed).grid(row=0, column=1, sticky="w", **pad)
        ttk.Radiobutton(opt, text="Doar conținut (orice nume)", variable=self.mode, value="content",
                        command=self._mode_changed).grid(row=0, column=2, columnspan=2, sticky="w", **pad)

        ttk.Label(opt, text="Toleranță mărime (%):").grid(row=1, column=0, sticky="w", **pad)
        self.tol = tk.StringVar(value="0")
        self.tol_spin = ttk.Spinbox(opt, from_=0, to=50, increment=0.5, textvariable=self.tol, width=7)
        self.tol_spin.grid(row=1, column=1, sticky="w", **pad)
        ttk.Label(opt, text="Mărime minimă (MB):").grid(row=1, column=2, sticky="e", **pad)
        self.minmb = tk.StringVar(value="0.1")
        ttk.Spinbox(opt, from_=0, to=100000, increment=0.1, textvariable=self.minmb,
                    width=8).grid(row=1, column=3, sticky="w", **pad)

        self.ignore_copy = tk.BooleanVar(value=True)
        self.copy_chk = ttk.Checkbutton(
            opt, variable=self.ignore_copy,
            text="Ignoră sufixe de copiere („ - Copy”, „ - Copie”, „(1)”, „Copy of”)")
        self.copy_chk.grid(row=2, column=0, columnspan=4, sticky="w", **pad)
        self.verify = tk.BooleanVar(value=True)
        self.verify_chk = ttk.Checkbutton(
            opt, variable=self.verify,
            text="Verifică și conținutul prin hash (mai lent, dar sigur)")
        self.verify_chk.grid(row=3, column=0, columnspan=4, sticky="w", **pad)
        self.fast = tk.BooleanVar(value=IS_WIN)
        ttk.Checkbutton(opt, variable=self.fast,
                        text="Scanare rapidă NTFS (citește direct MFT, ca WizTree — cere administrator)"
                        ).grid(row=5, column=0, columnspan=4, sticky="w", **pad)

        ttk.Label(opt, text="Ignoră foldere:").grid(row=4, column=0, sticky="w", **pad)
        self.excludes = tk.StringVar(value=DEFAULT_EXCLUDES)
        ttk.Entry(opt, textvariable=self.excludes, width=58).grid(
            row=4, column=1, columnspan=3, sticky="we", **pad)

        act = ttk.Frame(self)
        act.pack(fill="x", padx=10, pady=4)
        self.start_btn = ttk.Button(act, text="▶  Pornește scanarea", command=self._start)
        self.start_btn.pack(side="left")
        self.stop_btn = ttk.Button(act, text="■  Oprește", command=self._stop, state="disabled")
        self.stop_btn.pack(side="left", padx=6)
        self.progress = ttk.Progressbar(act, mode="determinate", length=240, maximum=100)
        self.progress.pack(side="left", padx=6)
        self.status = tk.StringVar(value="Adaugă una sau mai multe locații și apasă „Pornește scanarea”.")
        ttk.Label(act, textvariable=self.status).pack(side="left", padx=6)

        mid = ttk.Frame(self)
        mid.pack(fill="both", expand=True, padx=10, pady=4)
        self.tree = ttk.Treeview(mid, columns=("size", "mtime", "folder"), selectmode="extended")
        self.tree.heading("#0", text="Nume")
        self.tree.heading("size", text="Mărime")
        self.tree.heading("mtime", text="Modificat")
        self.tree.heading("folder", text="Folder / tip grup")
        self.tree.column("#0", width=340, stretch=False)
        self.tree.column("size", width=150, anchor="e", stretch=False)
        self.tree.column("mtime", width=130, anchor="center", stretch=False)
        self.tree.column("folder", width=520, stretch=True)
        vs = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        hs = ttk.Scrollbar(mid, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vs.grid(row=0, column=1, sticky="ns")
        hs.grid(row=1, column=0, sticky="ew")
        mid.rowconfigure(0, weight=1)
        mid.columnconfigure(0, weight=1)
        self.tree.tag_configure("group", font=self.bold_font)
        self.tree.tag_configure("identic", foreground="#1a7f37")
        self.tree.tag_configure("egal", foreground="#0b5cad")
        self.tree.tag_configure("apropiat", foreground="#9a6700")
        self.tree.tag_configure("diferit", foreground="#9a6700")
        self.tree.bind("<Double-1>", self._on_double)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._update_selection_info())

        bot = ttk.Frame(self)
        bot.pack(fill="x", padx=10, pady=(4, 10))
        self.summary = tk.StringVar()
        ttk.Label(bot, textvariable=self.summary).pack(side="left")
        self.sel_info = tk.StringVar()
        ttk.Label(bot, textvariable=self.sel_info, foreground="#555").pack(side="left", padx=12)
        ttk.Button(bot, text="Exportă CSV…", command=self._export).pack(side="right")
        ttk.Button(bot, text="Mută selectate în Recycle Bin", command=self._delete).pack(side="right", padx=6)
        ttk.Button(bot, text="Deschide locația", command=self._open_location).pack(side="right")
        ttk.Button(bot, text="Deselectează", command=lambda: self.tree.selection_set(())).pack(side="right", padx=6)
        ttk.Button(bot, text="Selectează copiile (păstrează cel mai vechi)",
                   command=self._auto_select).pack(side="right")

    # ---------- locații / opțiuni ----------
    def _add_root(self, path):
        if path not in self.roots_list.get(0, "end"):
            self.roots_list.insert("end", path)

    def _add_folder(self):
        d = filedialog.askdirectory(title="Alege un folder de scanat")
        if d:
            self._add_root(os.path.normpath(d))

    def _add_drives(self):
        for d in list_drives():
            self._add_root(d)

    def _remove_roots(self):
        for i in reversed(self.roots_list.curselection()):
            self.roots_list.delete(i)

    def _mode_changed(self):
        content = self.mode.get() == "content"
        state = "disabled" if content else "normal"
        self.tol_spin.configure(state=state)
        self.copy_chk.configure(state=state)
        self.verify_chk.configure(state=state)
        if content:
            self.verify.set(True)

    # ---------- scanare ----------
    def _start(self):
        roots = list(self.roots_list.get(0, "end"))
        if not roots:
            messagebox.showinfo("DupeTree", "Adaugă cel puțin o locație (un folder sau o partiție).")
            return
        try:
            tol = float(self.tol.get().replace(",", "."))
            minmb = float(self.minmb.get().replace(",", "."))
            if tol < 0 or minmb < 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Valoare invalidă",
                                 "Toleranța și mărimea minimă trebuie să fie numere pozitive.")
            return
        fast = self.fast.get() and IS_WIN
        if fast and not is_admin():
            ans = messagebox.askyesnocancel(
                "Scanare rapidă",
                "Pentru scanarea rapidă (citirea directă a MFT) aplicația trebuie pornită "
                "ca administrator.\n\nDa — o repornesc ca administrator\n"
                "Nu — continui acum cu scanarea normală (mai lentă)")
            if ans is None:
                return
            if ans:
                if relaunch_as_admin(roots):
                    self._on_close()
                else:
                    messagebox.showerror("Scanare rapidă", "Nu am putut reporni ca administrator.")
                return
            fast = False
        mode = self.mode.get()
        opts = Options(
            fast=fast,
            mode=mode,
            tolerance_pct=tol,
            min_size=max(1, int(minmb * 1024 * 1024)),
            ignore_copy_suffix=self.ignore_copy.get(),
            verify_hash=self.verify.get() or mode == "content",
            exclude_dirs={x.strip().lower() for x in self.excludes.get().split(",") if x.strip()},
        )
        self._clear_results()
        self.stop_event.clear()
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)
        self.status.set("Scanez…")
        self.worker = threading.Thread(target=self._work, args=(normalize_roots(roots), opts),
                                       daemon=True)
        self.worker.start()

    def _work(self, roots, opts):
        emit = lambda kind, data=None: self.q.put((kind, data))
        try:
            emit("done", run_scan(roots, opts, self.stop_event, emit))
        except Cancelled:
            emit("cancelled")
        except Exception as ex:  # noqa: BLE001
            emit("error", f"{type(ex).__name__}: {ex}")

    def _stop(self):
        self.stop_event.set()
        self.status.set("Se oprește…")

    def _finish(self):
        self.progress.stop()
        self.progress.configure(mode="determinate", value=0)
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")

    def _poll(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "scan":
                    n, folder = data
                    self.status.set(f"Scanez… {fmt_int(n)} fișiere   {shorten(folder, 70)}")
                elif kind == "phase":
                    self.progress.stop()
                    self.progress.configure(mode="determinate", value=0)
                    self.status.set(data)
                elif kind == "hash":
                    done, total = data
                    pct = 100.0 if total <= 0 else min(100.0, done * 100.0 / total)
                    self.progress.configure(value=pct)
                    self.status.set(f"Verific conținutul… {pct:.0f}%   "
                                    f"({fmt_size(min(done, total))} din {fmt_size(total)})")
                elif kind == "done":
                    self._finish()
                    self._show_results(*data)
                elif kind == "cancelled":
                    self._finish()
                    self.status.set("Scanare oprită.")
                elif kind == "error":
                    self._finish()
                    self.status.set("A apărut o eroare.")
                    messagebox.showerror("Eroare", data)
        except queue.Empty:
            pass
        self.after(100, self._poll)

    # ---------- rezultate ----------
    def _clear_results(self):
        self.tree.delete(*self.tree.get_children())
        self.item_file.clear()
        self.item_group.clear()
        self.groups = []
        self.summary.set("")
        self.sel_info.set("")

    def _group_row_values(self, g):
        return (f"{fmt_size(g.wasted)} în plus", "", KIND_LABELS[g.kind])

    def _insert_group(self, g):
        pid = self.tree.insert("", "end", text=f"{g.title}   [{len(g.files)}]",
                               values=self._group_row_values(g), open=True,
                               tags=("group", g.kind))
        self.item_group[pid] = g
        for f in sorted(g.files, key=lambda f: f.mtime):
            iid = self.tree.insert(pid, "end", text=os.path.basename(f.path),
                                   values=(fmt_size(f.size), fmt_time(f.mtime),
                                           os.path.dirname(f.path)))
            self.item_file[iid] = f

    def _show_results(self, groups, stats):
        self.groups = groups
        shown = groups[:self.MAX_GROUPS_SHOWN]
        for g in shown:
            self._insert_group(g)
        msg = f"Gata în {stats['elapsed']:.1f} s: {fmt_int(stats['files'])} fișiere scanate."
        if stats["mft"]:
            msg += f" Citire rapidă MFT pe {', '.join(stats['mft'])}."
        if stats["errors"]:
            msg += f" {fmt_int(stats['errors'])} inaccesibile."
        if stats["cloud"]:
            msg += f" {fmt_int(stats['cloud'])} doar-în-cloud ignorate."
        if len(groups) > len(shown):
            msg += f" Afișez primele {fmt_int(len(shown))} grupuri (CSV-ul le are pe toate)."
        self.status.set(msg)
        self._update_summary()

    def _update_summary(self):
        if not self.groups:
            self.summary.set("Nu am găsit duplicate.")
            return
        total = sum(g.wasted for g in self.groups)
        sure = sum(g.wasted for g in self.groups if g.kind == "identic")
        text = f"{fmt_int(len(self.groups))} grupuri · spațiu recuperabil: {fmt_size(total)}"
        if sure and sure != total:
            text += f" (confirmat identic: {fmt_size(sure)})"
        self.summary.set(text)

    def _selected_file_items(self):
        return [i for i in self.tree.selection() if i in self.item_file]

    def _update_selection_info(self):
        items = self._selected_file_items()
        if not items:
            self.sel_info.set("")
            return
        size = sum(self.item_file[i].size for i in items)
        self.sel_info.set(f"Selectate: {fmt_int(len(items))} fișiere ({fmt_size(size)})")

    def _auto_select(self):
        sel = []
        for pid, g in self.item_group.items():
            if g.kind not in ("identic", "egal"):
                continue  # nu selectăm automat fișiere care pot fi versiuni diferite
            kids = self.tree.get_children(pid)
            if len(kids) < 2:
                continue
            oldest = min(kids, key=lambda i: self.item_file[i].mtime)
            sel.extend(k for k in kids if k != oldest)
        self.tree.selection_set(sel)
        if not sel:
            messagebox.showinfo("DupeTree", "Nu există grupuri cu copii identice sau de mărime egală "
                                            "care să poată fi selectate automat.")

    def _on_double(self, event):
        iid = self.tree.identify_row(event.y)
        if iid in self.item_file:
            open_in_explorer(self.item_file[iid].path)

    def _open_location(self):
        for iid in self.tree.selection():
            if iid in self.item_file:
                open_in_explorer(self.item_file[iid].path)
                return
            if iid in self.item_group:
                kids = self.tree.get_children(iid)
                if kids:
                    open_in_explorer(self.item_file[kids[0]].path)
                    return
        messagebox.showinfo("DupeTree", "Selectează un fișier din listă.")

    def _delete(self):
        items = self._selected_file_items()
        if not items:
            messagebox.showinfo("DupeTree", "Selectează fișierele pe care vrei să le muți în Recycle Bin.")
            return
        selected = set(items)
        files = [self.item_file[i] for i in items]
        total = sum(f.size for f in files)
        emptied, unverified = 0, 0
        for pid in {self.tree.parent(i) for i in items}:
            kids = self.tree.get_children(pid)
            if all(k in selected for k in kids):
                emptied += 1
            if self.item_group[pid].kind != "identic":
                unverified += sum(1 for k in kids if k in selected)
        msg = f"Mut {fmt_int(len(files))} fișiere ({fmt_size(total)}) în Recycle Bin?"
        if unverified:
            msg += (f"\n\n⚠ {fmt_int(unverified)} dintre ele NU sunt confirmate identice prin hash "
                    f"(se potrivesc doar numele și mărimea).")
        if emptied:
            msg += (f"\n\n⚠ În {fmt_int(emptied)} grupuri ai selectat TOATE fișierele — "
                    f"nu va mai rămâne nicio copie!")
        if not messagebox.askyesno("Confirmare", msg, icon="warning"):
            return
        if not IS_WIN:
            messagebox.showerror("DupeTree", "Mutarea în Recycle Bin funcționează doar pe Windows.")
            return

        send_to_recycle_bin([f.path for f in files])

        removed, freed, failed = 0, 0, 0
        touched = set()
        for iid, f in zip(items, files):
            if os.path.lexists(f.path):
                failed += 1
                continue
            removed += 1
            freed += f.size
            pid = self.tree.parent(iid)
            touched.add(pid)
            g = self.item_group[pid]
            g.files = [x for x in g.files if x is not f]
            self.tree.delete(iid)
            del self.item_file[iid]

        dead = set()
        for pid in touched:
            g = self.item_group[pid]
            if len(g.files) < 2:
                for k in self.tree.get_children(pid):
                    self.item_file.pop(k, None)
                self.tree.delete(pid)
                del self.item_group[pid]
                dead.add(id(g))
            else:
                self.tree.item(pid, text=f"{g.title}   [{len(g.files)}]",
                               values=self._group_row_values(g))
        if dead:
            self.groups = [g for g in self.groups if id(g) not in dead]

        msg = f"Am mutat {fmt_int(removed)} fișiere în Recycle Bin ({fmt_size(freed)})."
        if failed:
            msg += f" {fmt_int(failed)} nu au putut fi mutate (deschise sau fără permisiuni)."
        self.status.set(msg)
        self._update_summary()
        self._update_selection_info()

    def _export(self):
        if not self.groups:
            messagebox.showinfo("DupeTree", "Nu există rezultate de exportat.")
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="duplicate.csv",
                                            filetypes=[("CSV", "*.csv")])
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(["Grup", "Tip", "Nume", "Mărime (octeți)", "Modificat", "Cale completă"])
            for n, g in enumerate(self.groups, 1):
                for f in sorted(g.files, key=lambda f: f.mtime):
                    w.writerow([n, KIND_LABELS[g.kind], os.path.basename(f.path), f.size,
                                fmt_time(f.mtime), f.path])
        self.status.set(f"Am exportat {fmt_int(len(self.groups))} grupuri în {path}")

    def _on_close(self):
        self.stop_event.set()
        self.destroy()


def main():
    if IS_WIN:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # text clar pe ecrane cu scalare
        except Exception:  # noqa: BLE001
            pass
    app = App()
    if IS_WIN and is_admin():
        app.title(app.title() + "  (administrator)")
    for r in sys.argv[1:]:               # locațiile primite la repornirea ca administrator
        app._add_root(r)
    app.mainloop()


if __name__ == "__main__":
    main()
