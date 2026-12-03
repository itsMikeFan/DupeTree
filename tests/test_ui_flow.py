"""End-to-end through the real window (offscreen): scan a temp folder, stage copies,
move them to a fake Recycle Bin, then undo."""

import os
import struct
import sys
import tempfile
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")


def _wait(app, cond, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    raise AssertionError("timed out")


def test_scan_clean_undo(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    from dupetree import app as A
    from dupetree.engine import restore as R
    from dupetree.i18n import set_lang

    data = os.urandom(200_000)
    for d in ("a", "b", "c"):
        (tmp_path / "data" / d).mkdir(parents=True)
        (tmp_path / "data" / d / "photo.jpg").write_bytes(data)
    bin_dir = tmp_path / "$Recycle.Bin" / "S-1"
    bin_dir.mkdir(parents=True)

    def fake_recycle(paths):          # behaves like Explorer: $R content + $I index
        for i, p in enumerate(paths):
            tag = f"{abs(hash(p)) % 10**6:06d}"
            os.replace(p, bin_dir / f"$R{tag}.jpg")
            ft = int(time.time() * 1e7) + 116444736000000000
            raw = p.encode("utf-16-le") + b"\0\0"
            (bin_dir / f"$I{tag}.jpg").write_bytes(struct.pack("<qqqi", 2, 1, ft, len(p) + 1) + raw)
        return 0

    monkeypatch.setattr(A, "send_to_recycle_bin", fake_recycle)
    real_restore = R.restore
    monkeypatch.setattr(A, "restore", lambda paths, since: real_restore(paths, since, lambda p: str(tmp_path)))

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["t"])
    set_lang("en")
    w = A.MainWindow(dict(A.DEFAULTS, fast=False), A.Store(str(tmp_path / "t.db")))
    w.show()
    w.start_scan([str(tmp_path / "data")], dict(mode="name", tolerance=0.0, min_mb=0.01, ignore_copy=True,
                                                verify=True, fast=False, excludes=""))
    _wait(app, lambda: w.current == "results" and w.worker is None)
    s = w.session
    assert len(s.groups) == 1 and s.groups[0].kind == "identic"
    assert s.smart_select(s.groups) == 2
    w.go("review")
    assert w.review.go.isEnabled()
    w.review.go.click()
    _wait(app, lambda: w.worker is None and w.current == "results")
    assert s.groups == [] and len(os.listdir(tmp_path / "data" / "a")) + len(os.listdir(tmp_path / "data" / "b")) \
        + len(os.listdir(tmp_path / "data" / "c")) == 1
    assert w.store.cleanups()[0]["files"] == 2
    w.toast_w.action.click()                  # Undo
    _wait(app, lambda: w.worker is None and len(s.groups) == 1)
    assert all((tmp_path / "data" / d / "photo.jpg").exists() for d in "abc")
    assert w.store.cleanups()[0]["restorable"] == 0
    for th in ("daylight", "graphite", "nord", "espresso", "dusk", "lagoon", "contrast", "system"):
        w.change_settings({"theme": th})
        app.processEvents()
    w.change_settings({"lang": "ro"})
    app.processEvents()
    w.close()


def test_space_map_flow(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    from dupetree import app as A
    from dupetree.i18n import set_lang

    data = tmp_path / "data"
    (data / "videos").mkdir(parents=True)
    (data / "docs").mkdir()
    (data / "videos" / "big.mp4").write_bytes(os.urandom(400_000))
    (data / "docs" / "a.pdf").write_bytes(os.urandom(20_000))
    gone = []
    monkeypatch.setattr(A, "send_to_recycle_bin", lambda paths: [gone.append(p) or os.replace(p, str(tmp_path / "bin"))
                                                                for p in paths])

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["t"])
    set_lang("en")
    w = A.MainWindow(dict(A.DEFAULTS, fast=False), A.Store(str(tmp_path / "t.db")))
    w.resize(1280, 800)
    w.show()
    assert w.current == "space"                   # Space Map is the start screen
    sp = w.space
    sp.selected = []
    sp.add_folder(str(data))
    sp.start_btn.click()
    _wait(app, lambda: w.worker is None and sp.stack.currentIndex() == 2)
    ix = sp.locs[0]
    assert ix.total_files == 2 and sp.model.rowCount() == 1
    root = sp.model.index(0, 0)
    assert sp.model.rowCount(root) == 2
    assert sp.model.index(0, 0, root).data() == "videos"          # largest first
    sp.treemap.repaint()
    assert any(r[-1] == sp.treemap.LEAF for r in sp.treemap.rects)
    assert sp.types.topLevelItemCount() == 2 and sp.largest.topLevelItemCount() == 2
    other = next(sp.types.topLevelItem(n) for n in range(sp.types.topLevelItemCount())
                 if sp.types.topLevelItem(n).childCount())
    other.child(0).setSelected(True)              # one extension: its files get a brighter tile
    assert sp.treemap.cat == other.data(0, 256) and sp.treemap.ext_ids[0] > 0
    sp.treemap.repaint()
    sp.types.clearSelection()
    assert sp.treemap.cat is None and sp.treemap.ext_ids is None
    sp.search.setText("*.pdf")
    sp._run_search()
    assert sp.found.topLevelItemCount() == 1

    videos = ix.find(str(data / "videos"))
    sp.reveal(0, videos)
    sp.tree.deleteRequested.emit()                # Delete key: folder into the basket
    assert len(w.session.checked) == 1
    w.go("review")
    assert not w.review.go.isEnabled()            # "not duplicates" must be confirmed
    for cb in w.review.blocking.values():
        if cb is not None:
            cb.setChecked(True)
    assert w.review.go.isEnabled()
    w.review.go.click()
    _wait(app, lambda: w.worker is None and w.current == "space")
    assert gone == [str(data / "videos")]
    assert int(ix.tree_size[ix.root]) == 20_000 and ix.flags[videos] & 64
    sp.scan_started(["X:\\", "Y:\\"])
    sp.scan_started(["Z:\\"])                      # a rescan replaces the old progress rows
    app.processEvents()
    assert sp.rows_box.count() == 1
    sp.scan_finished(False)
    w.home._set_preset("quickest")
    assert w.home.options() == dict(mode="name", tolerance=0.0, min_mb=9.9, ignore_copy=False, verify=False,
                                    fast=A.IS_WIN, excludes=A.DEFAULT_EXCLUDES)
    w.home.c_content.setChecked(True)
    assert not w.home.c_copy.isEnabled() and not w.home.c_hash.isEnabled()
    w.change_settings({"theme": "contrast"})      # rebuild keeps the map
    app.processEvents()
    assert w.space.locs and w.space.stack.currentIndex() == 2
    w.space.treemap.repaint()
    w.change_settings({"lang": "ro"})
    app.processEvents()
    w.close()
