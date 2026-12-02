"""Shared types and constants for the DupeTree engine (moved from dupetree.pyw)."""

import sys
from dataclasses import dataclass, field

IS_WIN = sys.platform == "win32"

# Windows attributes for "cloud only" files (OneDrive etc.). Reading them would
# trigger a download, so they are skipped.
FILE_ATTRIBUTE_OFFLINE = 0x1000
FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x40000
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x400000
CLOUD_ONLY = (FILE_ATTRIBUTE_OFFLINE | FILE_ATTRIBUTE_RECALL_ON_OPEN
              | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS)
# Junctions and folder symlinks are skipped, otherwise we would scan twice (or forever).
IO_REPARSE_TAG_MOUNT_POINT = 0xA0000003
IO_REPARSE_TAG_SYMLINK = 0xA000000C

DEFAULT_EXCLUDES = ("$Recycle.Bin, System Volume Information, Windows, Program Files, "
                    "Program Files (x86), ProgramData, AppData, $WinREAgent")

# Group kinds: identic = hash-confirmed, egal = name + equal size (not hashed),
# apropiat = name + near size (not hashed), diferit = same name, different content.
KINDS = ("identic", "egal", "apropiat", "diferit")


# Extensions per file type: the Results type filter and the Space Map colours.
FILE_TYPES = {
    "images": {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".heic", ".tif", ".tiff", ".raw",
               ".cr2", ".nef", ".arw", ".dng", ".psd", ".svg", ".ico"},
    "video": {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".m4v", ".webm", ".flv", ".mpg", ".mpeg", ".ts"},
    "audio": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma", ".opus"},
    "documents": {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".odt", ".rtf",
                  ".csv", ".epub", ".md"},
    "archives": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso", ".cab"},
    "programs": {".exe", ".dll", ".msi", ".so", ".sys", ".jar", ".pyd", ".apk"},
}


def is_link(entry):
    """True for symlinks and junctions (an os.DirEntry); they are never followed."""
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
        self.risk = None          # None, "game", "app" or "system" (set by risk.annotate)

    @property
    def wasted(self):
        """Space freed if you keep a single copy (the largest)."""
        if len(self.files) < 2:
            return 0
        return sum(f.size for f in self.files) - max(f.size for f in self.files)


@dataclass
class Options:
    mode: str = "name"              # "name" or "content"
    tolerance_pct: float = 0.0      # size tolerance, in percent
    min_size: int = 100 * 1024      # smaller files are ignored
    ignore_copy_suffix: bool = True
    verify_hash: bool = True
    exclude_dirs: set = field(default_factory=set)  # folder names, lowercase
    fast: bool = False              # read the MFT directly on NTFS partitions (needs admin)
