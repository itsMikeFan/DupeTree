"""Self-update from GitHub Releases. Only the built exe updates itself; running from source never does.

Each release (made by .github/workflows/release.yml) carries DupeTree.exe and DupeTree.exe.sha256.
The new exe is downloaded next to the running one, checked against the SHA-256, and swapped in by a
small script that waits for DupeTree to close (Windows won't let a running exe be overwritten)."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.request

from . import VERSION

REPO = "itsMikeFan/DupeTree"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
EXE, SHA = "DupeTree.exe", "DupeTree.exe.sha256"


def can_update():
    return sys.platform == "win32" and getattr(sys, "frozen", False)


def parse_version(v):
    try:
        return tuple(int(x) for x in v.strip().lstrip("vV").split("."))
    except ValueError:
        return ()


def _get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "DupeTree-updater",
                                               "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout)


def pick_update(release, current=VERSION):
    """Returns {version, exe_url, sha_url, notes} when the release is newer and complete, else None."""
    ver = release.get("tag_name", "")
    if release.get("draft") or release.get("prerelease") or parse_version(ver) <= parse_version(current):
        return None
    urls = {a.get("name"): a.get("browser_download_url") for a in release.get("assets", [])}
    if not urls.get(EXE) or not urls.get(SHA):
        return None                    # never install a build we can't verify
    return dict(version=ver.lstrip("vV"), exe_url=urls[EXE], sha_url=urls[SHA], notes=release.get("body") or "")


def check():
    with _get(API) as r:
        return pick_update(json.load(r))


def expected_hash(text):
    """First token of a `sha256sum`-style line, lowercased; '' if it isn't a SHA-256."""
    h = (text.split() or [""])[0].lower()
    return h if len(h) == 64 and all(c in "0123456789abcdef" for c in h) else ""


def download(info, dest, progress=lambda done, total: None, stop=None):
    """Downloads the new exe to `dest` and verifies it. Raises ValueError on a hash mismatch."""
    with _get(info["sha_url"]) as r:
        want = expected_hash(r.read(4096).decode("ascii", "replace"))
    if not want:
        raise ValueError("the release has no valid SHA-256")
    h = hashlib.sha256()
    try:
        with _get(info["exe_url"], timeout=60) as r, open(dest, "wb") as fh:
            total, done = int(r.headers.get("Content-Length") or 0), 0
            while chunk := r.read(1 << 20):
                if stop is not None and stop.is_set():
                    raise InterruptedError
                fh.write(chunk)
                h.update(chunk)
                done += len(chunk)
                progress(done, total)
        if h.hexdigest() != want:
            raise ValueError("the download is damaged (SHA-256 does not match)")
    except BaseException:
        _remove(dest)
        raise
    return dest


def staged_path(exe=None):
    return (exe or sys.executable) + ".new"


def swap_script(new, exe, restart=True):
    # shortcut: a path containing "%" breaks cmd quoting; DupeTree is never installed in such a folder.
    return "\r\n".join([
        "@echo off",
        "set n=0",
        ":retry",
        f'move /y "{new}" "{exe}" >nul 2>nul && goto run',
        "set /a n+=1",
        "if %n% geq 60 goto end",
        "ping -n 2 127.0.0.1 >nul",
        "goto retry",
        ":run",
        f'start "" "{exe}"' if restart else "rem not restarting",
        ":end",
        'del "%~f0"',
        ""])


def install(new, restart=True, exe=None):
    """Starts the swap script hidden; the caller must quit the app right after."""
    exe = exe or sys.executable
    fd, bat = tempfile.mkstemp(prefix="dupetree-update-", suffix=".cmd")
    with os.fdopen(fd, "w", encoding="mbcs" if sys.platform == "win32" else "utf-8") as fh:
        fh.write(swap_script(new, exe, restart))
    subprocess.Popen(["cmd.exe", "/c", bat], close_fds=True, env=fresh_env(),
                     creationflags=0x08000000)    # CREATE_NO_WINDOW


def fresh_env(env=None):
    """Our environment minus PyInstaller's bookkeeping. Without this the restarted exe thinks it is the
    child of our (closed) onefile process and stops with "invalid originating onefile parent process"."""
    env = {k: v for k, v in (os.environ if env is None else env).items()
           if not k.upper().startswith("_PYI_") and k.upper() != "_MEIPASS2"}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def cleanup():
    """Removes a half-finished download left by an earlier run."""
    if can_update():
        _remove(staged_path())


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass
