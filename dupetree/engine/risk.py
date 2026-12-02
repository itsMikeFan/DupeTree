"""Flags files whose removal can break a game, an app or Windows.

A group's risk is the most serious category among its files. Risky groups are shown
in the results but locked: they are never auto-selected and cannot be checked until
the user chooses Allow.
"""

import os

ORDER = {None: 0, "app": 1, "game": 2, "system": 3}

# Matched against the lowercase path with "\" and "/" turned into "/" and wrapped in "/".
_SYSTEM = ("/windows/", "/programdata/", "/$recycle.bin/", "/system volume information/",
           "/$winreagent/", "/recovery/", "/boot/")
_GAME = ("/steamapps/", "/steamlibrary/", "/steam/", "/epic games/", "/gog games/",
         "/gog galaxy/", "/riot games/", "/ubisoft/", "/ubisoft game launcher/",
         "/ea games/", "/origin games/", "/xboxgames/", "/battle.net/", "/games/",
         "/streamingassets/", "/.minecraft/", "/my games/")
_APP = ("/program files/", "/program files (x86)/", "/appdata/", "/site-packages/",
        "/dist-packages/", "/node_modules/", "/.venv/", "/venv/", "/_internal/",
        "/.git/", "/.gradle/", "/.m2/", "/.nuget/", "/.cargo/", "/windowsapps/")
_APP_EXT = {".dll", ".so", ".exe", ".sys", ".pyd", ".dylib", ".ocx", ".msi", ".cab"}


def classify(path, exe_dirs=None):
    """Risk category for one path: None, "app", "game" or "system"."""
    p = "/" + path.replace("\\", "/").lower().lstrip("/")
    d = p.rsplit("/", 1)[0] + "/"
    if any(s in d for s in _SYSTEM):
        return "system"
    # Unity games keep their data in "<Game>_Data/" next to "<Game>.exe".
    if any(s in d for s in _GAME) or "_data/" in d:
        return "game"
    if any(s in d for s in _APP) or os.path.splitext(p)[1] in _APP_EXT:
        return "app"
    if exe_dirs is not None and _has_exe(os.path.dirname(path), exe_dirs):
        return "app"
    return None


def _has_exe(folder, cache):
    hit = cache.get(folder)
    if hit is None:
        try:
            with os.scandir(folder) as it:
                hit = any(e.name.lower().endswith(".exe") for e in it)
        except OSError:
            hit = False
        cache[folder] = hit
    return hit


def annotate(groups, check_disk=True):
    """Sets group.risk on every group. With check_disk, also looks for an .exe next to
    each file (one directory listing per folder, cached)."""
    cache = {} if check_disk else None
    for g in groups:
        worst = None
        for f in g.files:
            r = classify(f.path, cache)
            if ORDER[r] > ORDER[worst]:
                worst = r
                if worst == "system":
                    break
        g.risk = worst
