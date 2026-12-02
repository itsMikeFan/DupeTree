"""Space Map: see what fills your drives. Pick drives, map them, then explore the result
as a folder tree, a treemap, file types and the largest files."""

import os
import time

from PySide6.QtCore import QAbstractItemModel, QModelIndex, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QFrame, QGridLayout, QLineEdit, QMenu,
                               QProgressBar, QScrollArea, QSizePolicy, QSplitter, QStackedWidget,
                               QStyledItemDelegate, QTabWidget, QToolTip, QTreeView, QTreeWidget,
                               QTreeWidgetItem, QWidget)

from . import icons
from .home import LocationCard
from .theme import mix, tokens
from .widgets import Banner, button, hbox, label, vbox
from ..engine.common import IS_WIN
from ..engine.fmt import fmt_int, fmt_size, fmt_time, shorten_middle
from ..engine.space import CATEGORIES, F_GONE, F_PSEUDO
from ..engine.winapi import drive_info, is_admin, list_drives, open_file, open_in_explorer
from ..i18n import plural, tr

CAT_TEXT = {"video": "Video", "images": "Images", "audio": "Audio", "documents": "Documents",
            "archives": "Archives", "programs": "Programs", "system": "System", "other": "Other"}
# High Contrast draws the treemap with patterns too, so it never relies on colour alone
PATTERNS = (Qt.SolidPattern, Qt.Dense3Pattern, Qt.BDiagPattern, Qt.CrossPattern, Qt.FDiagPattern,
            Qt.DiagCrossPattern, Qt.HorPattern, Qt.Dense5Pattern)
NEVER_REMOVE = {"pagefile.sys", "hiberfil.sys", "swapfile.sys", "system volume information",
                "$recycle.bin"}
_ID_BITS = 40


def cat_colour(i):
    return QColor(tokens().get("map." + CATEGORIES[i], "#888888"))


def can_remove(ix, i):
    return (i != ix.root and not ix.flags[i] & (F_PSEUDO | F_GONE) and ix.path(i) is not None
            and ix.names[i].lower() not in NEVER_REMOVE)


def display_name(ix, i):
    if i == ix.root:
        return ix.root_path
    return tr(ix.names[i]) if ix.flags[i] & F_PSEUDO else ix.names[i]


# ---------------------------------------------------------------- tree
class SpaceModel(QAbstractItemModel):
    COLS = ("Name", "Size on disk", "Share of folder", "Size", "Files", "Modified")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.locs = []
        self._icons = {}

    def set_locations(self, locs):
        self.beginResetModel()
        self.locs = locs
        self._icons.clear()
        self.endResetModel()

    def changed(self):
        self.layoutAboutToBeChanged.emit()
        self.layoutChanged.emit()

    def item(self, idx):
        v = idx.internalId()
        return v >> _ID_BITS, v & ((1 << _ID_BITS) - 1)

    def index(self, row, col, parent=QModelIndex()):
        if not parent.isValid():
            if 0 <= row < len(self.locs):
                return self.createIndex(row, col, row << _ID_BITS | self.locs[row].root)
            return QModelIndex()
        k, i = self.item(parent)
        kids = self.locs[k].children(i)
        if not 0 <= row < len(kids):
            return QModelIndex()
        return self.createIndex(row, col, k << _ID_BITS | int(kids[row]))

    def parent(self, idx):
        if not idx.isValid():
            return QModelIndex()
        k, i = self.item(idx)
        ix = self.locs[k]
        if i == ix.root:
            return QModelIndex()
        p = int(ix.parent[i])
        return self.createIndex(k if p == ix.root else int(ix.row[p]), 0, k << _ID_BITS | p)

    def rowCount(self, parent=QModelIndex()):
        if not parent.isValid():
            return len(self.locs)
        if parent.column() > 0:
            return 0
        k, i = self.item(parent)
        ix = self.locs[k]
        return int(ix.ce[i] - ix.cs[i])

    def columnCount(self, parent=QModelIndex()):
        return len(self.COLS)

    def headerData(self, section, orient, role=Qt.DisplayRole):
        if orient == Qt.Horizontal and role == Qt.DisplayRole:
            return tr(self.COLS[section])
        if orient == Qt.Horizontal and role == Qt.TextAlignmentRole and section in (1, 3, 4):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        return None

    def index_for(self, k, i):
        ix = self.locs[k]
        idx = self.index(k, 0)
        for a in ix.ancestors(i)[1:]:
            idx = self.index(int(ix.row[a]), 0, idx)
        return idx

    def _icon(self, name, colour):
        key = (name, colour)
        if key not in self._icons:
            self._icons[key] = icons.icon(name, colour, 16)
        return self._icons[key]

    def data(self, idx, role=Qt.DisplayRole):
        if not idx.isValid():
            return None
        k, i = self.item(idx)
        ix = self.locs[k]
        c = idx.column()
        gone = ix.flags[i] & F_GONE
        if role == Qt.DisplayRole:
            if c == 0:
                name = display_name(ix, i)
                return name + "   (" + tr("moved to Recycle Bin") + ")" if gone else name
            if c == 1:
                return fmt_size(int(ix.tree_alloc[i]))
            if c == 3:
                return fmt_size(int(ix.tree_size[i]))
            if c == 4:
                return fmt_int(int(ix.files[i])) if ix.is_dir(i) else ""
            if c == 5:
                return fmt_time(float(ix.mtime[i])) if ix.mtime[i] > 0 else ""
            return None
        if role == Qt.UserRole and c == 2:
            p = int(ix.parent[i])
            if p < 0 or gone or ix.tree_alloc[p] <= 0 or ix.tree_alloc[i] <= 0:
                return None
            return float(ix.tree_alloc[i]) / float(ix.tree_alloc[p])
        if role == Qt.TextAlignmentRole and c in (1, 3, 4):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        if role == Qt.ForegroundRole and (gone or c in (3, 4, 5)):
            return QColor(tokens()["text.secondary"])
        if role == Qt.DecorationRole and c == 0:
            t = tokens()
            if i == ix.root:
                return self._icon("drive", t["text.secondary"])
            if ix.is_dir(i):
                return self._icon("folder", t["accent"] if not gone else t["text.secondary"])
            return self._icon("file", cat_colour(int(ix.cat[i])).name())
        if role == Qt.ToolTipRole and c == 0:
            return ix.path(i) or display_name(ix, i)
        return None


class ShareDelegate(QStyledItemDelegate):
    """Draws the share of the parent folder as a small bar with a percentage."""

    def paint(self, p, opt, idx):
        super().paint(p, opt, idx)
        frac = idx.data(Qt.UserRole)
        if frac is None:
            return
        t = tokens()
        r = opt.rect.adjusted(6, 0, -6, 0)
        text_w = 40
        bar = QRectF(r.left(), r.center().y() - 3, max(0, r.width() - text_w - 6), 6)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(t["track"]))
        p.drawRoundedRect(bar, 3, 3)
        p.setBrush(QColor(t["accent"]))
        p.drawRoundedRect(QRectF(bar.left(), bar.top(), max(2.0, bar.width() * frac), 6), 3, 3)
        p.setPen(QColor(t["text.secondary"]))
        p.drawText(QRectF(r.right() - text_w, r.top(), text_w, r.height()), Qt.AlignRight | Qt.AlignVCenter,
                   f"{frac * 100:.0f}%" if frac >= 0.01 else "<1%")
        p.restore()


class SpaceTree(QTreeView):
    deleteRequested = Signal()
    zoomRequested = Signal()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Delete:
            self.deleteRequested.emit()
            return
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.zoomRequested.emit()
            return
        super().keyPressEvent(e)


# ---------------------------------------------------------------- treemap
def squarify(values, x, y, w, h):
    """Squarified treemap layout (Bruls et al.). values are areas summing to w * h.
    Returns one (x, y, w, h) per value, in the same order."""
    out, i, n = [], 0, len(values)
    while i < n:
        short = min(w, h)
        if short <= 0:
            out.extend([(x, y, 0.0, 0.0)] * (n - i))
            break
        s = mx = mn = values[i]
        best = max(short * short * mx / (s * s), s * s / (short * short * mn)) if s > 0 else 1e18
        j = i + 1
        while j < n:
            v = values[j]
            s2, mx2, mn2 = s + v, max(mx, v), min(mn, v)
            worst = max(short * short * mx2 / (s2 * s2), s2 * s2 / (short * short * mn2)) if mn2 > 0 else 1e18
            if worst > best:
                break
            s, mx, mn, best = s2, mx2, mn2, worst
            j += 1
        thick = s / short if short else 0
        if w >= h:
            yy = y
            for v in values[i:j]:
                hh = v / thick if thick else 0
                out.append((x, yy, thick, hh))
                yy += hh
            x, w = x + thick, w - thick
        else:
            xx = x
            for v in values[i:j]:
                ww = v / thick if thick else 0
                out.append((xx, y, ww, thick))
                xx += ww
            y, h = y + thick, h - thick
        i = j
    return out


class Treemap(QWidget):
    """Rectangles sized by space on disk, coloured by file type. Folders are nested frames."""
    selected = Signal(int, int)
    zoomed = Signal()
    menuRequested = Signal(int, int, object)
    LEAF, FRAME, SMALL, DIR_LEAF = 0, 1, 2, 3
    MIN_AREA = 12          # tiles smaller than this (px²) merge into one "small items" tile
    MAX_TILES = 20000

    def __init__(self, parent=None):
        super().__init__(parent)
        self.locs, self.focus, self.sel, self.cat, self.ext_ids = [], None, None, None, None
        self.rects, self._dirty = [], True
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(240, 180)
        self.setAccessibleName(tr("Treemap"))

    def set_locations(self, locs):
        self.locs = locs
        self.focus = (0, locs[0].root) if len(locs) == 1 else None
        self.sel = None
        self.relayout()
        self.zoomed.emit()

    def set_focus(self, k, i):
        ix = self.locs[k]
        if not ix.is_dir(i):
            i = int(ix.parent[i]) if ix.parent[i] >= 0 else ix.root
        self.focus = (k, i)
        self.relayout()
        self.zoomed.emit()

    def up(self):
        if self.focus is None:
            return
        k, i = self.focus
        ix = self.locs[k]
        if i == ix.root:
            if len(self.locs) > 1:
                self.focus = None
        else:
            self.focus = (k, int(ix.parent[i]))
        self.relayout()
        self.zoomed.emit()

    def select(self, k, i):
        self.sel = (k, i)
        self.update()

    def highlight(self, cat, ext=None):
        """Dims other file types; with ext, also brightens the files with that extension."""
        self.cat = cat
        self.ext_ids = None if ext is None else [ix.exts.index(ext) if ext in ix.exts else -1 for ix in self.locs]
        self.update()

    def relayout(self):
        self._dirty = True
        self.update()

    # ---------- layout ----------
    def _layout(self):
        self.rects = []
        self._dirty = False
        if not self.locs:
            return
        w, h = self.width() - 2, self.height() - 2
        if self.focus is not None:
            self._dir(*self.focus, 1.0, 1.0, w, h, 0)
            return
        vals = [float(ix.tree_alloc[ix.root]) for ix in self.locs]
        total = sum(vals) or 1.0
        for k, r in enumerate(squarify([v * w * h / total for v in vals], 1.0, 1.0, w, h)):
            self._dir(k, self.locs[k].root, *r, 0)

    def _dir(self, k, i, x, y, w, h, depth):
        ix = self.locs[k]
        self.rects.append((x, y, w, h, k, i, self.FRAME))
        head = 16 if h > 44 and w > 56 else 1
        x, y, w, h = x + 1, y + head, w - 2, h - head - 1
        total = float(ix.tree_alloc[i])
        if w < 4 or h < 4 or total <= 0:
            return
        scale = w * h / total
        kids = ix.children(i)
        kids = kids[(ix.flags[kids] & F_GONE) == 0]
        vals = ix.tree_alloc[kids] * scale
        keep = int((vals >= self.MIN_AREA).sum())
        keep = min(keep, max(0, self.MAX_TILES - len(self.rects)))
        kids, vals = kids[:keep].tolist(), vals[:keep].tolist()
        rest = w * h - sum(vals)
        if rest >= self.MIN_AREA:
            vals.append(rest)
        for n, (rx, ry, rw, rh) in enumerate(squarify(vals, x, y, w, h)):
            if n >= len(kids):
                self.rects.append((rx, ry, rw, rh, k, i, self.SMALL))
                continue
            c = kids[n]
            if ix.is_dir(c):
                if rw >= 24 and rh >= 24 and depth < 32 and len(self.rects) < self.MAX_TILES:
                    self._dir(k, c, rx, ry, rw, rh, depth + 1)
                else:
                    self.rects.append((rx, ry, rw, rh, k, c, self.DIR_LEAF))
            else:
                self.rects.append((rx, ry, rw, rh, k, c, self.LEAF))

    # ---------- painting ----------
    def paintEvent(self, _):
        if self._dirty:
            self._layout()
        t = tokens()
        p = QPainter(self)
        surface = QColor(t["bg.surface"])
        p.fillRect(self.rect(), surface)
        frame = QColor(mix(t["bg.surface"], t["text.primary"], 0.10))
        small = QColor(mix(t["bg.surface"], t["text.secondary"], 0.35))
        cols = [cat_colour(c) for c in range(len(CATEGORIES))]
        dim = [QColor(mix(t["bg.surface"], c.name(), 0.25)) for c in cols]
        bright = [QColor(mix(c.name(), "#FFFFFF" if t["base"] == "dark" else "#000000", 0.45)) for c in cols]
        hc = t.get("contrast")
        f = QFont(self.font())
        f.setPixelSize(11)
        p.setFont(f)
        fm = QFontMetrics(f)
        for x, y, w, h, k, i, kind in self.rects:
            r = QRectF(x, y, w, h)
            if kind == self.FRAME:
                p.fillRect(r, frame)
                if h > 44 and w > 56:
                    ix = self.locs[k]
                    p.setPen(QColor(t["text.secondary"]))
                    text = fm.elidedText(display_name(ix, i) + "  " + fmt_size(int(ix.tree_alloc[i])),
                                         Qt.ElideRight, int(w - 8))
                    p.drawText(QRectF(x + 4, y, w - 8, 16), Qt.AlignVCenter | Qt.AlignLeft, text)
                continue
            inner = r.adjusted(0, 0, -1, -1)
            if kind == self.LEAF:
                c = int(self.locs[k].cat[i])
                col = cols[c] if self.cat is None or self.cat == c else dim[c]
                if self.ext_ids and self.cat == c and self.locs[k].ext[i] == self.ext_ids[k]:
                    col = bright[c]
                if hc:
                    p.fillRect(inner, surface)
                    p.fillRect(inner, QBrush(col, PATTERNS[c]))
                else:
                    p.fillRect(inner, col)
            else:
                p.fillRect(inner, small if self.cat is None else surface)
            if w > 64 and h > 18 and kind != self.SMALL:
                ix = self.locs[k]
                bg = col if kind == self.LEAF else small
                p.setPen(QColor("#0B0D12" if bg.lightnessF() > 0.55 or hc else "#FFFFFF")
                         if not hc else QColor(t["text.primary"]))
                p.drawText(inner.adjusted(4, 2, -4, -2), Qt.AlignLeft | Qt.AlignTop,
                           fm.elidedText(display_name(ix, i), Qt.ElideRight, int(w - 8)))
        if self.sel:
            for x, y, w, h, k, i, kind in self.rects:
                if (k, i) == self.sel and kind != self.SMALL:
                    p.setPen(QPen(QColor(t["accent"]), 2))
                    p.setBrush(Qt.NoBrush)
                    p.drawRect(QRectF(x + 1, y + 1, w - 2, h - 2))
                    break

    # ---------- input ----------
    def hit(self, pos):
        x, y = pos.x(), pos.y()
        for rx, ry, rw, rh, k, i, kind in reversed(self.rects):
            if rx <= x < rx + rw and ry <= y < ry + rh:
                return k, i, kind
        return None

    def _tip(self, k, i):
        ix = self.locs[k]
        return f"{ix.path(i) or display_name(ix, i)}\n{fmt_size(int(ix.tree_alloc[i]))}"

    def mouseMoveEvent(self, e):
        h = self.hit(e.position())
        if h:
            k, i, kind = h
            text = (tr("Small items in {name}", name=display_name(self.locs[k], i)) if kind == self.SMALL
                    else self._tip(k, i))
            QToolTip.showText(e.globalPosition().toPoint(), text, self)

    def mousePressEvent(self, e):
        h = self.hit(e.position())
        if h and e.button() == Qt.LeftButton:
            self.sel = h[:2]
            self.update()
            self.selected.emit(*h[:2])

    def mouseDoubleClickEvent(self, e):
        h = self.hit(e.position())
        if h and h[2] != self.LEAF:
            self.set_focus(*h[:2])

    def contextMenuEvent(self, e):
        h = self.hit(e.pos())
        if h:
            self.menuRequested.emit(h[0], h[1], e.globalPos())

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Backspace:
            self.up()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter) and self.sel:
            self.set_focus(*self.sel)
        else:
            super().keyPressEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._dirty = True


# ---------------------------------------------------------------- page
class SpacePage(QWidget):
    startRequested = Signal(list, bool)
    stopRequested = Signal()
    pauseToggled = Signal(bool)
    relaunchRequested = Signal(list)
    basketRequested = Signal(list)       # [(path, size, mtime, is_dir, files)]
    duplicatesRequested = Signal(str)

    def __init__(self, settings, locs=None):
        super().__init__()
        self.setObjectName("Page")
        self.settings = settings
        self.locs = []
        drives = list_drives()
        self.folders = [f for f in settings.get("space_folders") or [] if os.path.isdir(f)]
        self.selected = [r for r in settings.get("space_roots") or [] if r in drives or r in self.folders]
        if not self.selected and drives:
            sysdrive = os.environ.get("SystemDrive", "C:") + "\\"
            self.selected = [sysdrive if sysdrive in drives else drives[0]]
        self.stack = QStackedWidget()
        self.stack.addWidget(self._pick_view())
        self.stack.addWidget(self._scan_view())
        self.stack.addWidget(self._map_view())
        self.setLayout(vbox(self.stack, spacing=0))
        if locs:
            self.show_map(locs)

    # ---------- 1. pick ----------
    def _pick_view(self):
        title = label(tr("Space Map"), "display")
        sub = label(tr("See what fills your drives. Pick one or more, map them in seconds, then free space safely."),
                    "secondary", wrap=True)
        self.grid = QGridLayout()
        self.grid.setSpacing(12)
        add = button("+  " + tr("Map a folder"))
        add.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        add.clicked.connect(self._add_folder)
        content = QWidget()
        content.setLayout(vbox(title, sub, 20, label(tr("Drives and folders"), "heading"), self.grid,
                               hbox(add, None), None, spacing=10, margins=(24, 20, 24, 20)))
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setWidget(content)
        self.banner = Banner(tr("Fast mapping reads the drive index directly and needs administrator rights."))
        rb = self.banner.add(button(tr("Restart as administrator"), "primary"))
        nb = self.banner.add(button(tr("Map without it")))
        rb.clicked.connect(lambda: self.relaunchRequested.emit([]))
        nb.clicked.connect(lambda: self._start(force_normal=True))
        self.banner.hide()
        footer = QFrame()
        footer.setObjectName("Footer")
        self.summary = label("", "heading")
        self.back_btn = button(tr("Back to the map"))
        self.back_btn.clicked.connect(lambda: self.stack.setCurrentIndex(2))
        self.back_btn.hide()
        self.start_btn = button(tr("Map space"), "primary", "large")
        self.start_btn.clicked.connect(lambda: self._start())
        footer.setLayout(vbox(self.banner, hbox(self.summary, None, self.back_btn, self.start_btn),
                              spacing=10, margins=(24, 14, 24, 16)))
        w = QWidget()
        w.setLayout(vbox(sc, footer, spacing=0))
        self._build_cards()
        return w

    def _build_cards(self):
        while self.grid.count():
            it = self.grid.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        cards = [LocationCard(r, drive_info(r)) for r in list_drives()]
        for f in self.folders:
            c = LocationCard(f, removable_folder=True)
            c.removed.connect(self._remove_folder)
            cards.append(c)
        for n, c in enumerate(cards):
            c.setSelected(c.path in self.selected)
            c.clicked.connect(lambda c=c: self._toggle(c))
            self.grid.addWidget(c, n // 4, n % 4)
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
        d = QFileDialog.getExistingDirectory(self, tr("Choose a folder to map"))
        if d:
            self.add_folder(os.path.normpath(d))

    def add_folder(self, d):
        if d not in self.folders:
            self.folders.append(d)
        if d not in self.selected:
            self.selected.append(d)
        self._build_cards()

    def _remove_folder(self, path):
        self.folders.remove(path)
        if path in self.selected:
            self.selected.remove(path)
        self._build_cards()

    def _update_summary(self):
        n = len(self.selected)
        self.summary.setText(plural(n, "{n} location", "{n} locations") if n else tr("No location selected"))
        self.start_btn.setEnabled(n > 0)

    def _start(self, force_normal=False):
        if not self.selected:
            return
        fast = IS_WIN and not force_normal
        whole_ntfs = [r for r in self.selected if r in list_drives() and drive_info(r)["fs"] == "NTFS"]
        if fast and whole_ntfs and not is_admin():
            self.banner.show()
            return
        self.banner.hide()
        self.settings["space_roots"] = list(self.selected)
        self.settings["space_folders"] = list(self.folders)
        self.startRequested.emit(list(self.selected), fast)

    # ---------- 2. scanning ----------
    def _scan_view(self):
        self.scan_title = label("", "display")
        sub = label(tr("You can keep using your PC. The map opens when every location is done."),
                    "secondary", wrap=True)
        self.rows_box = vbox(spacing=14)
        self.pause_btn = button(tr("Pause"))
        self.pause_btn.setCheckable(True)
        self.pause_btn.toggled.connect(self._pause)
        stop = button(tr("Stop"))
        stop.clicked.connect(self.stopRequested.emit)
        self.elapsed = label("", "caption")
        w = QWidget()
        w.setLayout(vbox(self.scan_title, sub, 20, self.rows_box, 16, hbox(self.pause_btn, stop, 12, self.elapsed, None),
                         None, spacing=6, margins=(24, 20, 24, 24)))
        self._tick = QTimer(self)
        self._tick.timeout.connect(self._show_elapsed)
        return w

    def scan_started(self, roots):
        while self.rows_box.count():                 # one widget per row, so old rows go away whole
            self.rows_box.takeAt(0).widget().deleteLater()
        self.rows = []
        for r in roots:
            bar = QProgressBar()
            bar.setTextVisible(False)
            bar.setRange(0, 0)
            count = label(tr("waiting"), "caption")
            row = QWidget()
            row.setLayout(vbox(hbox(label(shorten_middle(r, 60), "heading"), None, count), bar, spacing=6))
            self.rows_box.addWidget(row)
            self.rows.append((bar, count))
        self.scan_title.setText(tr("Mapping {what}", what=plural(len(roots), "{n} location", "{n} locations")))
        self.pause_btn.setChecked(False)
        self._t0 = time.monotonic()
        self._tick.start(500)
        self._show_elapsed()
        self.stack.setCurrentIndex(1)

    def _show_elapsed(self):
        self.elapsed.setText(tr("{s} s", s=f"{time.monotonic() - self._t0:.0f}"))

    def _pause(self, on):
        self.pause_btn.setText(tr("Resume") if on else tr("Pause"))
        self.pauseToggled.emit(on)

    def on_event(self, kind, data):
        if kind == "space":
            k, frac, n = data
            bar, count = self.rows[k]
            if frac is None:
                bar.setRange(0, 0)
            else:
                bar.setRange(0, 1000)
                bar.setValue(int(frac * 1000))
            count.setText(tr("{n} items found", n=fmt_int(n)))
        elif kind == "space_done":
            bar, count = self.rows[data]
            bar.setRange(0, 1)
            bar.setValue(1)

    def scan_finished(self, ok):
        self._tick.stop()
        if not ok:
            self.stack.setCurrentIndex(2 if self.locs else 0)

    # ---------- 3. map ----------
    def _map_view(self):
        new = button("←  " + tr("New map"), "ghost")
        new.clicked.connect(self.show_pick)
        self.crumb = label("", "heading")
        up = button(tr("Up"), tip=tr("Show the folder above in the treemap (Backspace)"))
        up.clicked.connect(lambda: self.treemap.up())
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search: names, *.iso, >1GB"))
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(240)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.timeout.connect(self._run_search)
        self.search.textChanged.connect(lambda _: self._search_timer.start(250))
        rescan = button(tr("Rescan"))
        rescan.clicked.connect(lambda: self.startRequested.emit([ix.root_path for ix in self.locs],
                                                                IS_WIN and is_admin()))
        self.note = label("", "caption", wrap=True)
        toolbar = vbox(hbox(new, 8, self.crumb, None, up, self.search, rescan, spacing=8), self.note,
                       spacing=4, margins=(24, 16, 24, 8))

        self.model = SpaceModel(self)
        self.tree = SpaceTree()
        self.tree.setModel(self.model)
        self.tree.setUniformRowHeights(True)
        self.tree.setAlternatingRowColors(False)
        self.tree.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tree.setItemDelegateForColumn(2, ShareDelegate(self.tree))
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        self.tree.selectionModel().currentChanged.connect(self._tree_current)
        self.tree.deleteRequested.connect(self._delete_current)
        self.tree.zoomRequested.connect(self._zoom_current)
        hdr = self.tree.header()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(0, hdr.ResizeMode.Stretch)
        for col, wd in ((1, 96), (2, 130), (3, 90), (4, 80), (5, 130)):
            self.tree.setColumnWidth(col, wd)
        self.tree.setColumnHidden(3, True)
        self.tree.setAccessibleName(tr("Folder tree"))

        self.treemap = Treemap()
        self.treemap.selected.connect(self._map_selected)
        self.treemap.zoomed.connect(self._update_crumb)
        self.treemap.menuRequested.connect(self._menu)

        top = QSplitter(Qt.Horizontal)
        top.addWidget(self.tree)
        top.addWidget(self.treemap)
        top.setStretchFactor(0, 11)
        top.setStretchFactor(1, 9)

        self.tabs = QTabWidget()
        self.types = QTreeWidget()
        self.types.setHeaderLabels([tr("Type"), tr("Size on disk"), tr("Files"), tr("Share")])
        self.types.itemSelectionChanged.connect(self._type_selected)
        self.largest = self._list_widget()
        self.found = self._list_widget()
        self.tabs.addTab(self.types, tr("File types"))
        self.tabs.addTab(self.largest, tr("Largest files"))
        th = self.types.header()
        th.setStretchLastSection(False)
        th.setSectionResizeMode(0, th.ResizeMode.Stretch)
        for col, wd in ((1, 120), (2, 100), (3, 90)):
            self.types.setColumnWidth(col, wd)

        split = QSplitter(Qt.Vertical)
        split.addWidget(top)
        split.addWidget(self.tabs)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        body = QWidget()
        body.setLayout(vbox(split, margins=(24, 0, 24, 16)))
        w = QWidget()
        w.setLayout(vbox(toolbar, body, spacing=0))
        w.layout().setStretch(1, 1)
        return w

    def _list_widget(self):
        tw = QTreeWidget()
        tw.setRootIsDecorated(False)
        tw.setUniformRowHeights(True)
        tw.setHeaderLabels([tr("Name"), tr("Size on disk"), tr("Folder"), tr("Modified")])
        tw.setColumnWidth(0, 260)
        tw.setColumnWidth(1, 110)
        tw.setColumnWidth(2, 420)
        tw.setContextMenuPolicy(Qt.CustomContextMenu)
        tw.customContextMenuRequested.connect(lambda pos, tw=tw: self._list_menu(tw, pos))
        tw.itemActivated.connect(lambda it, _c: self.reveal(*it.data(0, Qt.UserRole)))
        return tw

    def show_pick(self):
        self.back_btn.setVisible(bool(self.locs))
        self._build_cards()
        self.stack.setCurrentIndex(0)

    def show_map(self, locs):
        self.locs = locs
        self.model.set_locations(locs)
        self.treemap.set_locations(locs)
        if len(locs) == 1:
            self.tree.expand(self.model.index(0, 0))
        self._fill_lists()
        bits = []
        for ix in locs:
            how = tr("read the drive index (MFT)") if ix.method == "mft" else tr("walked the folders")
            bits.append(tr("{where}: {files}, {size} on disk, {how} in {s} s.", where=ix.root_path,
                           files=plural(ix.total_files, "{n} file", "{n} files"),
                           size=fmt_size(int(ix.tree_alloc[ix.root])), how=how, s=f"{ix.elapsed:.1f}"))
            if ix.method == "walk" and IS_WIN:
                bits.append(tr("Sizes on disk are estimates; hard links may count twice."))
            if getattr(ix, "errors", 0):
                bits.append(tr("{n} folders could not be read.", n=fmt_int(ix.errors)))
        self.note.setText("  ".join(bits))
        self.search.clear()
        self.stack.setCurrentIndex(2)

    def refresh(self):
        self.model.changed()
        self.treemap.relayout()
        self._fill_lists()
        if self.search.text().strip():
            self._run_search()

    def _fill_lists(self):
        self.types.clear()
        totals = {}
        for ix in self.locs:
            for cat, b, n, exts in ix.types():
                c = totals.setdefault(cat, [0, 0, {}])
                c[0] += b
                c[1] += n
                for e, eb, en in exts:
                    x = c[2].setdefault(e, [0, 0])
                    x[0] += eb
                    x[1] += en
        grand = sum(v[0] for v in totals.values()) or 1
        for cat, (b, n, exts) in sorted(totals.items(), key=lambda kv: -kv[1][0]):
            ci = CATEGORIES.index(cat)
            it = QTreeWidgetItem([tr(CAT_TEXT[cat]), fmt_size(b), fmt_int(n), f"{b * 100 / grand:.1f}%"])
            pm = QPixmap(12, 12)
            pm.fill(cat_colour(ci))
            it.setIcon(0, pm)
            it.setData(0, Qt.UserRole, ci)
            for col in (1, 2, 3):
                it.setTextAlignment(col, Qt.AlignRight | Qt.AlignVCenter)
            if cat != "system":
                for e, (eb, en) in sorted(exts.items(), key=lambda kv: -kv[1][0])[:200]:
                    ch = QTreeWidgetItem([e or tr("(no extension)"), fmt_size(eb), fmt_int(en),
                                          f"{eb * 100 / grand:.1f}%"])
                    ch.setData(0, Qt.UserRole, ci)
                    ch.setData(0, Qt.UserRole + 1, e)
                    for col in (1, 2, 3):
                        ch.setTextAlignment(col, Qt.AlignRight | Qt.AlignVCenter)
                    it.addChild(ch)
            self.types.addTopLevelItem(it)
        rows = []
        for k, ix in enumerate(self.locs):
            rows.extend((int(ix.alloc[i]), k, int(i)) for i in ix.largest(1000))
        rows.sort(reverse=True)
        self._fill(self.largest, [(k, i) for _, k, i in rows[:1000]])

    def _fill(self, tw, items):
        tw.clear()
        out = []
        for k, i in items:
            ix = self.locs[k]
            path = ix.path(i) or display_name(ix, i)
            it = QTreeWidgetItem([display_name(ix, i), fmt_size(int(ix.tree_alloc[i])),
                                  os.path.dirname(path), fmt_time(float(ix.mtime[i])) if ix.mtime[i] > 0 else ""])
            it.setData(0, Qt.UserRole, (k, i))
            it.setToolTip(0, path)
            it.setToolTip(2, os.path.dirname(path))
            it.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
            out.append(it)
        tw.addTopLevelItems(out)

    def _run_search(self):
        q = self.search.text().strip()
        idx = self.tabs.indexOf(self.found)
        if not q:
            if idx >= 0:
                self.tabs.removeTab(idx)
            return
        rows = []
        for k, ix in enumerate(self.locs):
            rows.extend((int(ix.tree_alloc[i]), k, int(i)) for i in ix.search(q, 1000))
        rows.sort(reverse=True)
        self._fill(self.found, [(k, i) for _, k, i in rows[:1000]])
        title = tr("Search ({n})", n=fmt_int(min(len(rows), 1000)))
        if idx < 0:
            idx = self.tabs.addTab(self.found, title)
        else:
            self.tabs.setTabText(idx, title)
        self.tabs.setCurrentIndex(idx)

    def _type_selected(self):
        its = self.types.selectedItems()
        self.treemap.highlight(its[0].data(0, Qt.UserRole) if its else None,
                               its[0].data(0, Qt.UserRole + 1) if its else None)

    # ---------- selection sync ----------
    def _tree_current(self, cur, _prev):
        if cur.isValid():
            self.treemap.select(*self.model.item(cur))

    def reveal(self, k, i):
        idx = self.model.index_for(k, i)
        self.tree.setCurrentIndex(idx)
        self.tree.scrollTo(idx, QAbstractItemView.PositionAtCenter)
        self.treemap.select(k, i)

    def _map_selected(self, k, i):
        idx = self.model.index_for(k, i)
        self.tree.blockSignals(True)
        self.tree.setCurrentIndex(idx)
        self.tree.blockSignals(False)
        self.tree.scrollTo(idx, QAbstractItemView.PositionAtCenter)

    def _zoom_current(self):
        cur = self.tree.currentIndex()
        if cur.isValid():
            self.treemap.set_focus(*self.model.item(cur))

    def _update_crumb(self):
        f = self.treemap.focus
        if f is None:
            self.crumb.setText(tr("All locations"))
            return
        k, i = f
        ix = self.locs[k]
        parts = [display_name(ix, a) for a in ix.ancestors(i)]
        self.crumb.setText(shorten_middle(" › ".join(parts), 80))

    # ---------- actions ----------
    def _tree_menu(self, pos):
        idx = self.tree.indexAt(pos)
        if idx.isValid():
            self._menu(*self.model.item(idx), self.tree.viewport().mapToGlobal(pos))

    def _list_menu(self, tw, pos):
        it = tw.itemAt(pos)
        if it:
            self._menu(*it.data(0, Qt.UserRole), tw.viewport().mapToGlobal(pos))

    def _menu(self, k, i, gpos):
        ix = self.locs[k]
        path = ix.path(i)
        m = QMenu(self)
        if ix.is_dir(i):
            m.addAction(tr("Show in treemap"), lambda: self.treemap.set_focus(k, i))
        m.addAction(tr("Show in tree"), lambda: self.reveal(k, i))
        if path and not ix.flags[i] & F_GONE:
            m.addSeparator()
            m.addAction(tr("Open"), lambda: open_file(path))
            m.addAction(tr("Show in Explorer"), lambda: open_in_explorer(path))
            m.addAction(tr("Copy path"), lambda: QGuiApplication.clipboard().setText(path))
            m.addSeparator()
            a = m.addAction(tr("Add to cleanup"), lambda: self.add_to_basket(k, i))
            a.setEnabled(can_remove(ix, i))
            if ix.is_dir(i):
                m.addAction(tr("Find duplicates here"), lambda: self.duplicatesRequested.emit(path))
        m.exec(gpos)

    def _delete_current(self):
        cur = self.tree.currentIndex()
        if cur.isValid():
            self.add_to_basket(*self.model.item(cur))

    def add_to_basket(self, k, i):
        ix = self.locs[k]
        if can_remove(ix, i):
            self.basketRequested.emit([(ix.path(i), int(ix.tree_alloc[i]), float(ix.mtime[i]), ix.is_dir(i),
                                        int(ix.files[i]))])

    def _apply(self, paths, fn):
        hit = False
        for p in paths:
            for ix in self.locs:
                i = ix.find(p)
                if i is not None:
                    getattr(ix, fn)(i)
                    hit = True
                    break
        if hit:
            self.refresh()

    def on_removed(self, paths):
        self._apply(paths, "remove")

    def on_restored(self, paths):
        self._apply(paths, "restore")
