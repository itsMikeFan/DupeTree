"""Fast scan: read the NTFS MFT of a partition directly (like WizTree).
One sequential read of the MFT instead of opening every folder."""

import os
import struct
import time

from .common import CLOUD_ONLY, Cancelled, FileInfo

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
            raise OSError("partition is not NTFS")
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
            raise OSError("MFT unreadable")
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
            raise OSError("MFT data not found")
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
                    emit("scan", (stats["files"], f"{label}  MFT {min(100, recno * 100 // total)}%"))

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
