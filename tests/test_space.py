import os
import shutil
import subprocess
import sys
import threading

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dupetree.engine.mft import read_mft
from dupetree.engine.space import F_LINKED, METADATA, parse_size, walk


def _tree(root):
    (root / "a" / "deep" / "er").mkdir(parents=True)
    (root / "b").mkdir()
    (root / "a" / "big.mp4").write_bytes(os.urandom(300_000))
    (root / "a" / "deep" / "er" / "notes.txt").write_bytes(b"x" * 5000)
    (root / "b" / "photo.JPG").write_bytes(os.urandom(70_000))
    (root / "b" / "tiny.txt").write_bytes(b"hi")
    for i in range(300):                       # a big folder (NTFS index allocation)
        (root / "b" / f"f{i:03}.bin").write_bytes(b"\1" * 100)


def _items(ix):
    """{relative path: (is_dir, size)} for every real item."""
    out = {}
    for i in range(len(ix)):
        p = ix.path(i)
        if p is None or i == ix.root:
            continue
        rel = os.path.relpath(p, ix.root_path).replace("\\", "/")
        out[rel] = (ix.is_dir(i), int(ix.size[i]))
    return out


def test_walk_totals_search_and_changes(tmp_path):
    _tree(tmp_path)
    ix = walk(str(tmp_path), threading.Event(), lambda *a: None)
    r = ix.root
    assert ix.total_files == 304
    assert int(ix.tree_size[r]) == 300_000 + 5000 + 70_000 + 2 + 300 * 100
    assert int(ix.folders[r]) == 4
    assert int(ix.tree_alloc[r]) >= int(ix.tree_size[r]) - 2   # tiny files may live in metadata
    top = [ix.names[c] for c in ix.children(r)]
    assert top == ["b", "a"]            # largest on disk first: 300 small files beat one big one
    a = ix.find(str(tmp_path / "a"))
    big = ix.find(str(tmp_path / "a" / "big.mp4"))
    assert ix.path(big) == str(tmp_path / "a" / "big.mp4")
    assert int(ix.largest(1)[0]) == big
    assert [ix.names[i] for i in ix.search("*.jpg")] == ["photo.JPG"]
    assert [ix.names[i] for i in ix.search("note >1kb")] == ["notes.txt"]
    assert ix.search("<1b").size == 0
    cats = {c: n for c, _b, n, _e in ix.types()}
    assert cats["video"] == 1 and cats["images"] == 1 and cats["documents"] == 2
    before = int(ix.tree_size[r])
    ix.remove(a)
    assert int(ix.tree_size[r]) == before - 305_000 and ix.total_files == 302
    ix.restore(a)
    assert int(ix.tree_size[r]) == before and ix.total_files == 304
    got = sorted(os.path.basename(f.path) for f in ix.file_infos([str(tmp_path / "a")], 1000, set()))
    assert got == ["big.mp4", "notes.txt"]
    assert not list(ix.file_infos([str(tmp_path)], 1, {"a", "b"}))


def test_parse_size():
    assert parse_size("1gb") == 1 << 30 and parse_size("1,5 MB") == 3 << 19 and parse_size("x") is None


def _ntfs_image(tmp_path):
    if not (shutil.which("mkntfs") and shutil.which("ntfs-3g")) or os.geteuid() != 0:
        pytest.skip("needs mkntfs, ntfs-3g and root")
    img, mnt = tmp_path / "vol.img", tmp_path / "mnt"
    mnt.mkdir()
    with open(img, "wb") as fh:
        fh.truncate(64 << 20)
    subprocess.run(["mkntfs", "-F", "-Q", "-q", str(img)], check=True, capture_output=True)
    if subprocess.run(["ntfs-3g", "-o", "streams_interface=windows", str(img), str(mnt)],
                      capture_output=True).returncode:
        pytest.skip("cannot mount NTFS here")
    try:
        _tree(mnt)
        os.link(mnt / "a" / "big.mp4", mnt / "b" / "big-link.mp4")
        with open(mnt / "a" / "sparse.vhd", "wb") as fh:
            fh.truncate(20 << 20)
        with open(str(mnt / "b" / "photo.JPG") + ":thumbs", "wb") as fh:
            fh.write(os.urandom(40_000))
    finally:
        subprocess.run(["umount", str(mnt)], check=True)
    return img


def test_mft_reader_matches_files_on_disk(tmp_path):
    img = _ntfs_image(tmp_path)
    ix = read_mft(str(img), "X:\\" if os.sep == "\\" else "/x", threading.Event(), lambda *a: None)
    items = _items(ix)
    for rel, (is_dir, size) in [("a", (True, 0)), ("a/big.mp4", (False, 300_000)),
                                ("a/deep/er/notes.txt", (False, 5000)), ("b/tiny.txt", (False, 2)),
                                ("b/f299.bin", (False, 100)), ("a/sparse.vhd", (False, 20 << 20))]:
        assert items[rel] == (is_dir, size), rel
    names = {os.path.basename(k) for k in items}
    assert "big-link.mp4" not in names or "big.mp4" not in names   # one record, counted once
    big = ix.find(os.path.join(ix.root_path, "a", "big.mp4")) or ix.find(
        os.path.join(ix.root_path, "b", "big-link.mp4"))
    assert ix.flags[big] & F_LINKED and int(ix.alloc[big]) >= 300_000
    sparse = ix.find(os.path.join(ix.root_path, "a", "sparse.vhd"))
    assert int(ix.alloc[sparse]) < 1 << 20                          # sparse: barely uses disk
    photo = ix.find(os.path.join(ix.root_path, "b", "photo.JPG"))
    assert int(ix.alloc[photo]) >= 110_000                          # named stream counted
    meta = [c for c in ix.children(ix.root) if ix.names[c] == METADATA]
    assert meta and {"$MFT", "$LogFile"} <= {ix.names[c] for c in ix.children(meta[0])}
    assert int(ix.tree_alloc[ix.root]) == int(ix.alloc.sum())
    # $BadClus:$Bad is a sparse stream as large as the volume; it must not count as used space
    bad = next(c for c in ix.children(meta[0]) if ix.names[c] == "$BadClus")
    assert int(ix.alloc[bad]) == 0
    assert int(ix.tree_alloc[meta[0]]) < 16 << 20
    assert int(ix.tree_alloc[ix.root]) < os.path.getsize(img)
