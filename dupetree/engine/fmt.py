"""Number, size and date formatting that follows the UI language."""

from datetime import datetime

_DEC = {"en": ".", "ro": ","}
_THOU = {"en": ",", "ro": "."}
_lang = "en"


def set_lang(lang):
    global _lang
    _lang = lang if lang in _DEC else "en"


def fmt_size(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            if unit == "B":
                return f"{n:.0f} {unit}"
            return f"{n:.1f} {unit}".replace(".", _DEC[_lang])
        n /= 1024


def fmt_int(n):
    return f"{n:,}".replace(",", _THOU[_lang])


def fmt_time(t):
    try:
        d = datetime.fromtimestamp(t)
    except (OSError, ValueError, OverflowError):
        return "?"
    return d.strftime("%d.%m.%Y %H:%M") if _lang == "ro" else d.strftime("%Y-%m-%d %H:%M")


def fmt_csv_time(t):
    """Fixed format used by the CSV export (same as DupeTree 1.x)."""
    try:
        return datetime.fromtimestamp(t).strftime("%d.%m.%Y %H:%M")
    except (OSError, ValueError, OverflowError):
        return "?"


def shorten_middle(s, n):
    if len(s) <= n:
        return s
    half = (n - 1) // 2
    return s[:half] + "…" + s[-(n - 1 - half):]
