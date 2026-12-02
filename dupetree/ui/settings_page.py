"""Settings: theme gallery, accent, density, language, scan defaults, safety."""

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFrame,
                               QGridLayout, QLineEdit, QRadioButton, QScrollArea, QToolButton, QWidget)

from .theme import ACCENT_PRESETS, available_themes, tokens
from .widgets import Card, button, hbox, label, vbox
from ..engine.common import DEFAULT_EXCLUDES, IS_WIN
from ..engine.store import data_dir
from .. import VERSION
from ..i18n import tr


class ThemePreview(QWidget):
    """A tiny window drawn in the theme's own colours."""

    def __init__(self, colours):
        super().__init__()
        self.c = colours
        self.setFixedHeight(84)

    def paintEvent(self, _):
        c = self.c
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setPen(QColor(c["border.subtle"]))
        p.setBrush(QColor(c["bg.app"]))
        p.drawRoundedRect(r, 8, 8)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c["bg.surface"]))
        p.drawRoundedRect(QRectF(1, 1, 18, self.height() - 2), 7, 7)
        p.setBrush(QColor(c["accent"]))
        p.drawRoundedRect(QRectF(5, 8, 10, 10), 3, 3)
        p.setBrush(QColor(c["text.primary"]))
        p.drawRoundedRect(QRectF(28, 10, 70, 7), 3, 3)
        p.setBrush(QColor(c["bg.surface"]))
        p.drawRoundedRect(QRectF(28, 26, self.width() - 38, 46), 6, 6)
        for i, tok in enumerate(("status.confirmed", "status.likely", "status.caution")):
            p.setBrush(QColor(c[tok]))
            p.drawRoundedRect(QRectF(36, 34 + i * 12, 26, 6), 3, 3)
            p.setBrush(QColor(c["text.secondary"]))
            p.drawRoundedRect(QRectF(68, 34 + i * 12, 60, 6), 3, 3)
        p.setBrush(QColor(c["accent"]))
        p.drawRoundedRect(QRectF(self.width() - 52, 58, 36, 10), 4, 4)


class SettingsPage(QWidget):
    changed = Signal(dict)         # partial settings to merge and apply
    checkUpdates = Signal()

    def __init__(self, settings):
        super().__init__()
        self.setObjectName("Page")
        self.st = settings
        content = QWidget()
        lay = vbox(spacing=10, margins=(24, 20, 24, 24))
        content.setLayout(lay)
        lay.addWidget(label(tr("Settings"), "display"))

        # ---- appearance
        lay.addSpacing(10)
        lay.addWidget(label(tr("Theme"), "heading"))
        grid = QGridLayout()
        grid.setSpacing(12)
        themes = available_themes()
        cards = [("system", tr("System (follow Windows)"), None)] + [(i, n, c) for i, n, _b, c in themes]
        for k, (tid, name, colours) in enumerate(cards):
            card = Card(selectable=True)
            preview = ThemePreview(colours or dict(themes[0][3]))
            card.setLayout(vbox(preview, label(name, "heading"), spacing=8, margins=(12, 12, 12, 12)))
            card.setSelected(settings.get("theme", "midnight") == tid)
            card.clicked.connect(lambda tid=tid: self.changed.emit({"theme": tid}))
            card.setAccessibleName(name)
            grid.addWidget(card, k // 3, k % 3)
        for col in range(3):
            grid.setColumnStretch(col, 1)
        lay.addLayout(grid)
        lay.addWidget(label(tr("Add your own: drop a theme .json file into {path}",
                               path=data_dir() + ("\\" if IS_WIN else "/") + "themes"), "caption", wrap=True))

        lay.addSpacing(12)
        lay.addWidget(label(tr("Accent colour"), "heading"))
        row = hbox(spacing=10)
        cur = (settings.get("accent") or "").lower()
        for col in ACCENT_PRESETS:
            b = QToolButton()
            b.setFixedSize(30, 30)
            b.setCursor(Qt.PointingHandCursor)
            ring = tokens()["text.primary"] if cur == col.lower() else "transparent"
            b.setStyleSheet(f"QToolButton {{ background: {col}; border-radius: 15px; border: 3px solid {ring}; }}"
                            f"QToolButton:focus {{ border: 3px solid {tokens()['text.primary']}; }}")
            b.setToolTip(col)
            b.setAccessibleName(tr("Accent {colour}", colour=col))
            b.clicked.connect(lambda _=False, col=col: self.changed.emit({"accent": col}))
            row.addWidget(b)
        custom = button(tr("Custom…"))
        custom.clicked.connect(self._pick_accent)
        reset = button(tr("Theme default"), "ghost")
        reset.clicked.connect(lambda: self.changed.emit({"accent": None}))
        row.addWidget(custom)
        row.addWidget(reset)
        row.addStretch(1)
        lay.addLayout(row)

        lay.addSpacing(12)
        lay.addWidget(label(tr("Row density"), "heading"))
        dg = QButtonGroup(self)
        drow = hbox(spacing=16)
        for key, text in (("compact", "Compact"), ("comfortable", "Comfortable")):
            r = QRadioButton(tr(text))
            r.setChecked(settings.get("density", "compact") == key)
            r.toggled.connect(lambda on, key=key: on and self.changed.emit({"density": key}))
            dg.addButton(r)
            drow.addWidget(r)
        drow.addStretch(1)
        lay.addLayout(drow)

        lay.addSpacing(12)
        lay.addWidget(label(tr("Language"), "heading"))
        lang = QComboBox()
        lang.addItem("English", "en")
        lang.addItem("Română", "ro")
        lang.setCurrentIndex(max(0, lang.findData(settings.get("lang", "en"))))
        lang.activated.connect(lambda _: self.changed.emit({"lang": lang.currentData()}))
        lay.addLayout(hbox(lang, None))

        # ---- scan defaults
        lay.addSpacing(16)
        lay.addWidget(label(tr("Scan defaults (Quick and Thorough)"), "heading"))
        self.min_mb = QDoubleSpinBox()
        self.min_mb.setRange(0, 100000)
        self.min_mb.setDecimals(1)
        self.min_mb.setSingleStep(0.1)
        self.min_mb.setSuffix(" MB")
        self.min_mb.setValue(settings.get("min_mb", 0.1))
        self.min_mb.editingFinished.connect(lambda: self.changed.emit({"min_mb": self.min_mb.value()}))
        lay.addLayout(hbox(_w(label(tr("Minimum file size"), "secondary"), 170), self.min_mb, None))
        fast = QCheckBox(tr("Fast NTFS scan (reads the drive index, needs administrator)"))
        fast.setChecked(settings.get("fast", IS_WIN))
        fast.setEnabled(IS_WIN)
        fast.toggled.connect(lambda on: self.changed.emit({"fast": on}))
        lay.addWidget(fast)
        self.excl = QLineEdit(settings.get("excludes", DEFAULT_EXCLUDES))
        self.excl.editingFinished.connect(lambda: self.changed.emit({"excludes": self.excl.text()}))
        rst = button(tr("Reset"), "ghost")
        rst.clicked.connect(lambda: (self.excl.setText(DEFAULT_EXCLUDES),
                                     self.changed.emit({"excludes": DEFAULT_EXCLUDES})))
        lay.addLayout(hbox(_w(label(tr("Skip folders named"), "secondary"), 170), self.excl, rst))

        # ---- safety
        lay.addSpacing(16)
        lay.addWidget(label(tr("Safety"), "heading"))
        lock = QCheckBox(tr("Lock files inside games, apps and Windows folders until I allow them"))
        lock.setChecked(settings.get("lock_risky", True))
        lock.toggled.connect(lambda on: self.changed.emit({"lock_risky": on}))
        lay.addWidget(lock)
        lay.addWidget(label(tr("DupeTree only moves files to the Recycle Bin. It never deletes permanently on its own; "
                               "drives without a Recycle Bin ask Windows first."), "caption", wrap=True))

        # ---- updates
        lay.addSpacing(16)
        lay.addWidget(label(tr("Updates"), "heading"))
        auto = QCheckBox(tr("Check for updates when DupeTree starts"))
        auto.setChecked(settings.get("auto_update", True))
        auto.toggled.connect(lambda on: self.changed.emit({"auto_update": on}))
        now = button(tr("Check now"))
        now.clicked.connect(lambda: self.checkUpdates.emit())
        lay.addLayout(hbox(auto, None, now))
        lay.addWidget(label(tr("Version {v}. Updates come from the DupeTree page on GitHub and are checked "
                               "with SHA-256 before they install.", v=VERSION), "caption", wrap=True))
        lay.addStretch(1)

        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setWidget(content)
        self.setLayout(vbox(sc))

    def _pick_accent(self):
        c = QColorDialog.getColor(QColor(tokens()["accent"]), self, tr("Accent colour"))
        if c.isValid():
            self.changed.emit({"accent": c.name()})


def _w(w, width):
    w.setFixedWidth(width)
    return w
