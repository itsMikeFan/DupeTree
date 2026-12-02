"""History: past cleanups (restore from the Recycle Bin) and past scans (reopen results)."""

import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem, QWidget

from .widgets import button, hbox, label, vbox
from ..engine.fmt import fmt_int, fmt_size
from ..i18n import plural, tr


def _when(t):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t))


STATUS = {"recycled": "In Recycle Bin", "restored": "Restored", "failed": "Not moved"}


class HistoryPage(QWidget):
    restoreRequested = Signal(int, list)
    openScanRequested = Signal(int)

    def __init__(self, store):
        super().__init__()
        self.setObjectName("Page")
        self.store = store
        self.cleanups = QTreeWidget()
        self.cleanups.setHeaderLabels([tr("Cleanup"), tr("Files"), tr("Size"), tr("Status")])
        self.cleanups.setColumnWidth(0, 520)
        self.cleanups.setSelectionMode(QTreeWidget.ExtendedSelection)
        self.cleanups.itemExpanded.connect(self._load_items)
        self.restore_btn = button(tr("Restore selected"), "primary")
        self.restore_btn.clicked.connect(self._restore)
        self.scans = QTreeWidget()
        self.scans.setRootIsDecorated(False)
        self.scans.setHeaderLabels([tr("Scan"), tr("Locations"), tr("Groups"), tr("Reclaimable")])
        self.scans.setColumnWidth(0, 160)
        self.scans.setColumnWidth(1, 360)
        open_btn = button(tr("Open results"))
        open_btn.clicked.connect(self._open_scan)
        self.scans.itemDoubleClicked.connect(lambda *_: self._open_scan())
        self.empty = label(tr("No cleanups yet. Files you move to the Recycle Bin appear here so you can restore them."),
                           "secondary", wrap=True)
        self.setLayout(vbox(label(tr("History"), "display"),
                            label(tr("Restore files moved by DupeTree, as long as they are still in the Recycle Bin."),
                                  "secondary", wrap=True), 14,
                            hbox(label(tr("Cleanups"), "heading"), None, self.restore_btn), self.empty, self.cleanups, 16,
                            hbox(label(tr("Recent scans"), "heading"), None, open_btn), self.scans,
                            spacing=8, margins=(24, 20, 24, 24)))
        self.layout().setStretch(5, 3)
        self.layout().setStretch(8, 2)

    def reload(self):
        self.cleanups.clear()
        rows = self.store.cleanups()
        for c in rows:
            it = QTreeWidgetItem([_when(c["at"]), fmt_int(c["files"]), fmt_size(c["bytes"]),
                                  tr("{n} restorable", n=fmt_int(c["restorable"])) if c["restorable"] else tr("Restored")])
            it.setData(0, Qt.UserRole, ("cleanup", c["id"]))
            it.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)
            self.cleanups.addTopLevelItem(it)
        self.empty.setVisible(not rows)
        self.cleanups.setVisible(bool(rows))
        self.scans.clear()
        for s in self.store.scans():
            it = QTreeWidgetItem([_when(s["at"]), ", ".join(s["roots"]), fmt_int(s["groups"]),
                                  fmt_size(s["reclaimable"])])
            it.setData(0, Qt.UserRole, s["id"])
            self.scans.addTopLevelItem(it)

    def _load_items(self, it):
        if it.childCount() or it.data(0, Qt.UserRole)[0] != "cleanup":
            return
        cid = it.data(0, Qt.UserRole)[1]
        for row in self.store.cleanup_items(cid):
            ch = QTreeWidgetItem([row["path"], "", fmt_size(row["size"]), tr(STATUS[row["status"]])])
            ch.setToolTip(0, row["path"])
            ch.setData(0, Qt.UserRole, ("item", cid, row["path"], row["status"]))
            it.addChild(ch)

    def _restore(self):
        sel = self.cleanups.selectedItems()
        want = {}
        for it in sel:
            d = it.data(0, Qt.UserRole)
            if d[0] == "cleanup":
                want.setdefault(d[1], set()).update(
                    r["path"] for r in self.store.cleanup_items(d[1]) if r["status"] == "recycled")
            elif d[3] == "recycled":
                want.setdefault(d[1], set()).add(d[2])
        if not want:
            self.window().toast(tr("Select a cleanup or files that are still in the Recycle Bin."))
            return
        for cid, paths in want.items():
            self.restoreRequested.emit(cid, sorted(paths))

    def _open_scan(self):
        it = self.scans.currentItem()
        if it:
            self.openScanRequested.emit(it.data(0, Qt.UserRole))
