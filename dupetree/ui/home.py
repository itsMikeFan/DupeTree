"""Home (choose locations + preset) and Scan (progress) screens."""

import os
import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout,
                               QLineEdit, QScrollArea, QSizePolicy, QWidget)

from . import icons
from .theme import tokens
from .widgets import (Banner, Card, ProgressRing, Stepper, UsageBar, button, hbox, label,
                      repolish, vbox)
from ..engine.common import DEFAULT_EXCLUDES, IS_WIN
from ..engine.fmt import fmt_int, fmt_size, shorten_middle
from ..engine.winapi import drive_info, is_admin, list_drives
from ..i18n import plural, tr

PRESETS = (("quickest", "Quickest", "Files over 10 MB with the same name and size, fast NTFS scan, no hashing. A first look in seconds; matches are not confirmed."),
           ("quick", "Quick", "Same name and size, confirmed by hash. Ignores \" - Copy\", \"(1)\" and \"Copy of\". Best first scan."),
           ("thorough", "Thorough", "Identical content under any name. Groups by exact size, then hashes. Slower on big drives."),
           ("custom", "Custom", "Choose size tolerance, minimum size, hashing and fast NTFS scan yourself."))


class LocationCard(Card):
    removed = Signal(str)

    def __init__(self, path, info=None, removable_folder=False):
        super().__init__(selectable=True)
        self.path = path
        t = tokens()
        self.setMinimumHeight(118)
        ic = label()
        name = "usb" if info and info["removable"] else ("drive" if info else "folder")
        ic.setPixmap(icons.pixmap(name, t["text.secondary"], 20))
        self.check = label()
        self.check.setFixedSize(18, 18)
        title = label(path if info else os.path.basename(path.rstrip("\\/")) or path, "heading")
        top = hbox(ic, title, None, self.check, spacing=8)
        if info:
            kind = info["label"] or (tr("Removable drive") if info["removable"] else tr("Local drive"))
            sub = label(kind, "secondary")
            used = info["used"] / info["total"] if info["total"] else 0
            bar = UsageBar(used)
            usage = label(tr("{used} of {total} used", used=fmt_size(info["used"]),
                             total=fmt_size(info["total"])) if info["total"] else "", "caption")
            fs = info["fs"] or ""
            fast = fs == "NTFS"
            tag = label((fs + " · " if fs else "") + (tr("fast") if fast else tr("normal")), "caption",
                        tone="ok" if fast else None)
            lay = vbox(top, sub, 6, bar, hbox(usage, None, tag), spacing=4, margins=(14, 12, 14, 12))
        else:
            sub = label(shorten_middle(path, 44), "caption")
            sub.setToolTip(path)
            rm = button(tr("Remove"), "ghost")
            rm.clicked.connect(lambda: self.removed.emit(self.path))
            lay = vbox(top, sub, None, hbox(None, rm), spacing=4, margins=(14, 12, 14, 8))
        self.setLayout(lay)
        self.setAccessibleName(path)

    def setSelected(self, on):
        super().setSelected(on)
        t = tokens()
        self.check.setPixmap(icons.pixmap("check", t["accent.on"], 18) if on else icons.pixmap("plus", t["text.secondary"], 18))
        self.check.setStyleSheet(f"background:{t['accent']}; border-radius:4px;" if on else "")


class HomePage(QWidget):
    startRequested = Signal(list, dict)
    relaunchRequested = Signal(list)

    def __init__(self, settings, last_scan=None):
        super().__init__()
        self.setObjectName("Page")
        self.settings = settings
        self.selected = list(settings.get("roots") or [])
        if not self.selected and not settings.get("roots_chosen"):
            self.selected = [d for d in list_drives() if not drive_info(d)["removable"]]
        self.folders = list(settings.get("folders") or [])
        self.preset = settings.get("preset", "quick")

        title = label(tr("Find duplicates"), "display")
        sub = label(tr("Pick where to look, choose how to search, and scan. Nothing is deleted without your review."),
                    "secondary", wrap=True)
        self.grid = QGridLayout()
        self.grid.setSpacing(12)
        add = button("+  " + tr("Add folder"))
        add.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        add.clicked.connect(self._add_folder)
        excl = settings.get("excludes", "")
        skip = label(tr("Skipping folders named: {list}", list=shorten_middle(excl, 90)), "caption", wrap=True)
        skip.setToolTip(excl)
        self.preset_cards = {}
        prow = hbox(spacing=12)
        for key, name, text in PRESETS:
            c = Card(selectable=True)
            c.setLayout(vbox(label(tr(name), "heading"), label(tr(text), "secondary", wrap=True), None,
                             spacing=4, margins=(16, 14, 16, 14)))
            c.setMinimumHeight(96)
            c.clicked.connect(lambda k=key: self._set_preset(k))
            self.preset_cards[key] = c
            prow.addWidget(c)
        self.custom = self._custom_panel()
        self.banner = Banner(tr("Fast NTFS scan reads the drive index directly and needs administrator rights."))
        rb = self.banner.add(button(tr("Restart as administrator"), "primary"))
        nb = self.banner.add(button(tr("Scan without it")))
        rb.clicked.connect(lambda: self.relaunchRequested.emit(self._roots()))
        nb.clicked.connect(lambda: self._start(force_normal=True))
        self.banner.hide()

        content = QWidget()
        content.setLayout(vbox(title, sub, 20, label(tr("Locations"), "heading"), self.grid,
                               hbox(add, 12, skip, spacing=0), 20, label(tr("How to search"), "heading"),
                               prow, self.custom, None, spacing=10, margins=(24, 20, 24, 20)))
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setWidget(content)

        footer = QFrame()
        footer.setObjectName("Footer")
        self.summary = label("", "heading")
        self.summary2 = label("", "caption")
        if last_scan:
            self.summary2.setText(tr("Last scan: {when}, {size} found",
                                     when=time.strftime("%Y-%m-%d %H:%M", time.localtime(last_scan["at"])),
                                     size=fmt_size(last_scan["reclaimable"])))
        self.start_btn = button(tr("Start scan"), "primary", "large")
        self.start_btn.clicked.connect(lambda: self._start())
        footer.setLayout(vbox(self.banner, hbox(vbox(self.summary, self.summary2, spacing=2), None, self.start_btn),
                              spacing=10, margins=(24, 14, 24, 16)))
        self.setLayout(vbox(sc, footer, spacing=0))
        self._build_cards()
        self._set_preset(self.preset)

    # ---------- locations ----------
    def _build_cards(self):
        while self.grid.count():
            it = self.grid.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        cards = []
        for root in list_drives():
            cards.append(LocationCard(root, drive_info(root)))
        for f in self.folders:
            c = LocationCard(f, removable_folder=True)
            c.removed.connect(self._remove_folder)
            cards.append(c)
        valid = {c.path for c in cards}
        self.selected = [p for p in self.selected if p in valid]
        for i, c in enumerate(cards):
            c.setSelected(c.path in self.selected)
            c.clicked.connect(lambda c=c: self._toggle(c))
            self.grid.addWidget(c, i // 4, i % 4)
        for col in range(4):
            self.grid.setColumnStretch(col, 1)
        self._update_summary()

    def _toggle(self, card):
        if card.path in self.selected:
            self.selected.remove(card.path)
        else:
            self.selected.append(card.path)
        card.setSelected(card.path in self.selected)
        self._update_summary()

    def _add_folder(self):
        d = QFileDialog.getExistingDirectory(self, tr("Choose a folder to scan"))
        if d:
            d = os.path.normpath(d)
            if d not in self.folders:
                self.folders.append(d)
            if d not in self.selected:
                self.selected.append(d)
            self._build_cards()

    def add_roots(self, roots):
        for r in roots:
            if r not in list_drives() and r not in self.folders:
                self.folders.append(r)
            if r not in self.selected:
                self.selected.append(r)
        self._build_cards()

    def _remove_folder(self, path):
        self.folders.remove(path)
        if path in self.selected:
            self.selected.remove(path)
        self._build_cards()

    def _roots(self):
        return list(self.selected)

    # ---------- presets ----------
    def _set_preset(self, key):
        self.preset = key
        for k, c in self.preset_cards.items():
            c.setSelected(k == key)
        self.custom.setVisible(key == "custom")
        self._update_summary()

    def _custom_panel(self):
        st = self.settings
        box = Card()
        self.c_content = QCheckBox(tr("Match by content only (any file name)"))
        self.c_content.setChecked(st.get("mode", "name") == "content")
        self.c_tol = QDoubleSpinBox()
        self.c_tol.setRange(0, 50)
        self.c_tol.setSingleStep(0.5)
        self.c_tol.setSuffix(" %")
        self.c_tol.setValue(st.get("tolerance", 0.0))
        self.c_min = QDoubleSpinBox()
        self.c_min.setRange(0, 100000)
        self.c_min.setDecimals(1)
        self.c_min.setSingleStep(0.1)
        self.c_min.setSuffix(" MB")
        self.c_min.setValue(st.get("min_mb", 0.1))
        self.c_copy = QCheckBox(tr("Ignore copy suffixes (\" - Copy\", \"(1)\", \"Copy of\")"))
        self.c_copy.setChecked(st.get("ignore_copy", True))
        self.c_hash = QCheckBox(tr("Confirm content by hash (slower, but certain)"))
        self.c_hash.setChecked(st.get("verify", True))
        self.c_fast = QCheckBox(tr("Fast NTFS scan (reads the drive index, needs administrator)"))
        self.c_fast.setChecked(st.get("fast", IS_WIN))
        self.c_fast.setEnabled(IS_WIN)
        self.c_excl = QLineEdit(st.get("excludes", ""))
        self.c_excl.setPlaceholderText(tr("Folder names, separated by commas"))

        def mode_changed():
            name_mode = not self.c_content.isChecked()
            for w in (self.c_tol, self.c_copy, self.c_hash):
                w.setEnabled(name_mode)
        self.c_content.toggled.connect(mode_changed)
        mode_changed()
        for w in (self.c_content, self.c_copy, self.c_hash, self.c_fast):
            w.toggled.connect(self._update_summary)
        self.c_min.valueChanged.connect(self._update_summary)
        row = lambda text, w: hbox(_w(label(text, "secondary"), 150), w, None)  # noqa: E731
        box.setLayout(vbox(label(tr("Custom options"), "heading"), self.c_content,
                           row(tr("Size tolerance"), self.c_tol), row(tr("Minimum file size"), self.c_min),
                           self.c_copy, self.c_hash, self.c_fast,
                           row(tr("Skip folders named"), self.c_excl), spacing=10, margins=(16, 14, 16, 16)))
        self.c_excl.setMinimumWidth(480)
        return box

    def options(self):
        """The scan options as a plain dict (also saved to settings)."""
        st = self.settings
        if self.preset == "custom":
            return dict(mode="content" if self.c_content.isChecked() else "name",
                        tolerance=self.c_tol.value(), min_mb=self.c_min.value(),
                        ignore_copy=self.c_copy.isChecked(), verify=self.c_hash.isChecked(),
                        fast=self.c_fast.isChecked() and IS_WIN, excludes=self.c_excl.text())
        if self.preset == "quickest":
            return dict(mode="name", tolerance=0.0, min_mb=9.9, ignore_copy=False, verify=False,
                        fast=IS_WIN, excludes=DEFAULT_EXCLUDES)
        return dict(mode="content" if self.preset == "thorough" else "name", tolerance=0.0,
                    min_mb=st.get("min_mb", 0.1), ignore_copy=True, verify=True,
                    fast=st.get("fast", IS_WIN) and IS_WIN, excludes=st.get("excludes", ""))

    def _update_summary(self, *_):
        if not hasattr(self, "summary"):
            return
        o = self.options()
        n = len(self.selected)
        parts = [plural(n, "{n} location", "{n} locations") if n else tr("No location selected"),
                 tr({"quickest": "Quickest", "quick": "Quick", "thorough": "Thorough", "custom": "Custom"}[self.preset]),
                 tr("files over {size}", size=f"{o['min_mb']:g} MB")]
        if o["fast"]:
            parts.append(tr("fast NTFS scan"))
        self.summary.setText(" · ".join(parts))
        self.start_btn.setEnabled(n > 0)

    def _start(self, force_normal=False):
        roots = self._roots()
        if not roots:
            return
        o = self.options()
        if o["fast"] and IS_WIN and not is_admin() and not force_normal:
            self.banner.show()
            return
        if force_normal:
            o["fast"] = False
        self.banner.hide()
        self.startRequested.emit(roots, o)


def _w(w, width):
    w.setFixedWidth(width)
    return w


class ScanPage(QWidget):
    pauseToggled = Signal(bool)
    stopRequested = Signal()

    PHASES = ("Find files", "Group", "Verify content")

    def __init__(self):
        super().__init__()
        self.setObjectName("Page")
        self.title = label(tr("Scanning"), "display")
        self.sub = label(tr("You can keep using your PC. Pause keeps your progress; Stop cancels the scan."),
                         "secondary", wrap=True)
        self.stepper = Stepper(self.PHASES)
        self.ring = ProgressRing()
        self.what = label("", "heading")
        self.where = label("", "mono")
        self.where.setWordWrap(False)
        self.tiles = {}
        tiles = hbox(spacing=12)
        for key, text in (("files", "Files scanned"), ("cand", "Candidates"), ("bytes", "Verified so far"),
                          ("eta", "Time left")):
            c = Card()
            v = label("–", "title")
            c.setLayout(vbox(label(tr(text), "secondary"), v, spacing=4, margins=(14, 12, 14, 12)))
            self.tiles[key] = v
            tiles.addWidget(c)
        self.pause_btn = button(tr("Pause"))
        self.pause_btn.setCheckable(True)
        self.pause_btn.toggled.connect(self._pause)
        stop = button(tr("Stop"))
        stop.clicked.connect(self.stopRequested.emit)
        right = vbox(self.what, self.where, 14, tiles, 16, hbox(self.pause_btn, stop, None), None, spacing=4)
        self.note = label("", "caption", wrap=True)
        self.setLayout(vbox(hbox(self.title, None), self.sub, 18, self.stepper, 18,
                            hbox(self.ring, 32, right, spacing=0), 16, self.note, None, spacing=4,
                            margins=(24, 20, 24, 24)))

    def start(self, roots):
        self.title.setText(tr("Scanning {what}", what=plural(len(roots), "{n} location", "{n} locations")))
        self.stepper.set(0)
        self.ring.set(None, tr("finding files"))
        self.what.setText(tr("Walking folders"))
        self.where.setText("")
        for v in self.tiles.values():
            v.setText("–")
        self.pause_btn.setChecked(False)
        self.note.setText("")
        self._t0 = time.monotonic()
        self._hash_t0 = None

    def _pause(self, on):
        self.pause_btn.setText(tr("Resume") if on else tr("Pause"))
        self.pauseToggled.emit(on)

    def on_event(self, kind, data):
        if kind == "scan":
            n, where = data
            self.tiles["files"].setText(fmt_int(n))
            self.where.setText(shorten_middle(where, 96))
        elif kind == "phase":
            if data == "group":
                self.stepper.set(1)
                self.ring.set(None, tr("grouping"))
                self.what.setText(tr("Grouping candidates"))
            elif data == "verify":
                self.stepper.set(2)
                self.ring.set(0.0, tr("verifying"))
                self.what.setText(tr("Hashing candidate files"))
                self._hash_t0 = time.monotonic()
        elif kind == "hash":
            done, total = data
            frac = 1.0 if total <= 0 else min(1.0, done / total)
            self.ring.set(frac, tr("verifying"))
            self.tiles["bytes"].setText(tr("{done} of {total}", done=fmt_size(min(done, total)),
                                           total=fmt_size(total)))
            if self._hash_t0 and done > 0 and frac < 1:
                el = time.monotonic() - self._hash_t0
                left = el * (total - done) / done
                self.tiles["eta"].setText(_eta(left))
        elif kind == "candidates":
            self.tiles["cand"].setText(fmt_int(data))

    def done(self):
        self.ring.stop()


def _eta(sec):
    if sec < 60:
        return tr("under a minute")
    if sec < 3600:
        return tr("about {n} min", n=int(sec // 60) + 1)
    return tr("about {h} h {m} min", h=int(sec // 3600), m=int(sec % 3600 // 60))
