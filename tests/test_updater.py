import hashlib
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dupetree import updater as U  # noqa: E402


def _release(tag, assets=("DupeTree.exe", "DupeTree.exe.sha256"), **kw):
    return dict(tag_name=tag, assets=[dict(name=a, browser_download_url="https://x/" + a) for a in assets], **kw)


def test_pick_update():
    assert U.pick_update(_release("v2.0.7"), "2.0.0")["version"] == "2.0.7"
    assert U.pick_update(_release("v2.0.10"), "2.0.9")                       # numeric, not text, order
    assert U.pick_update(_release("v2.0.0"), "2.0.0") is None
    assert U.pick_update(_release("v1.0.0"), "2.0.0") is None
    assert U.pick_update(_release("v2.1.0", assets=("DupeTree.exe",)), "2.0.0") is None   # no hash, no install
    assert U.pick_update(_release("v2.1.0", prerelease=True), "2.0.0") is None
    assert U.pick_update(_release("nightly"), "2.0.0") is None


def test_expected_hash():
    h = "a" * 64
    assert U.expected_hash(h.upper() + " *DupeTree.exe\n") == h
    assert U.expected_hash("not a hash") == ""
    assert U.expected_hash("") == ""


class _Resp:
    def __init__(self, data):
        self.data, self.headers = data, {"Content-Length": str(len(data))}

    def read(self, n=-1):
        out, self.data = (self.data, b"") if n < 0 else (self.data[:n], self.data[n:])
        return out

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_download_verifies(tmp_path, monkeypatch):
    exe = os.urandom(3 << 20)
    files = {"https://x/DupeTree.exe": exe,
             "https://x/DupeTree.exe.sha256": (hashlib.sha256(exe).hexdigest() + "  DupeTree.exe\n").encode()}
    monkeypatch.setattr(U, "_get", lambda url, timeout=20: _Resp(files[url]))
    info = U.pick_update(_release("v9.0.0"), "2.0.0")
    dest = tmp_path / "DupeTree.exe.new"
    U.download(info, str(dest))
    assert dest.read_bytes() == exe

    files["https://x/DupeTree.exe"] = exe[:-1] + b"\0"       # tampered or truncated download
    with pytest.raises(ValueError):
        U.download(info, str(dest))
    assert not dest.exists()


def test_swap_script():
    s = U.swap_script(r"C:\Apps\DupeTree.exe.new", r"C:\Apps\DupeTree.exe")
    assert r'move /y "C:\Apps\DupeTree.exe.new" "C:\Apps\DupeTree.exe"' in s
    assert r'start "" "C:\Apps\DupeTree.exe"' in s
    assert "start " not in U.swap_script("a", "b", restart=False)


def test_fresh_env_drops_pyinstaller_vars():
    env = U.fresh_env({"PATH": "C:\\Windows", "_PYI_PARENT_PROCESS_LEVEL": "1",
                       "_PYI_APPLICATION_HOME_DIR": "C:\\Temp\\_MEI1", "_MEIPASS2": "x"})
    assert env == {"PATH": "C:\\Windows", "PYINSTALLER_RESET_ENVIRONMENT": "1"}
