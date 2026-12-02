"""UI strings. English is the source language; Romanian lives in ro.py.
Usage: tr("Move {n} files to Recycle Bin", n=3)."""

from .engine import fmt

_lang = "en"
_table = {}


def set_lang(lang):
    global _lang, _table
    _lang = lang if lang in ("en", "ro") else "en"
    if _lang == "ro":
        from .ro import RO
        _table = RO
    else:
        _table = {}
    fmt.set_lang(_lang)


def lang():
    return _lang


def tr(text, **kw):
    s = _table.get(text, text)
    return s.format(**kw) if kw else s


def plural(n, one, many):
    """Picks the singular or plural English source string, then translates it."""
    return tr(one if n == 1 else many, n=fmt.fmt_int(n))
