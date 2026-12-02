import os
import struct
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dupetree.engine.common import FileInfo, Options
from dupetree.engine.grouping import cluster_by_size, name_key, run_scan, verify_groups
from dupetree.engine.restore import parse_index, restore
from dupetree.engine.risk import classify
from dupetree.engine.scan import normalize_roots
from dupetree.engine.store import Store


def test_name_key_strips_copy_suffixes():
    assert name_key("poza - Copy.jpg", True) == "poza.jpg"
    assert name_key("poza - Copie (2).JPG", True) == "poza.jpg"
    assert name_key("Copy of poza (1).jpg", True) == "poza.jpg"
    assert name_key("poza - Copy.jpg", False) == "poza - copy.jpg"
    assert name_key("(1).jpg", True) == "(1).jpg"      # never strips to an empty name


def test_cluster_by_size_tolerance():
    fs = [FileInfo(str(i), s, 0) for i, s in enumerate([100, 104, 200, 1000, 1000])]
    assert [len(c) for c in cluster_by_size(fs, 0)] == [2]
    assert [len(c) for c in cluster_by_size(fs, 5)] == [2, 2]


def test_normalize_roots_drops_nested(tmp_path):
    a = tmp_path / "a"
    (a / "b").mkdir(parents=True)
    assert normalize_roots([str(a / "b"), str(a), str(a)]) == [str(a)]


def _write(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)


def _scan(root, **kw):
    opts = Options(min_size=1, **kw)
    return run_scan([str(root)], opts, threading.Event(), lambda *a: None)


def test_run_scan_name_mode(tmp_path):
    big = os.urandom(300_000)
    _write(tmp_path / "x" / "movie.mp4", big)
    _write(tmp_path / "y" / "movie - Copy.mp4", big)
    _write(tmp_path / "z" / "movie.mp4", big[:-1] + b"\0" if big[-1] else big[:-1] + b"\1")
    _write(tmp_path / "x" / "lonely.txt", b"abc")
    groups, stats = _scan(tmp_path)
    kinds = sorted(g.kind for g in groups)
    assert kinds == ["identic"]          # the third file differs but is alone -> no group
    assert stats["files"] == 4
    assert groups[0].wasted == len(big)


def test_run_scan_content_mode_finds_renamed(tmp_path):
    data = os.urandom(5000)
    _write(tmp_path / "a.bin", data)
    _write(tmp_path / "sub" / "b.dat", data)
    groups, _ = _scan(tmp_path, mode="content")
    assert len(groups) == 1 and groups[0].kind == "identic" and len(groups[0].files) == 2


def test_unverified_then_verify(tmp_path):
    _write(tmp_path / "a" / "doc.txt", b"1" * 2000)
    _write(tmp_path / "b" / "doc.txt", b"2" * 2000)
    _write(tmp_path / "c" / "doc.txt", b"1" * 2000)
    groups, _ = _scan(tmp_path, verify_hash=False)
    assert [g.kind for g in groups] == ["egal"]
    out = verify_groups(groups, threading.Event(), lambda *a: None)
    assert sorted((g.kind, len(g.files)) for g in out) == [("identic", 2)]


def test_risk_classify():
    assert classify(r"F:\SteamLibrary\steamapps\common\X\a.pak") == "game"
    assert classify(r"F:\YAPYAP\yapyap_Data\StreamingAssets\m.fst") == "game"
    assert classify(r"C:\Windows\System32\x.txt") == "system"
    assert classify(r"F:\Proj\.venv\Lib\site-packages\torch\lib\c.dll") == "app"
    assert classify(r"D:\Photos\IMG_1.jpg") is None


def _make_i(path, ver=2, when=None):
    ft = int((when or time.time()) * 1e7) + 116444736000000000
    p = path.encode("utf-16-le") + b"\0\0"
    if ver == 2:
        return struct.pack("<qqqi", 2, 10, ft, len(path) + 1) + p
    return struct.pack("<qqq", 1, 10, ft) + p.ljust(520, b"\0")


def test_parse_index_both_versions():
    for v in (1, 2):
        path, size, when = parse_index(_make_i(r"C:\a\b.txt", v))
        assert path == r"C:\a\b.txt" and size == 10 and abs(when - time.time()) < 5


def test_restore_from_fake_bin(tmp_path):
    drive = tmp_path / "drive"
    sid = drive / "$Recycle.Bin" / "S-1-5-21-1"
    sid.mkdir(parents=True)
    orig = str(drive / "photos" / "a.jpg")
    (sid / "$IABC123.jpg").write_bytes(_make_i(orig))
    (sid / "$RABC123.jpg").write_bytes(b"content")
    restored, missing, failed = restore([orig, str(drive / "gone.jpg")], since=time.time() - 60,
                                        drive_of=lambda p: str(drive))
    assert restored == [orig] and missing == [str(drive / "gone.jpg")] and not failed
    assert open(orig, "rb").read() == b"content"
    assert not (sid / "$IABC123.jpg").exists()


def test_store_roundtrip(tmp_path):
    data = os.urandom(3000)
    _write(tmp_path / "f" / "a.bin", data)
    _write(tmp_path / "g" / "a.bin", data)
    groups, stats = _scan(tmp_path)
    st = Store(str(tmp_path / "t.db"))
    sid = st.save_scan([str(tmp_path)], "name", groups, stats)
    back = st.load_scan(sid)
    assert [len(g.files) for g in back] == [2] and back[0].kind == "identic"
    cid = st.add_cleanup([("p1", 5, "recycled"), ("p2", 7, "failed")])
    assert st.cleanups()[0]["bytes"] == 5 and st.cleanups()[0]["restorable"] == 1
    st.mark_restored(cid, ["p1"])
    assert st.cleanups()[0]["restorable"] == 0
