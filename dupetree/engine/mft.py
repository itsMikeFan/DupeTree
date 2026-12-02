"""Fast scan: read the NTFS MFT of a partition directly (like other fast disk analyzers).
One sequential read of the MFT instead of opening every folder. Produces a SpaceIndex,
which feeds both Space Map and the duplicate finder."""

import queue
import struct
import threading
import time

import numpy as np

from .common import CLOUD_ONLY, Cancelled
from .space import F_DIR, F_HIDDEN, F_LINKED, F_PSEUDO, F_SYSTEM, F_CLOUD, METADATA, Builder, SpaceIndex

_MFT_HDR = struct.Struct("<IHHQHHHHIIQ").unpack_from   # FILE record header
_ATTR_HDR = struct.Struct("<IIBBH").unpack_from        # type, length, non-resident, name length
_RES_HDR = struct.Struct("<IH").unpack_from            # value length, value offset
_U16 = struct.Struct("<H").unpack_from
_U32 = struct.Struct("<I").unpack_from
_U64 = struct.Struct("<Q").unpack_from
_MASK48 = (1 << 48) - 1
_FILE_SIG = 0x454C4946          # "FILE"
_ROOT_REC = 5                   # the root folder
_EPOCH_DIFF = 116444736000000000  # FILETIME (1601) -> Unix (1970), in 100 ns units
MFT_CHUNK = 8 * 1024 * 1024


def _data_runs(b, pos, end):
    """Decodes a run list -> [(lcn or None if sparse, clusters)]."""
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
    """Applies the update sequence (last 2 bytes of every 512-byte block)."""
    usa_off, usa_cnt = _U16(buf, off + 4)[0], _U16(buf, off + 6)[0]
    usn = buf[off + usa_off:off + usa_off + 2]
    for i in range(1, usa_cnt):
        p = off + (i << 9) - 2
        if p + 2 > off + rs or buf[p:p + 2] != usn:
            return False
        q = off + usa_off + (i << 1)
        buf[p:p + 2] = buf[q:q + 2]
    return True


def _parse_records(buf, usable, rs, cs, first_recno, add, ext):
    for off in range(0, usable, rs):
        (sig, _uo, _uc, _lsn, _seq, _links, a_off, flags,
         _used, _alloc, base) = _MFT_HDR(buf, off)
        if sig != _FILE_SIG or not flags & 1:
            continue                                 # empty or deleted record
        if not _fixup(buf, off, rs):
            continue
        name, ns, parent, size, alloc, mtime, fattr, links = None, 9, 0, None, 0, 0.0, 0, 0
        p, end = off + a_off, off + rs
        while p + 16 <= end:
            atype, alen, nonres, nlen, _noff = _ATTR_HDR(buf, p)
            if atype == 0xFFFFFFFF or alen == 0:
                break
            if atype == 0x10 and not nonres:          # $STANDARD_INFORMATION
                v = p + _RES_HDR(buf, p + 0x10)[1]
                mtime = (_U64(buf, v + 8)[0] - _EPOCH_DIFF) / 1e7
                fattr = _U32(buf, v + 0x20)[0]
            elif atype == 0x30 and not nonres:        # $FILE_NAME (one per hard link)
                v = p + _RES_HDR(buf, p + 0x10)[1]
                fns = buf[v + 0x41]
                if fns != 2:
                    links += 1
                if name is None or (ns == 2 and fns != 2):   # long name beats the DOS 8.3 name
                    ln = buf[v + 0x40]
                    name = buf[v + 0x42:v + 0x42 + 2 * ln].decode("utf-16-le", "replace")
                    ns = fns
                    parent = _U64(buf, v)[0] & _MASK48
            elif atype == 0x80 or atype == 0xA0:       # $DATA (any stream) / folder $INDEX_ALLOCATION
                if nonres:
                    # size on disk = clusters actually mapped. Header sizes lie for sparse streams
                    # that are not flagged sparse, e.g. $BadClus:$Bad is "as big as the volume".
                    alloc += cs * sum(n for lcn, n in _data_runs(buf, p + _U16(buf, p + 0x20)[0], p + alen)
                                      if lcn is not None)
                    if atype == 0x80 and nlen == 0 and _U64(buf, p + 0x10)[0] == 0:
                        size = _U64(buf, p + 0x30)[0]      # only the first piece holds the size
                elif atype == 0x80 and nlen == 0:      # tiny file stored inside the record
                    size = _RES_HDR(buf, p + 0x10)[0]
            p += alen
        rn = first_recno + off // rs
        base &= _MASK48
        if base:                                      # extension record of another file
            if name is not None or size is not None or alloc:
                ext.append((base, name, ns, parent, size, alloc))
            continue
        add(rn, flags & 2, name, ns, parent, size, alloc, mtime, fattr, links)


def _seg(buf, p, alen):
    return _U64(buf, p + 0x10)[0], _data_runs(buf, p + _U16(buf, p + 0x20)[0], p + alen), _U64(buf, p + 0x30)[0]


def _read_record(vol, runs, byte_off, rs, cs):
    for lcn, length in runs:
        span = length * cs
        if byte_off < span:
            if lcn is None:
                return None
            vol.seek(lcn * cs + byte_off)
            rec = bytearray(vol.read(rs))
            return rec if len(rec) == rs and _U32(rec, 0)[0] == _FILE_SIG and _fixup(rec, 0, rs) else None
        byte_off -= span
    return None


def _mft_runs(vol, rec0, rs, cs):
    """Run list and size of the MFT. A very fragmented MFT keeps the rest of its run list
    in other records, named by an $ATTRIBUTE_LIST in record 0."""
    segs, alist = [], None
    p = _U16(rec0, 0x14)[0]
    while p + 16 <= rs:
        atype, alen, nonres, nlen, _ = _ATTR_HDR(rec0, p)
        if atype == 0xFFFFFFFF or alen == 0:
            break
        if atype == 0x80 and nlen == 0 and nonres:
            segs.append(_seg(rec0, p, alen))
        elif atype == 0x20:
            if nonres:
                real = _U64(rec0, p + 0x30)[0]
                parts = []
                for lcn, length in _data_runs(rec0, p + _U16(rec0, p + 0x20)[0], p + alen):
                    if lcn is not None:
                        vol.seek(lcn * cs)
                        parts.append(vol.read(length * cs))
                alist = b"".join(parts)[:real]
            else:
                vlen, voff = _RES_HDR(rec0, p + 0x10)
                alist = bytes(rec0[p + voff:p + voff + vlen])
        p += alen
    if not segs:
        raise OSError("MFT data not found")
    if alist:
        first = min(segs)[1]
        seen, q = set(), 0
        while q + 0x1A <= len(alist):
            t, ln = struct.unpack_from("<IH", alist, q)
            if not ln:
                break
            ref = _U64(alist, q + 0x10)[0] & _MASK48
            if t == 0x80 and alist[q + 6] == 0 and ref and ref not in seen:
                seen.add(ref)
                rec = _read_record(vol, first, ref * rs, rs, cs)
                r = _U16(rec, 0x14)[0] if rec else rs
                while rec and r + 16 <= rs:
                    atype, alen, nonres, nlen, _ = _ATTR_HDR(rec, r)
                    if atype == 0xFFFFFFFF or alen == 0:
                        break
                    if atype == 0x80 and nlen == 0 and nonres:
                        segs.append(_seg(rec, r, alen))
                    r += alen
            q += ln
    segs.sort(key=lambda s: s[0])
    return [run for s in segs for run in s[1]], segs[0][2]


def read_mft(device, root_path, stop, progress, used=0, chunk=MFT_CHUNK):
    """Reads the MFT of an NTFS volume (or image file) into a SpaceIndex."""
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
        runs, mft_size = _mft_runs(vol, rec0, rs, cs)
        total = max(1, mft_size // rs)

        b, ext, fix = Builder(), [], {}
        meta_key = total

        def add(rn, is_dir, name, ns, parent, size, alloc, mtime, fattr, links):
            fl = F_DIR if is_dir else 0
            if fattr & 0x2:
                fl |= F_HIDDEN
            if fattr & 0x4:
                fl |= F_SYSTEM
            if fattr & CLOUD_ONLY:
                fl |= F_CLOUD
            if links > 1:
                fl |= F_LINKED
            if rn < 24 and rn != _ROOT_REC:          # $MFT, $LogFile, ... under "NTFS metadata"
                fl |= F_SYSTEM
                if parent == _ROOT_REC or name is None:
                    parent = meta_key
            i = b.add(rn, parent, name, fl, alloc, size or 0, mtime)
            if name is None or ns == 2 or size is None:
                fix[rn] = (i, ns, size is None)

        # a reader thread fetches the next chunk while this one is parsed
        chunks, halt = queue.Queue(maxsize=3), threading.Event()

        def reader():
            try:
                recno = 0
                for lcn, length in runs:
                    if recno >= total or halt.is_set():
                        break
                    if lcn is None:                   # sparse piece: holds no records
                        recno += length * cs // rs
                        _put(("skip", length * cs // rs))
                        continue
                    pos, remaining = lcn * cs, length * cs
                    while remaining > 0 and not halt.is_set():
                        n = min(chunk, remaining)
                        vol.seek(pos)
                        data = vol.read(n)
                        if not data:
                            break
                        pos += n
                        remaining -= n
                        recno += n // rs
                        _put(("data", data))
                _put(("end", None))
            except OSError as ex:
                _put(("error", ex))

        def _put(item):
            while not halt.is_set():
                try:
                    chunks.put(item, timeout=0.2)
                    return
                except queue.Full:
                    pass

        th = threading.Thread(target=reader, daemon=True)
        th.start()
        try:
            buf, recno, last = bytearray(), 0, 0.0
            while True:
                kind, data = chunks.get()
                if kind == "end":
                    break
                if kind == "error":
                    raise data
                if stop.is_set():
                    raise Cancelled()
                if kind == "skip":
                    recno += data
                    buf.clear()
                    continue
                buf += data
                usable = min(len(buf) - len(buf) % rs, max(0, total - recno) * rs)
                _parse_records(buf, usable, rs, cs, recno, add, ext)
                recno += usable // rs
                del buf[:usable]
                now = time.monotonic()
                if now - last > 0.15:
                    last = now
                    progress(min(1.0, recno / total), len(b))
        finally:
            halt.set()
            th.join(2)

    # fill in names, sizes and streams kept in extension records
    keys = np.frombuffer(b.key, dtype=np.int64)
    for base, name, ns, parent, size, alloc in ext:
        pos = int(np.searchsorted(keys, base))      # records arrive in ascending order
        if pos >= len(keys) or keys[pos] != base:
            continue
        b.alloc[pos] += alloc
        f = fix.get(base)
        if f is None:
            continue
        if size is not None and f[2]:
            b.size[pos] = size
            fix[base] = f = (f[0], f[1], False)
        if name is not None and (b.names[pos] is None or (f[1] == 2 and ns != 2)):
            b.names[pos], b.parent[pos] = name, parent
            b.ext[pos] = b.ext_id(name, b.flags[pos])
            fix[base] = (f[0], ns, f[2])
    del keys
    for rn, (i, _ns, _nosize) in fix.items():
        if b.names[i] is None:                       # reserved records without a name
            b.names[i] = f"$Record{rn}"
            b.parent[i] = meta_key
    b.add(meta_key, _ROOT_REC, METADATA, F_DIR | F_PSEUDO | F_SYSTEM, 0, 0, 0.0)
    progress(1.0, len(b))
    return SpaceIndex(b, _ROOT_REC, root_path, "mft", used)
