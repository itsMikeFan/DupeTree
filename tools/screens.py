"""Headless smoke test + screenshots: loads the sample CSV export into the Results
screen and saves a PNG of every screen. Usage: python tools/screens.py <csv> <outdir> [theme...]"""

import csv
import os
import sys
import tempfile
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["APPDATA"] = tempfile.mkdtemp()

from PySide6.QtWidgets import QApplication  # noqa: E402

from dupetree import app as A  # noqa: E402
from dupetree.engine.common import FileInfo, Group  # noqa: E402
from dupetree.engine.risk import annotate  # noqa: E402
from dupetree.i18n import set_lang  # noqa: E402
from dupetree.ui import theme  # noqa: E402

KIND = {"Identice (confirmat prin hash)": "identic", "Același nume, conținut diferit": "diferit",
        "Nume + mărime egală (neverificat)": "egal", "Nume + mărime apropiată (neverificat)": "apropiat"}


def load_csv(path):
    groups = {}
    with open(path, encoding="utf-8-sig") as fh:
        for row in list(csv.reader(fh, delimiter=";"))[1:]:
            n, kind, name, size, mod, full = row
            g = groups.setdefault(n, Group(name, KIND[kind], []))
            g.files.append(FileInfo(full, int(size), datetime.strptime(mod, "%d.%m.%Y %H:%M").timestamp()))
    gs = list(groups.values())
    annotate(gs, check_disk=False)
    gs.sort(key=lambda g: g.wasted, reverse=True)
    return gs


def main():
    src, out = sys.argv[1], sys.argv[2]
    themes = sys.argv[3:] or ["midnight"]
    os.makedirs(out, exist_ok=True)
    app = QApplication(["x"])
    app.setFont(theme.app_font())
    groups = load_csv(src)
    for th in themes:
        settings = dict(A.DEFAULTS, theme=th)
        set_lang(settings["lang"])
        w = A.MainWindow(settings, A.Store(os.path.join(os.environ["APPDATA"], th + ".db")))
        w.resize(1280, 800)
        w.show()
        stats = {"files": 1482906, "errors": 41, "cloud": 312, "mft": ["C:", "D:", "F:"], "elapsed": 134.2}
        w.session.set_results(groups, stats, ["C:\\", "D:\\", "F:\\"], "name")
        w.results.reload()
        w.update_badges()
        # put a few copies in the basket, as a user would
        n = 0
        for g in w.session.groups:
            if g.kind == "identic" and not g.risk:
                for f in g.files:
                    if not w.session.is_keeper(g, f):
                        w.session.toggle(g, f)
                        n += 1
            if n >= 124:
                break
        w.results.refresh()
        idx = w.results.model.index(0, 0)
        w.results.view.setCurrentIndex(idx)
        w.update_badges()
        for page in ("results", "home", "review", "history", "settings"):
            w.go(page)
            for _ in range(5):
                app.processEvents()
            w.grab().save(os.path.join(out, f"{page}-{th}.png"))
        w.scan_page.start(["C:\\", "D:\\", "F:\\"])
        w.scan_page.on_event("scan", (1482906, r"F:\SteamLibrary\steamapps\common\Phasmophobia\Phasmophobia_Data"))
        w.scan_page.on_event("phase", "group")
        w.scan_page.on_event("candidates", 27245)
        w.scan_page.on_event("phase", "verify")
        w.scan_page.on_event("hash", (int(48.6 * 2**30), int(78.4 * 2**30)))
        w.stack.setCurrentWidget(w.scan_page)
        for _ in range(5):
            app.processEvents()
        w.grab().save(os.path.join(out, f"scan-{th}.png"))
        w.close()
    print("saved to", out)


if __name__ == "__main__":
    main()
