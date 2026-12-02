"""Results screen: space summary, filters, virtualized grouped list, detail pane, basket."""

import os

from PySide6.QtCore import QAbstractItemModel, QModelIndex, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFrame, QLineEdit, QMenu,
                               QScrollArea, QStyle, QStyledItemDelegate, QTreeView, QWidget)

from . import icons
from .theme import mono_family, tokens
from .widgets import (Badge, KIND_GLYPH, KIND_TEXT, KIND_TOKEN, RISK_TEXT, SpaceBar, button,
                      chip, divider, hbox, label, paint_pill, repolish, vbox)
from ..engine.fmt import fmt_int, fmt_size, fmt_time, shorten_middle
from ..engine.winapi import open_file, open_in_explorer
from ..i18n import plural, tr
from ..session import FILTER_TYPES, drive

GROUP_ROLE = Qt.UserRole + 1
FILE_ROLE = Qt.UserRole + 2


class ResultsModel(QAbstractItemModel):
    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.s = session
        self.groups = []
        self.max_wasted = 1

    def refresh(self):
        self.beginResetModel()
        self.groups = self.s.visible_groups()
        self.max_wasted = max((g.wasted for g in self.groups), default=1) or 1
        self.endResetModel()

    def index(self, row, col, parent=QModelIndex()):
        if col != 0 or row < 0:
            return QModelIndex()
        if not parent.isValid():
            return self.createIndex(row, 0, 0) if row < len(self.groups) else QModelIndex()
        if parent.internalId() == 0:
            g = self.groups[parent.row()]
            return self.createIndex(row, 0, parent.row() + 1) if row < len(g.files) else QModelIndex()
        return QModelIndex()

    def parent(self, idx):
        if not idx.isValid() or idx.internalId() == 0:
            return QModelIndex()
        return self.createIndex(idx.internalId() - 1, 0, 0)

    def rowCount(self, parent=QModelIndex()):
        if not parent.isValid():
            return len(self.groups)
        if parent.internalId() == 0:
            return len(self.groups[parent.row()].files)
        return 0

    def columnCount(self, parent=QModelIndex()):
        return 1

    def group_of(self, idx):
        if not idx.isValid():
            return None
        return self.groups[idx.row() if idx.internalId() == 0 else idx.internalId() - 1]

    def file_of(self, idx):
        if not idx.isValid() or idx.internalId() == 0:
            return None
        return self.groups[idx.internalId() - 1].files[idx.row()]

    def data(self, idx, role=Qt.DisplayRole):
        if not idx.isValid():
            return None
        g, f = self.group_of(idx), self.file_of(idx)
        if role == GROUP_ROLE:
            return g
        if role == FILE_ROLE:
            return f
        if role in (Qt.DisplayRole, Qt.AccessibleTextRole):
            if f is None:
                parts = [g.title, plural(len(g.files), "{n} copy", "{n} copies"), tr(KIND_TEXT[g.kind])]
                if g.risk:
                    parts.append(tr(RISK_TEXT[g.risk]))
                parts.append(tr("{size} reclaimable", size=fmt_size(g.wasted)))
                return ", ".join(parts)
            state = tr("keep") if self.s.is_keeper(g, f) else (
                tr("selected for cleanup") if self.s.is_checked(f) else tr("not selected"))
            return f"{f.path}, {fmt_size(f.size)}, {fmt_time(f.mtime)}, {state}"
        return None

    def file_changed(self, idx):
        self.dataChanged.emit(idx, idx)
        p = idx.parent()
        if p.isValid():
            self.dataChanged.emit(p, p)


class ResultsDelegate(QStyledItemDelegate):
    lockedClicked = Signal(object)
    changed = Signal()

    def __init__(self, session, view):
        super().__init__(view)
        self.s = session
        self.view = view
        self.row_h = 36

    def sizeHint(self, option, idx):
        return QSize(400, self.row_h)

    # zones (x offsets) for file rows
    STAR_X, CHECK_X = 20, 44

    def paint(self, p, opt, idx):
        t = tokens()
        g, f = idx.data(GROUP_ROLE), idx.data(FILE_ROLE)
        r = QRectF(opt.rect)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        selected = bool(opt.state & QStyle.State_Selected)
        hover = bool(opt.state & QStyle.State_MouseOver)
        if f is not None and self.s.is_checked(f):
            p.fillRect(r, QColor(t["accent.faint"]))
        if selected:
            p.fillRect(r, QColor(t["accent.soft"]))
        elif hover:
            p.fillRect(r, QColor(t["hover"]))
        if f is None:
            self._paint_group(p, r, g, idx, t)
        else:
            self._paint_file(p, r, g, f, t)
        if idx.row() > 0 and f is None:
            p.setPen(QPen(QColor(t["border.subtle"]), 1))
            p.drawLine(r.topLeft(), r.topRight())
        if selected and self.view.hasFocus():
            p.setPen(QPen(QColor(t["accent"]), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(2, 2, -2, -2), 6, 6)
        p.restore()

    def _paint_group(self, p, r, g, idx, t):
        cy = r.center().y()
        expanded = self.view.isExpanded(idx)
        p.setPen(QColor(t["text.secondary"]))
        f = QFont(self.view.font())
        f.setPixelSize(11)
        p.setFont(f)
        p.drawText(QRectF(r.left() + 12, r.top(), 16, r.height()), Qt.AlignCenter, "▾" if expanded else "▸")
        f.setPixelSize(13)
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        fm = QFontMetrics(f)
        right = r.right() - 16
        size_w, bar_w = 90, 70
        # size (right aligned) and share bar
        p.setPen(QColor(t["text.primary"]))
        p.drawText(QRectF(right - size_w, r.top(), size_w, r.height()), Qt.AlignVCenter | Qt.AlignRight,
                   fmt_size(g.wasted))
        bx = right - size_w - 16 - bar_w
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(t["track"]))
        p.drawRoundedRect(QRectF(bx, cy - 2.5, bar_w, 5), 2.5, 2.5)
        share = g.wasted / (self.view.model().max_wasted or 1)
        p.setBrush(QColor(t["accent"]))
        p.drawRoundedRect(QRectF(bx, cy - 2.5, max(3, bar_w * share), 5), 2.5, 2.5)
        # title, copies, badges
        x = r.left() + 36
        avail = bx - 16 - x - 300
        title = fm.elidedText(g.title, Qt.ElideMiddle, max(120, int(avail)))
        p.setPen(QColor(t["text.primary"]))
        p.drawText(QRectF(x, r.top(), bx - x, r.height()), Qt.AlignVCenter | Qt.AlignLeft, title)
        x += fm.horizontalAdvance(title) + 10
        f.setWeight(QFont.Normal)
        f.setPixelSize(12)
        p.setFont(f)
        copies = plural(len(g.files), "{n} copy", "{n} copies")
        n_checked = sum(1 for fi in g.files if self.s.is_checked(fi))
        if n_checked:
            copies += " · " + tr("{n} in basket", n=n_checked)
        p.setPen(QColor(t["text.secondary"]))
        p.drawText(QRectF(x, r.top(), 300, r.height()), Qt.AlignVCenter | Qt.AlignLeft, copies)
        x += QFontMetrics(f).horizontalAdvance(copies) + 10
        if x < bx - 120:
            x += paint_pill(p, x, cy, tr(KIND_TEXT[g.kind]), KIND_TOKEN[g.kind], KIND_GLYPH[g.kind]) + 6
        if g.risk and x < bx - 90:
            text = tr(RISK_TEXT[g.risk])
            ic = "lock" if self.s.locked(g) else "shield"
            paint_pill(p, x, cy, text, "status.danger", icon_name=ic)

    def _paint_file(self, p, r, g, f, t):
        cy = r.center().y()
        keeper = self.s.is_keeper(g, f)
        locked = self.s.locked(g)
        # keeper star
        sr = QRectF(r.left() + self.STAR_X, cy - 8, 16, 16)
        if keeper:
            icons.paint(p, "star", sr, t["status.caution"], filled=True)
        else:
            icons.paint(p, "star", sr, t["border.subtle"])
        # checkbox or lock
        cr = QRectF(r.left() + self.CHECK_X, cy - 8, 16, 16)
        if not keeper:
            if locked:
                icons.paint(p, "lock", cr, t["text.secondary"])
            else:
                on = self.s.is_checked(f)
                p.setPen(QPen(QColor(t["accent"] if on else t["text.secondary"]), 1.5))
                p.setBrush(QColor(t["accent"]) if on else Qt.NoBrush)
                p.drawRoundedRect(cr.adjusted(0.75, 0.75, -0.75, -0.75), 4, 4)
                if on:
                    icons.paint(p, "check", cr.adjusted(2, 2, -2, -2), t["accent.on"])
        right = r.right() - 16
        f12 = QFont(self.view.font())
        f12.setPixelSize(12)
        p.setFont(f12)
        fm12 = QFontMetrics(f12)
        # size, date, drive tag (right side)
        p.setPen(QColor(t["text.secondary"]))
        p.drawText(QRectF(right - 90, r.top(), 90, r.height()), Qt.AlignVCenter | Qt.AlignRight, fmt_size(f.size))
        p.drawText(QRectF(right - 90 - 130, r.top(), 120, r.height()), Qt.AlignVCenter | Qt.AlignRight,
                   fmt_time(f.mtime))
        dv = drive(f.path)
        tag_w = fm12.horizontalAdvance(dv) + 10
        tx = right - 90 - 130 - 12 - tag_w
        p.setPen(QPen(QColor(t["border.subtle"]), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(tx, cy - 9, tag_w, 18), 4, 4)
        p.setPen(QColor(t["text.secondary"]))
        p.drawText(QRectF(tx, cy - 9, tag_w, 18), Qt.AlignCenter, dv)
        end = tx - 12
        if keeper:
            fb = QFont(f12)
            fb.setWeight(QFont.DemiBold)
            fb.setPixelSize(11)
            p.setFont(fb)
            kt = tr("KEEP") + " · " + self.s.keep_label()
            kw = QFontMetrics(fb).horizontalAdvance(kt)
            p.setPen(QColor(t["status.caution"]))
            p.drawText(QRectF(end - kw, r.top(), kw, r.height()), Qt.AlignVCenter | Qt.AlignRight, kt)
            end -= kw + 14
        # path: folder in secondary, name in primary, middle-elided
        mono = QFont()
        mono.setFamilies(mono_family())
        mono.setPixelSize(12)
        p.setFont(mono)
        fm = QFontMetrics(mono)
        x = r.left() + 72
        width = end - x
        folder, name = _split(f.path)
        name_w = fm.horizontalAdvance(name)
        if name_w >= width:
            folder, name = "", fm.elidedText(name, Qt.ElideMiddle, int(width))
            name_w = fm.horizontalAdvance(name)
        folder = fm.elidedText(folder, Qt.ElideMiddle, int(max(0, width - name_w)))
        p.setPen(QColor(t["text.secondary"]))
        p.drawText(QRectF(x, r.top(), width, r.height()), Qt.AlignVCenter | Qt.AlignLeft, folder)
        p.setPen(QColor(t["text.primary"]))
        p.drawText(QRectF(x + fm.horizontalAdvance(folder), r.top(), name_w + 4, r.height()),
                   Qt.AlignVCenter | Qt.AlignLeft, name)

    def editorEvent(self, event, model, opt, idx):
        from PySide6.QtCore import QEvent
        if event.type() != QEvent.MouseButtonRelease or event.button() != Qt.LeftButton:
            return False
        g, f = idx.data(GROUP_ROLE), idx.data(FILE_ROLE)
        x = event.position().x() - opt.rect.left()
        if f is None:
            if x < 32:
                self.view.setExpanded(idx, not self.view.isExpanded(idx))
                return True
            return False
        if self.STAR_X - 4 <= x <= self.STAR_X + 20:
            self.s.set_keeper(g, f)
            self.view.model().dataChanged.emit(idx.parent(), idx.parent())
            self.view.viewport().update()
            self.changed.emit()
            return True
        if self.CHECK_X - 4 <= x <= self.CHECK_X + 20:
            self.toggle(idx)
            return True
        return False

    def toggle(self, idx):
        g, f = idx.data(GROUP_ROLE), idx.data(FILE_ROLE)
        if f is None:
            return
        if self.s.locked(g) and not self.s.is_keeper(g, f):
            self.lockedClicked.emit(g)
            return
        if self.s.toggle(g, f):
            self.view.model().file_changed(idx)
            self.changed.emit()


class ResultsView(QTreeView):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderHidden(True)
        self.setRootIsDecorated(False)
        self.setIndentation(0)
        self.setUniformRowHeights(True)
        self.setMouseTracking(True)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setExpandsOnDoubleClick(True)
        self.setAllColumnsShowFocus(True)


class DetailPane(QFrame):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.setProperty("card", True)
        self.setMinimumWidth(280)
        self.setMaximumWidth(520)
        self.inner = QWidget()
        self.lay = vbox(spacing=12, margins=(16, 16, 16, 16))
        self.inner.setLayout(self.lay)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(self.inner)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setLayout(vbox(sc))
        self.show_empty()

    def _clear(self):
        while self.lay.count():
            it = self.lay.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
            elif it.layout():
                _clear_layout(it.layout())

    def show_empty(self):
        self._clear()
        self.lay.addWidget(label(tr("Details"), "heading"))
        self.lay.addWidget(label(tr("Select a group or a file to see its copies, paths and actions."),
                                 "secondary", wrap=True))
        self.lay.addStretch(1)

    def show_group(self, g, f=None):
        s = self.page.s
        self._clear()
        name = _split(f.path)[1] if f else g.title
        h = label(name, "heading", wrap=True)
        self.lay.addWidget(h)
        sizes = {x.size for x in g.files}
        each = fmt_size(g.files[0].size) if len(sizes) == 1 else tr("different sizes")
        self.lay.addWidget(label(plural(len(g.files), "{n} copy", "{n} copies") + " · " +
                                 tr("{size} each", size=each) if len(sizes) == 1 else
                                 plural(len(g.files), "{n} copy", "{n} copies") + " · " + each, "secondary"))
        self.lay.addWidget(Badge(g.kind, g.risk))
        if g.risk:
            note = QFrame()
            note.setProperty("note", "danger")
            msg = {"game": tr("These copies belong to installed games. Removing them can break the game."),
                   "app": tr("These copies are part of installed apps or development tools. Removing them can break the app."),
                   "system": tr("These copies are Windows system files. Do not remove them.")}[g.risk]
            nl = vbox(label(msg, wrap=True), spacing=8, margins=(12, 10, 12, 10))
            if s.locked(g):
                nl.addWidget(label(tr("Locked until you choose Allow."), "caption", wrap=True))
                allow = button(tr("Allow selecting these files"))
                allow.clicked.connect(lambda: self.page.unlock(g))
                nl.addLayout(hbox(allow, None))
            else:
                nl.addWidget(label(tr("Allowed. Copies can be added to the cleanup basket."), "caption", wrap=True))
            note.setLayout(nl)
            self.lay.addWidget(note)
        # preview
        target = f or s.keeper.get(id(g)) or g.files[0]
        if os.path.splitext(target.path)[1].lower() in {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp"} \
                and target.size < 40 * 1024 * 1024 and os.path.exists(target.path):
            pm = QPixmap(target.path)
            if not pm.isNull():
                img = label()
                img.setPixmap(pm.scaled(280, 200, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                self.lay.addWidget(img)
        grid = [(tr("Confidence"), tr({"identic": "Identical (full hash)", "egal": "Same name and size (not hashed)",
                                       "apropiat": "Similar size (not hashed)",
                                       "diferit": "Different content"}[g.kind])),
                (tr("Reclaimable"), fmt_size(g.wasted)),
                (tr("Drives"), ", ".join(sorted({drive(x.path) for x in g.files}))),
                (tr("Keep rule"), s.keep_label())]
        for k, v in grid:
            self.lay.addLayout(hbox(_fixed(label(k, "secondary"), 96), label(v, wrap=True), None))
        self.lay.addWidget(divider())
        self.lay.addWidget(label(tr("Copies"), "heading"))
        for x in g.files:
            row = label(("★ " if s.is_keeper(g, x) else "") + _breakable(x.path), "mono", wrap=True)
            row.setToolTip(x.path)
            self.lay.addWidget(row)
        target = f or g.files[0]
        b1, b2 = button(tr("Open folder")), button(tr("Open file"))
        b1.clicked.connect(lambda: open_in_explorer(target.path))
        b2.clicked.connect(lambda: open_file(target.path))
        self.lay.addLayout(hbox(b1, b2, None))
        if f is not None and not s.is_keeper(g, f):
            k = button(tr("Keep this copy instead"))
            k.clicked.connect(lambda: self.page.make_keeper(g, f))
            self.lay.addLayout(hbox(k, None))
        self.lay.addStretch(1)


def _breakable(path):
    """Lets QLabel wrap long paths after each separator."""
    return path.replace("\\", "\\\u200b").replace("/", "/\u200b")


def _split(path):
    i = max(path.rfind("\\"), path.rfind("/"))
    return (path[:i + 1], path[i + 1:]) if i >= 0 else ("", path)


def _fixed(w, width):
    w.setFixedWidth(width)
    return w


def _clear_layout(lay):
    while lay.count():
        it = lay.takeAt(0)
        if it.widget():
            it.widget().hide()
            it.widget().deleteLater()
        elif it.layout():
            _clear_layout(it.layout())


class ResultsPage(QWidget):
    reviewRequested = Signal()
    exportRequested = Signal(str)
    basketChanged = Signal()
    scanRequested = Signal()

    def __init__(self, session, settings):
        super().__init__()
        self.setObjectName("Page")
        self.s = session
        self.settings = settings
        self.model = ResultsModel(session, self)
        self.view = ResultsView()
        self.view.setModel(self.model)
        self.delegate = ResultsDelegate(session, self.view)
        self.delegate.row_h = 36 if settings.get("density", "compact") == "compact" else 42
        self.view.setItemDelegate(self.delegate)
        self.delegate.changed.connect(self._basket_changed)
        self.delegate.lockedClicked.connect(self._locked_clicked)
        self.view.selectionModel().currentChanged.connect(self._current_changed)

        self.title = label("", "display")
        self.subtitle = label("", "secondary")
        self.space = SpaceBar()
        self.space.segmentClicked.connect(self._drive_filter)
        exp = button(tr("Export"))
        exp.setIcon(icons.icon("export", tokens()["text.primary"], 16))
        m = QMenu(exp)
        m.addAction(tr("CSV (English headers)"), lambda: self.exportRequested.emit("csv-en"))
        m.addAction(tr("CSV (Romanian headers, like DupeTree 1.x)"), lambda: self.exportRequested.emit("csv-ro"))
        m.addAction(tr("JSON"), lambda: self.exportRequested.emit("json"))
        exp.setMenu(m)
        self.export_btn = exp
        header = vbox(hbox(self.title, 14, vbox(None, self.subtitle, spacing=0), None, exp, spacing=0), 12,
                      self.space, spacing=0, margins=(24, 20, 24, 8))

        # filter chips
        fl = self.s.filters
        self.kind_chips = {}
        for k in ("identic", "egal", "apropiat", "diferit"):
            c = chip(KIND_GLYPH[k] + "  " + tr(KIND_TEXT[k]), k in fl["kinds"])
            c.toggled.connect(lambda on, k=k: self._kind(k, on))
            self.kind_chips[k] = c
        self.risky_chip = chip(tr("Hide risky"), fl["hide_risky"])
        self.risky_chip.toggled.connect(lambda on: self._set_filter("hide_risky", on))
        self.big_chip = chip(tr("Over 10 MB"), fl["min_bytes"] > 0)
        self.big_chip.toggled.connect(lambda on: self._set_filter("min_bytes", 10 * 1024 * 1024 if on else 0))
        self.type_combo = QComboBox()
        for key, text in ((None, "All types"), ("images", "Images"), ("video", "Video"), ("audio", "Audio"),
                          ("documents", "Documents"), ("archives", "Archives"), ("programs", "Program files"),
                          ("other", "Other")):
            self.type_combo.addItem(tr(text), key)
        self.type_combo.setCurrentIndex(max(0, self.type_combo.findData(fl["type"])))
        self.type_combo.currentIndexChanged.connect(lambda _: self._set_filter("type", self.type_combo.currentData()))
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search names"))
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(180)
        self.search.setText(fl["text"])
        self.search.textChanged.connect(lambda txt: self._set_filter("text", txt))

        self.keep_combo = QComboBox()
        self.keep_combo.setAccessibleName(tr("Keep rule"))
        self.keep_combo.activated.connect(self._keep_changed)
        smart = button(tr("Smart select"), tip=tr("Adds every copy except the keeper in identical, unlocked groups"))
        sm = QMenu(smart)
        sm.addAction(tr("Identical groups"), lambda: self._smart(False))
        sm.addAction(tr("Identical + same name and size"), lambda: self._smart(True))
        sm.addSeparator()
        sm.addAction(tr("Clear basket"), self._clear_basket)
        smart.setMenu(sm)
        self.sort_combo = QComboBox()
        for key, text in (("size", "Sort: largest first"), ("copies", "Sort: most copies"), ("name", "Sort: name")):
            self.sort_combo.addItem(tr(text), key)
        self.sort_combo.setCurrentIndex(self.sort_combo.findData(self.s.sort))
        self.sort_combo.currentIndexChanged.connect(self._sort_changed)
        chips_row = hbox(*self.kind_chips.values(), self.risky_chip, self.big_chip, self.type_combo, None,
                         self.search, spacing=8, margins=(24, 4, 24, 0))
        tools_row = hbox(self.sort_combo, None, label(tr("Keep:"), "secondary"), self.keep_combo, smart,
                         spacing=8, margins=(24, 8, 24, 10))

        self.detail = DetailPane(self)
        self.empty = label("", "secondary", wrap=True)
        self.empty.setAlignment(Qt.AlignCenter)
        body = hbox(vbox(self.view, self.empty, spacing=0), self.detail, spacing=12, margins=(24, 0, 24, 0))
        body.setStretch(0, 1)

        # basket footer
        self.basket = QFrame()
        self.basket.setProperty("raised", True)
        self.basket_count = label("", "heading")
        self.basket_text = label("", "heading")
        self.basket_sub = label(tr("Nothing is deleted until you review"), "caption")
        clear = button(tr("Clear"))
        clear.clicked.connect(self._clear_basket)
        rev = button(tr("Review cleanup") + "  →", "primary")
        rev.clicked.connect(self.reviewRequested.emit)
        bl = hbox(vbox(self.basket_text, self.basket_sub, spacing=0), None, clear, rev, spacing=10,
                  margins=(16, 10, 12, 10))
        self.basket.setLayout(bl)
        self.basket_wrap = QWidget()
        self.basket_wrap.setLayout(vbox(self.basket, margins=(24, 12, 24, 16)))

        lay = vbox(header, chips_row, tools_row, body, self.basket_wrap, spacing=0)
        lay.setStretch(3, 1)
        self.setLayout(lay)

        QShortcut(QKeySequence(Qt.Key_Space), self.view, activated=self._toggle_current)
        QShortcut(QKeySequence(Qt.Key_K), self.view, activated=self._keeper_current)
        QShortcut(QKeySequence(Qt.Key_Delete), self.view, activated=self.reviewRequested.emit)
        self.reload()

    # ---------- data ----------
    def reload(self):
        s = self.s
        self._fill_keep_combo()
        groups = [g for g in s.groups if g.kind == "identic"]
        total = s.reclaimable()
        self.title.setText(tr("{size} reclaimable", size=fmt_size(total)))
        sub = [plural(len(groups), "{n} identical group", "{n} identical groups")]
        other = len(s.groups) - len(groups)
        if other:
            sub.append(plural(other, "{n} unconfirmed group", "{n} unconfirmed groups"))
        st = s.stats
        if st.get("files"):
            sub.append(tr("{n} files scanned", n=fmt_int(st["files"])))
        self.subtitle.setText(" · ".join(sub))
        segs = [(d, f"{d} {fmt_size(v)}", v) for d, v in s.by_drive()]
        self.space.set(segs, s.filters["drive"])
        self.space.setVisible(bool(segs))
        self.refresh()

    def refresh(self):
        expanded = self._expanded_groups()
        self.model.refresh()
        self.detail.show_empty()
        first = 0
        for row, g in enumerate(self.model.groups):
            if id(g) in expanded or (not expanded and first < 3):
                self.view.setExpanded(self.model.index(row, 0), True)
                first += 1
            if row > 2000:
                break
        none = not self.model.groups
        self.view.setVisible(not none)
        self.empty.setVisible(none)
        if not self.s.groups:
            self.empty.setText(tr("No duplicates yet. Run a scan from the Scan screen."))
        elif none:
            self.empty.setText(tr("No groups match these filters."))
        self._basket_changed()

    def _expanded_groups(self):
        out = set()
        for row, g in enumerate(self.model.groups[:5000]):
            if self.view.isExpanded(self.model.index(row, 0)):
                out.add(id(g))
        return out

    def _fill_keep_combo(self):
        c = self.keep_combo
        c.blockSignals(True)
        c.clear()
        for k, text in (("oldest", "Oldest copy"), ("newest", "Newest copy"), ("shortest", "Shortest path"),
                        ("longest", "Longest path")):
            c.addItem(tr(text), (k, None))
        drives = sorted({drive(f.path) for g in self.s.groups for f in g.files})
        if len(drives) > 1:
            for d in drives:
                c.addItem(tr("Copy on {drive} (else oldest)", drive=d), ("oldest", d))
        for i in range(c.count()):
            if c.itemData(i) == (self.s.keep_rule, self.s.preferred_drive):
                c.setCurrentIndex(i)
        c.blockSignals(False)

    # ---------- handlers ----------
    def _kind(self, k, on):
        kinds = self.s.filters["kinds"]
        (kinds.add if on else kinds.discard)(k)
        self.refresh()

    def _set_filter(self, key, value):
        self.s.filters[key] = value
        self.refresh()

    def _drive_filter(self, d):
        self.s.filters["drive"] = d
        self.space.set(self.space.segments, d)
        self.refresh()

    def _sort_changed(self):
        self.s.sort = self.sort_combo.currentData()
        self.refresh()

    def _keep_changed(self):
        rule, d = self.keep_combo.currentData()
        self.s.apply_keep_rule(rule, d)
        self.view.viewport().update()
        self._basket_changed()

    def _smart(self, include_likely):
        n = self.s.smart_select(self.model.groups, include_likely)
        self.view.viewport().update()
        self._basket_changed()
        self.window().toast(tr("Added {n} copies to the cleanup basket.", n=fmt_int(n)) if n else
                            tr("Nothing to add: identical, unlocked groups are already selected."))

    def _clear_basket(self):
        self.s.clear_basket()
        self.view.viewport().update()
        self._basket_changed()

    def _basket_changed(self):
        n = len(self.s.checked)
        self.basket_text.setText(tr("{files} · {size} in cleanup basket",
                                    files=plural(n, "{n} file", "{n} files"),
                                    size=fmt_size(self.s.basket_bytes())))
        self.basket_wrap.setVisible(n > 0)
        self.basketChanged.emit()
        cur = self.view.currentIndex()
        if cur.isValid():
            self._current_changed(cur, None)

    def _locked_clicked(self, g):
        self.detail.show_group(g)
        self.window().toast(tr("{what} are locked. Choose Allow in the details panel to select them.",
                               what=tr(RISK_TEXT[g.risk])))

    def _current_changed(self, cur, _prev):
        g = self.model.group_of(cur)
        if g is None:
            self.detail.show_empty()
        else:
            self.detail.show_group(g, self.model.file_of(cur))

    def _toggle_current(self):
        idx = self.view.currentIndex()
        if idx.isValid():
            self.delegate.toggle(idx)

    def _keeper_current(self):
        idx = self.view.currentIndex()
        f = self.model.file_of(idx)
        if f is not None:
            self.make_keeper(self.model.group_of(idx), f)

    def make_keeper(self, g, f):
        self.s.set_keeper(g, f)
        self.view.viewport().update()
        self._basket_changed()

    def unlock(self, g):
        self.s.unlock(g)
        self.view.viewport().update()
        cur = self.view.currentIndex()
        self._current_changed(cur, None)

    def resizeEvent(self, e):
        self.detail.setVisible(self.width() >= 1000)
        super().resizeEvent(e)
