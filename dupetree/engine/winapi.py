"""Windows helpers: drives, admin, file system, Recycle Bin, Explorer."""

import ctypes
import os
import subprocess
import sys

from .common import IS_WIN


def list_drives():
    if not IS_WIN:
        return ["/"]
    drives = []
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    for i in range(26):
        if mask & (1 << i):
            root = f"{chr(65 + i)}:\\"
            # 2 = removable (USB stick, external USB disk), 3 = fixed
            if ctypes.windll.kernel32.GetDriveTypeW(root) in (2, 3):
                drives.append(root)
    return drives


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def fs_name(root):
    if not IS_WIN:
        return ""
    """File system of the partition: "NTFS", "exFAT", "FAT32"..."""
    buf = ctypes.create_unicode_buffer(32)
    ok = ctypes.windll.kernel32.GetVolumeInformationW(
        ctypes.c_wchar_p(root), None, 0, None, None, None, buf, 32)
    return buf.value if ok else ""


def relaunch_as_admin(args):
    """Restarts the app with administrator rights (shows the UAC prompt)."""
    # as an .exe (PyInstaller) the exe restarts itself; as a script, Python + the script path
    script = [] if getattr(sys, "frozen", False) else [os.path.abspath(sys.argv[0])]
    params = subprocess.list2cmdline(script + list(args))
    return ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1) > 32


def send_to_recycle_bin(paths):
    """Moves files to the Recycle Bin. If a drive has no Recycle Bin
    (some USB sticks), Windows asks before deleting permanently."""
    if not IS_WIN:
        raise OSError("the Recycle Bin is only available on Windows")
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


def open_file(path):
    if IS_WIN:
        os.startfile(path)  # noqa: S606
    else:
        subprocess.Popen(["xdg-open", path])


def drive_info(root):
    """Label, type and usage of a drive root, for the Home screen cards."""
    import shutil
    info = {"root": root, "label": "", "removable": False, "fs": fs_name(root),
            "total": 0, "used": 0}
    try:
        du = shutil.disk_usage(root)
        info["total"], info["used"] = du.total, du.used
    except OSError:
        pass
    if IS_WIN:
        info["removable"] = ctypes.windll.kernel32.GetDriveTypeW(root) == 2
        buf = ctypes.create_unicode_buffer(261)
        if ctypes.windll.kernel32.GetVolumeInformationW(
                ctypes.c_wchar_p(root), buf, 261, None, None, None, None, 0):
            info["label"] = buf.value
    return info


def dark_title_bar(hwnd, dark):
    """Dark window title bar on Windows 10 1809+ and 11; silently ignored elsewhere."""
    if not IS_WIN:
        return
    try:
        value = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (20, older builds 19)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    ctypes.c_void_p(hwnd), attr, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                break
    except (AttributeError, OSError):
        pass
