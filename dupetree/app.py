"""DupeTree main window: navigation, workers, settings and the cleanup / undo flow."""

import csv
import json
import os
import sys
import threading
import time
import traceback

from PySide6.QtCore import QThread, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QFileDialog, QHBoxLayout, QMainWindow, QStackedWidget, QWidget

from .engine.common import DEFAULT_EXCLUDES, IS_WIN, Cancelled, Options
from .engine.fmt import fmt_csv_time, fmt_int, fmt_size
from .engine.grouping import run_scan, verify_groups
from .engine.risk import classify
from .engine.space import map_location
from .engine.restore import restore
from .engine.scan import normalize_roots
from .engine.store import Store, data_dir
from .engine.winapi import dark_title_bar, is_admin, relaunch_as_admin, send_to_recycle_bin
from . import updater
from .i18n import plural, set_lang, tr
from .session import Session
from .ui import theme
from .ui.appicon import app_icon
from .ui.history import HistoryPage
from .ui.home import HomePage, ScanPage
from .ui.results import ResultsPage
from .ui.review import ReviewPage
from .ui.settings_page import SettingsPage
from .ui.space import SpacePage
from .ui.widgets import NavRail, Toast

from . import VERSION
DEFAULTS = dict(theme="midnight", accent=None, density="compact", lang="en", excludes=DEFAULT_EXCLUDES,
                min_mb=0.1, fast=IS_WIN, lock_risky=True, auto_update=True, roots=[], folders=[], preset="quick",
                tolerance=0.0, ignore_copy=True, verify=True, mode="name")
CSV_HEADERS = {"en": ["Group", "Type", "Name", "Size (bytes)", "Modified", "Full path"],
               "ro": ["Grup", "Tip", "Nume", "Mărime (octeți)", "Modificat", "Cale completă"]}
CSV_KINDS = {"en": {"identic": "Identical (confirmed by hash)", "egal": "Name + equal size (not verified)",
                    "apropiat": "Name + similar size (not verified)", "diferit": "Same name, different content"},
             "ro": {"identic": "Identice (confirmat prin hash)", "egal": "Nume + mărime egală (neverificat)",
                    "apropiat": "Nume + mărime apropiată (neverificat)", "diferit": "Același nume, conținut diferit"}}


def settings_path():
    return os.path.join(data_dir(), "settings.json")


def load_settings():
    s = dict(DEFAULTS)
    try:
        with open(settings_path(), encoding="utf-8") as fh:
            s.update(json.load(fh))
    except (OSError, ValueError):
        pass
    return s


def save_settings(s):
    try:
        with open(settings_path(), "w", encoding="utf-8") as fh:
            json.dump(s, fh, indent=2)
    except OSError:
        pass


class StopToken:
    """Looks like threading.Event to the engine; is_set() blocks while paused."""

    def __init__(self):
        self._stop = threading.Event()
        self._run = threading.Event()
        self._run.set()

    def is_set(self):
        self._run.wait()
        return self._stop.is_set()

    def set(self):
        self._stop.set()
        self._run.set()

    def pause(self, on):
        (self._run.clear if on else self._run.set)()


class Worker(QThread):
    event = Signal(str, object)
    ok = Signal(object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn
        self.stop = StopToken()

    def run(self):
        try:
            res = self.fn(self.stop, lambda kind, data=None: self.event.emit(kind, data))
        except Cancelled:
            self.cancelled.emit()
        except Exception as ex:  # noqa: BLE001
            traceback.print_exc()
            self.failed.emit(f"{type(ex).__name__}: {ex}")
        else:
            self.ok.emit(res)


class MainWindow(QMainWindow):
    def __init__(self, settings, store, start_roots=()):
        super().__init__()
        self.settings = settings
        self.store = store
        self.session = Session()
        self.session.lock_risky = settings.get("lock_risky", True)
        self.worker = None
        self.update_worker = None
        self.pending_update = None           # verified new exe, installed when DupeTree closes
        self.restart_after_update = False
        self.space_locs = []
        self.current = "home" if start_roots else "space"
        self.setWindowTitle("DupeTree" + ("  (" + tr("administrator") + ")" if IS_WIN and is_admin() else ""))
        self.setWindowIcon(app_icon())
        self.resize(1280, 800)
        self.setMinimumSize(1024, 640)
        self.apply_theme()
        self.build()
        if start_roots:
            self.home.add_roots(list(start_roots))
        for i, key in enumerate(("space", "home", "results", "review", "history", "settings"), 1):
            QShortcut(QKeySequence(f"Ctrl+{i}"), self, activated=lambda k=key: self.go(k))
        updater.cleanup()
        if settings.get("auto_update", True) and updater.can_update():
            QTimer.singleShot(4000, lambda: self.check_updates(quiet=True))

    # ---------- theme ----------
    def apply_theme(self):
        dark = True
        try:
            dark = QGuiApplication.styleHints().colorScheme() != Qt.ColorScheme.Light
        except AttributeError:
            pass
        t = theme.load(self.settings.get("theme", "midnight"), self.settings.get("accent"), dark)
        app = QApplication.instance()
        app.setPalette(theme.palette(t))
        app.setStyleSheet(theme.qss(t, self.settings.get("density", "compact")))
        dark_title_bar(int(self.winId()), t["base"] == "dark")

    # ---------- layout ----------
    def build(self):
        old = self.centralWidget()
        root = QWidget()
        root.setObjectName("Root")
        lay = QHBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.rail = NavRail()
        self.rail.changed.connect(self.go)
        self.stack = QStackedWidget()
        lay.addWidget(self.rail)
        lay.addWidget(self.stack, 1)
        self.space = SpacePage(self.settings, self.space_locs)
        self.space.startRequested.connect(self.start_space)
        self.space.stopRequested.connect(self.stop_scan)
        self.space.pauseToggled.connect(lambda on: self.worker and self.worker.stop.pause(on))
        self.space.relaunchRequested.connect(self.relaunch_admin)
        self.space.basketRequested.connect(self.add_space_items)
        self.space.duplicatesRequested.connect(self.find_duplicates_in)
        scans = self.store.scans()
        self.home = HomePage(self.settings, scans[0] if scans else None)
        self.home.startRequested.connect(self.start_scan)
        self.home.relaunchRequested.connect(self.relaunch_admin)
        self.scan_page = ScanPage()
        self.scan_page.pauseToggled.connect(lambda on: self.worker and self.worker.stop.pause(on))
        self.scan_page.stopRequested.connect(self.stop_scan)
        self.results = ResultsPage(self.session, self.settings)
        self.results.reviewRequested.connect(lambda: self.go("review"))
        self.results.exportRequested.connect(self.export)
        self.results.basketChanged.connect(self.update_badges)
        self.review = ReviewPage(self.session)
        self.review.backRequested.connect(lambda: self.go("results"))
        self.review.changed.connect(self.results.refresh)
        self.review.verifyRequested.connect(self.verify)
        self.review.executeRequested.connect(self.execute)
        self.history = HistoryPage(self.store)
        self.history.restoreRequested.connect(self.restore_from_history)
        self.history.openScanRequested.connect(self.open_scan)
        self.settings_page = SettingsPage(self.settings)
        self.settings_page.changed.connect(self.change_settings)
        self.settings_page.checkUpdates.connect(self.check_updates)
        self.pages = {"space": self.space, "home": self.home, "scan": self.scan_page, "results": self.results,
                      "review": self.review, "history": self.history, "settings": self.settings_page}
        for p in self.pages.values():
            self.stack.addWidget(p)
        self.setCentralWidget(root)
        if old is not None:
            old.deleteLater()
        self.toast_w = Toast(root)
        self.go(self.current)
        self.update_badges()

    def go(self, key):
        if key == "home" and self.worker and isinstance(self.worker.fn, ScanJob):
            key = "scan"
        self.current = key
        page = self.pages[key]
        if key == "review":
            self.review.reload()
        elif key == "history":
            self.history.reload()
        self.stack.setCurrentWidget(page)
        self.rail.select("home" if key == "scan" else key)
        target = self.results.view if key == "results" else page
        target.setFocus(Qt.OtherFocusReason)

    def update_badges(self):
        n = len(self.session.groups)
        self.rail.set_badge("results", "" if not n else (f"{n / 1000:.1f}k" if n >= 1000 else str(n)))
        b = len(self.session.checked)
        self.rail.set_badge("review", "" if not b else (f"{b / 1000:.1f}k" if b >= 1000 else str(b)))

    def toast(self, text, action=None, callback=None, ms=6000):
        self.toast_w.show_message(text, action, callback, ms)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if getattr(self, "toast_w", None) and self.toast_w.isVisible():
            self.toast_w.reposition()

    # ---------- settings ----------
    def change_settings(self, patch):
        self.settings.update(patch)
        self._remember_home()
        save_settings(self.settings)
        if "lang" in patch:
            set_lang(self.settings["lang"])
        if "lock_risky" in patch:
            self.session.lock_risky = patch["lock_risky"]
        self.apply_theme()
        if self.worker is None:
            QTimer.singleShot(0, self.build)     # rebuild after the click handler returns

    def _remember_home(self):
        self.settings["roots"] = self.home.selected
        self.settings["roots_chosen"] = True
        self.settings["folders"] = self.home.folders
        self.settings["preset"] = self.home.preset

    # ---------- scan ----------
    def start_scan(self, roots, o):
        if self.worker:
            return
        self._remember_home()
        if self.home.preset == "custom":
            self.settings.update(o)
        save_settings(self.settings)
        opts = Options(mode=o["mode"], tolerance_pct=o["tolerance"],
                       min_size=max(1, int(o["min_mb"] * 1024 * 1024)), ignore_copy_suffix=o["ignore_copy"],
                       verify_hash=o["verify"] or o["mode"] == "content", fast=o["fast"],
                       exclude_dirs={x.strip().lower() for x in o["excludes"].split(",") if x.strip()})
        job = ScanJob(normalize_roots(roots), opts, self.store)
        self.worker = Worker(job, self)
        self.worker.event.connect(self.scan_page.on_event)
        self.worker.ok.connect(self._scan_done)
        self.worker.failed.connect(self._scan_failed)
        self.worker.cancelled.connect(self._scan_cancelled)
        self.worker.finished.connect(self._worker_finished)
        self.scan_page.start(roots)
        self.go("scan")
        self.worker.start()

    # ---------- Space Map ----------
    def start_space(self, roots, fast):
        if self.worker:
            self.toast(tr("Please wait for the current task to finish."))
            return
        save_settings(self.settings)
        self.worker = Worker(SpaceJob(roots, fast), self)
        self.worker.event.connect(self.space.on_event)
        self.worker.ok.connect(self._space_done)
        self.worker.failed.connect(lambda m: (self.space.scan_finished(False),
                                              self.toast(tr("Mapping stopped with an error: {msg}", msg=m), ms=12000)))
        self.worker.cancelled.connect(lambda: (self.space.scan_finished(False), self.toast(tr("Mapping stopped."))))
        self.worker.finished.connect(self._space_finished)
        self.space.scan_started(roots)
        self.go("space")
        self.worker.start()

    def _space_finished(self):
        self.worker = None

    def _space_done(self, locs):
        self.space_locs = locs
        self.space.scan_finished(True)
        self.space.show_map(locs)
        files = sum(ix.total_files for ix in locs)
        secs = sum(ix.elapsed for ix in locs)
        self.toast(tr("Mapped {files} in {s} s.", files=plural(files, "{n} file", "{n} files"), s=f"{secs:.1f}"))

    def add_space_items(self, items):
        added = 0
        for path, size, mtime, is_dir, files in items:
            risk = classify(os.path.join(path, "x") if is_dir else path)
            added += self.session.add_space_item(path, size, mtime, risk, files)
        self.update_badges()
        self.results.refresh()
        if added:
            name = os.path.basename(items[0][0].rstrip("\\/")) or items[0][0]
            self.toast(tr("Added {name} to the cleanup basket.", name=name), tr("Review"), lambda: self.go("review"))
        else:
            self.toast(tr("Already in the cleanup basket."))

    def find_duplicates_in(self, path):
        self.home.selected = []
        self.home.add_roots([path])
        self.go("home")

    def stop_scan(self):
        if self.worker:
            self.worker.stop.set()

    def _worker_finished(self):
        self.worker = None
        self.scan_page.done()

    def _scan_done(self, res):
        groups, stats, roots, mode, sid = res
        self.session.set_results(groups, stats, roots, mode, sid)
        self.results.reload()
        self.update_badges()
        self.worker = None
        self.go("results")
        bits = [tr("Done in {s} s: {n} files scanned.", s=f"{stats['elapsed']:.1f}", n=fmt_int(stats["files"]))]
        if stats["mft"]:
            bits.append(tr("Fast MFT read on {drives}.", drives=", ".join(stats["mft"])))
        if stats["errors"]:
            bits.append(tr("{n} could not be read.", n=fmt_int(stats["errors"])))
        if stats["cloud"]:
            bits.append(tr("{n} cloud-only files skipped.", n=fmt_int(stats["cloud"])))
        self.toast(" ".join(bits), ms=9000)

    def _scan_failed(self, msg):
        self.go("home")
        self.toast(tr("The scan stopped with an error: {msg}", msg=msg), ms=12000)

    def _scan_cancelled(self):
        self.worker = None
        self.go("home")
        self.toast(tr("Scan stopped."))

    def relaunch_admin(self, roots):
        if relaunch_as_admin(roots):
            self.close()
        else:
            self.toast(tr("Could not restart as administrator."))

    def open_scan(self, sid):
        groups = self.store.load_scan(sid)
        meta = next((s for s in self.store.scans() if s["id"] == sid), {})
        self.session.set_results(groups, {"files": meta.get("files", 0)}, meta.get("roots", []),
                                 meta.get("mode", "name"), sid)
        self.results.reload()
        self.update_badges()
        self.go("results")

    # ---------- verify (review) ----------
    def verify(self, groups):
        if self.worker:
            return
        self.review.set_busy(True, tr("Comparing file contents…"))
        self.worker = Worker(lambda stop, emit: verify_groups(groups, stop, emit), self)
        self.worker.event.connect(lambda k, d: k == "hash" and self.review.set_progress(*d))
        self.worker.ok.connect(lambda new: self._verified(groups, new))
        self.worker.failed.connect(lambda m: self.toast(m))
        self.worker.finished.connect(self._job_finished)
        self.worker.start()

    def _verified(self, old, new):
        before = len(self.session.checked)
        self.session.replace_groups(old, new)
        same = sum(1 for g in new if g.kind == "identic")
        self.results.reload()
        self.toast(tr("Verified: {a} identical, {b} different. {c} files left the basket.",
                      a=fmt_int(same), b=fmt_int(len(new) - same),
                      c=fmt_int(before - len(self.session.checked))))

    def _job_finished(self):
        self.worker = None
        self.review.set_busy(False)
        if self.current == "review":
            self.review.reload()
        self.update_badges()

    # ---------- cleanup + undo ----------
    def execute(self, pairs):
        if self.worker or not pairs:
            return
        self.review.set_busy(True, tr("Moving files to the Recycle Bin…"))

        def job(stop, emit):
            out, total = [], len(pairs)
            for i in range(0, total, 200):
                chunk = pairs[i:i + 200]
                err = None
                try:
                    send_to_recycle_bin([f.path for f, _ in chunk])
                except OSError as ex:
                    err = str(ex)
                for f, g in chunk:
                    out.append((f, g, "failed" if os.path.lexists(f.path) else "recycled"))
                emit("progress", (min(i + 200, total), total))
                if err and all(st == "failed" for *_, st in out):
                    raise OSError(err)
            return out

        self.worker = Worker(job, self)
        self.worker.event.connect(lambda k, d: k == "progress" and self.review.set_progress(*d))
        self.worker.ok.connect(self._executed)
        self.worker.failed.connect(lambda m: self.toast(tr("Nothing was moved: {msg}", msg=m), ms=10000))
        self.worker.finished.connect(self._job_finished)
        self.worker.start()

    def _executed(self, out):
        at = time.time()
        cid = self.store.add_cleanup([(f.path, f.size, st) for f, g, st in out])
        moved = [(f, g) for f, g, st in out if st == "recycled"]
        failed = [(f, g) for f, g, st in out if st == "failed"]
        self.session.remove_files(moved)
        self.space.on_removed([f.path for f, g in moved if g.kind == "space"])
        self.results.reload()
        self.update_badges()
        freed = sum(f.size for f, _ in moved)
        msg = tr("Moved {files} to the Recycle Bin, freed {size}.",
                 files=plural(len(moved), "{n} file", "{n} files"), size=fmt_size(freed))
        if failed:
            msg += " " + tr("{n} could not be moved (open in another app or no permission) and stay in the basket.",
                            n=fmt_int(len(failed)))
        self.go("space" if any(g.kind == "space" for _, g, _st in out) else "results")
        self.toast(msg, tr("Undo"), lambda: self.undo(cid, at, moved), ms=10000)

    def undo(self, cid, at, pairs):
        self._restore(cid, [f.path for f, _ in pairs], at, pairs)

    def restore_from_history(self, cid, paths):
        self._restore(cid, paths, self.store.cleanup_time(cid), None)

    def _restore(self, cid, paths, since, pairs):
        if self.worker:
            self.toast(tr("Please wait for the current task to finish."))
            return
        self.worker = Worker(lambda stop, emit: restore(paths, since), self)

        def done(res):
            restored, missing, failed = res
            back = set(paths) - set(missing) - set(failed)
            self.store.mark_restored(cid, sorted(back))
            self.space.on_restored(sorted(back))
            if pairs:
                self.session.restore_files([(f, g) for f, g in pairs if f.path in back])
                self.results.reload()
            msg = tr("Restored {files}.", files=plural(len(back), "{n} file", "{n} files"))
            if missing:
                msg += " " + tr("{n} are no longer in the Recycle Bin.", n=fmt_int(len(missing)))
            if failed:
                msg += " " + tr("{n} could not be restored.", n=fmt_int(len(failed)))
            self.toast(msg)
            if self.current == "history":
                self.history.reload()
        self.worker.ok.connect(done)
        self.worker.failed.connect(lambda m: self.toast(m))
        self.worker.finished.connect(self._job_finished)
        self.worker.start()

    # ---------- export ----------
    def export(self, fmt_key):
        groups = self.session.groups
        if not groups:
            self.toast(tr("There are no results to export."))
            return
        ext = "json" if fmt_key == "json" else "csv"
        path, _ = QFileDialog.getSaveFileName(self, tr("Export results"), f"duplicates.{ext}",
                                              f"{ext.upper()} (*.{ext})")
        if not path:
            return
        try:
            write_export(path, fmt_key, groups)
        except OSError as ex:
            self.toast(tr("Could not save the file: {msg}", msg=str(ex)))
            return
        self.toast(tr("Exported {n} to {path}", n=plural(len(groups), "{n} group", "{n} groups"), path=path))

    # ---------- updates ----------
    def check_updates(self, quiet=False):
        if not updater.can_update():
            if not quiet:
                self.toast(tr("Updates work only in DupeTree.exe, not when running from source."))
            return
        if self.update_worker or self.pending_update:
            return
        self.update_worker = Worker(lambda stop, emit: updater.check(), self)
        self.update_worker.ok.connect(lambda info: self._update_found(info, quiet))
        self.update_worker.failed.connect(
            lambda m: quiet or self.toast(tr("Could not check for updates: {msg}", msg=m), ms=12000))
        self.update_worker.finished.connect(self._update_finished)
        self.update_worker.start()

    def _update_found(self, info, quiet):
        if info:
            self.toast(tr("DupeTree {v} is available.", v=info["version"]), tr("Update"),
                       lambda: self.download_update(info), ms=30000)
        elif not quiet:
            self.toast(tr("DupeTree is up to date ({v}).", v=VERSION))

    def download_update(self, info):
        if self.update_worker:
            return
        self.toast(tr("Downloading DupeTree {v}…", v=info["version"]), ms=600000)
        dest = updater.staged_path()
        self.update_worker = Worker(lambda stop, emit: updater.download(info, dest, stop=stop), self)
        self.update_worker.ok.connect(lambda path: self._update_ready(path, info["version"]))
        self.update_worker.failed.connect(lambda m: self.toast(tr("The update failed: {msg}", msg=m), ms=12000))
        self.update_worker.finished.connect(self._update_finished)
        self.update_worker.start()

    def _update_ready(self, path, version):
        self.pending_update = path
        self.toast(tr("DupeTree {v} is ready. It installs when you close DupeTree.", v=version),
                   tr("Restart now"), self._restart_for_update, ms=60000)

    def _restart_for_update(self):
        if self.worker:
            self.toast(tr("Please wait for the current task to finish."))
            return
        self.restart_after_update = True
        self.close()

    def _update_finished(self):
        self.update_worker = None

    def closeEvent(self, e):
        if self.worker:
            self.worker.stop.set()
            self.worker.wait(3000)
        if self.update_worker:
            self.update_worker.stop.set()
            self.update_worker.wait(3000)
        if self.pending_update:
            try:
                updater.install(self.pending_update, restart=self.restart_after_update)
            except OSError:
                pass                         # the old exe keeps working; the next start offers the update again
        self._remember_home()
        save_settings(self.settings)
        super().closeEvent(e)


class ScanJob:
    def __init__(self, roots, opts, store):
        self.roots, self.opts, self.store = roots, opts, store

    def __call__(self, stop, emit):
        groups, stats = run_scan(self.roots, self.opts, stop, emit)
        try:
            sid = self.store.save_scan(self.roots, self.opts.mode, groups, stats)
        except Exception:  # noqa: BLE001 - history is a convenience, never fail the scan
            sid = None
        return groups, stats, self.roots, self.opts.mode, sid


class SpaceJob:
    def __init__(self, roots, fast):
        self.roots, self.fast = roots, fast

    def __call__(self, stop, emit):
        out = []
        for k, root in enumerate(self.roots):
            t0 = time.monotonic()
            ix = map_location(root, self.fast, stop, lambda frac, n, k=k: emit("space", (k, frac, n)))
            ix.elapsed = time.monotonic() - t0
            emit("space_done", k)
            out.append(ix)
        return out


def write_export(path, fmt_key, groups):
    if fmt_key == "json":
        data = [dict(group=n, kind=g.kind, risk=g.risk, reclaimable=g.wasted,
                     files=[dict(path=f.path, size=f.size, modified=f.mtime) for f in g.files])
                for n, g in enumerate(groups, 1)]
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
        return
    lang = "ro" if fmt_key == "csv-ro" else "en"
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(CSV_HEADERS[lang])
        for n, g in enumerate(groups, 1):
            for f in sorted(g.files, key=lambda f: f.mtime):
                w.writerow([n, CSV_KINDS[lang][g.kind], os.path.basename(f.path), f.size,
                            fmt_csv_time(f.mtime), f.path])


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    if IS_WIN:
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DupeTree.App.2")
        except (AttributeError, OSError):
            pass
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv[:1])
    app.setApplicationName("DupeTree")
    app.setApplicationVersion(VERSION)
    app.setFont(theme.app_font())
    settings = load_settings()
    set_lang(settings.get("lang", "en"))
    store = Store()
    w = MainWindow(settings, store, start_roots=argv[1:])
    w.show()
    return app.exec()
