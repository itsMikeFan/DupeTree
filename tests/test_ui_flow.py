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
    for th in ("daylight", "graphite", "nord", "contrast", "system"):
        w.change_settings({"theme": th})
        app.processEvents()
    w.change_settings({"lang": "ro"})
    app.processEvents()
    w.close()
