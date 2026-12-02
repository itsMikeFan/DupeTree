"""Review gate: the cleanup basket, its warnings, and the final move to the Recycle Bin."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QFrame, QProgressBar, QTreeWidget, QTreeWidgetItem, QWidget

from .widgets import Banner, button, hbox, label, vbox
from ..engine.fmt import fmt_size, fmt_time
from ..i18n import plural, tr
from ..session import drive


class ReviewPage(QWidget):
    backRequested = Signal()
    verifyRequested = Signal(list)
    executeRequested = Signal(list)
    changed = Signal()

    def __init__(self, session):
        super().__init__()
        self.setObjectName("Page")
        self.s = session
        self.title = label(tr("Review cleanup"), "display")
        self.sub = label("", "secondary", wrap=True)
        self.drives = label("", "caption")
        self.warn_box = vbox(spacing=8)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(3)
        self.tree.setHeaderLabels([tr("File"), tr("Size"), tr("Modified")])
        self.tree.setRootIsDecorated(True)
        self.tree.setUniformRowHeights(True)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, self.tree.header().ResizeMode.Stretch)
        self.tree.setColumnWidth(1, 110)
        self.tree.setColumnWidth(2, 150)
        self.empty = label(tr("The cleanup basket is empty. Tick copies on the Results screen, or add items from Space Map."),
                           "secondary", wrap=True)
        self.empty.setAlignment(Qt.AlignCenter)

        footer = QFrame()
        footer.setObjectName("Footer")
        back = button("←  " + tr("Back"))
        back.clicked.connect(self.backRequested.emit)
        self.go = button("", "danger", "large")
        self.go.clicked.connect(self._execute)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.hide()
        self.progress_label = label("", "caption")
        self.gate_note = label("", "caption")
        footer.setLayout(vbox(self.progress, hbox(back, 12, vbox(self.gate_note, self.progress_label, spacing=0),
                                                  None, self.go), spacing=10, margins=(24, 14, 24, 16)))
        self.setLayout(vbox(vbox(self.title, self.sub, self.drives, 12, self.warn_box, 8, self.tree, self.empty,
                                 spacing=4, margins=(24, 20, 24, 12)), footer, spacing=0))
        self.layout().setStretch(0, 1)
        self.acks = {}
        self.busy = False

    def reload(self):
        items, warn = self.s.review()
        n = sum(len(fs) for _, fs in items)
        size = sum(f.size for _, fs in items for f in fs)
        self.sub.setText(tr("{files} ({size}) will be moved to the Recycle Bin. The kept copy in each group stays where it is.",
                            files=plural(n, "{n} file", "{n} files"), size=fmt_size(size)))
        per = {}
        for _, fs in items:
            for f in fs:
                per[drive(f.path)] = per.get(drive(f.path), 0) + f.size
        self.drives.setText("   ".join(f"{d} {fmt_size(v)}" for d, v in sorted(per.items())))
        self._warnings(warn)
        self.tree.clear()
        for g, fs in items[:3000]:
            k = self.s.keeper.get(id(g))
            head = tr("From Space Map") if g.kind == "space" else tr("Keeping: {path}", path=k.path if k else "?")
            top = QTreeWidgetItem([head,
                                   fmt_size(sum(f.size for f in fs)), ""])
            top.setToolTip(0, k.path if k else "")
            f0 = top.font(0)
            f0.setBold(True)
            top.setFont(0, f0)
            for f in fs:
                c = QTreeWidgetItem([f.path, fmt_size(f.size), fmt_time(f.mtime)])
                c.setToolTip(0, f.path)
                c.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
                top.addChild(c)
            self.tree.addTopLevelItem(top)
        if len(items) <= 50:
            self.tree.expandAll()
        self.tree.setVisible(n > 0)
        self.empty.setVisible(n == 0)
        self.go.setText(tr("Move {files} ({size}) to Recycle Bin", files=plural(n, "{n} file", "{n} files"),
                           size=fmt_size(size)))
        self._gate()

    def _clear_warnings(self):
        while self.warn_box.count():
            it = self.warn_box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

    def _warnings(self, warn):
        self._clear_warnings()
        self.blocking = {}

        def add(key, groups, text, fixes, ack_text=None):
            if not groups:
                return
            b = Banner(text, "danger")
            for name, fn in fixes:
                bt = b.add(button(name))
                bt.clicked.connect(lambda _=False, fn=fn, gs=groups: fn(gs))
            if ack_text:
                cb = QCheckBox(ack_text)
                cb.setChecked(self.acks.get(key, False))
                cb.toggled.connect(lambda on, k=key: self._ack(k, on))
                b.lay.insertWidget(1, cb)
                self.blocking[key] = cb
            else:
                self.blocking[key] = None
            self.warn_box.addWidget(b)

        add("no_copy", warn["no_copy"],
            tr("No copy left in {n}. Every file in these groups is in the basket.",
               n=plural(len(warn["no_copy"]), "{n} group", "{n} groups")),
            [(tr("Keep one"), self._keep_one)])
        add("space", warn["space"],
            tr("{n} from Space Map are not duplicates. No copy of them stays behind.",
               n=plural(len(warn["space"]), "{n} item", "{n} items")),
            [(tr("Remove from basket"), self._remove)], tr("I understand"))
        add("big", warn["big"],
            tr("{n} are larger than 10 GB or hold more than 10,000 files.",
               n=plural(len(warn["big"]), "{n} item", "{n} items")),
            [(tr("Remove from basket"), self._remove)], tr("Yes, move them"))
        add("unverified", warn["unverified"],
            tr("{n} only match by name and size. Their content was not compared.",
               n=plural(len(warn["unverified"]), "{n} group", "{n} groups")),
            [(tr("Verify now"), self.verifyRequested.emit), (tr("Remove from basket"), self._remove)],
            tr("Move anyway"))
        add("different", warn["different"],
            tr("{n} have different content from the kept copy. These are not duplicates.",
               n=plural(len(warn["different"]), "{n} group", "{n} groups")),
            [(tr("Remove from basket"), self._remove)], tr("I know they differ"))
        add("risky", warn["risky"],
            tr("{n} are inside games, apps or system folders. Removing them can break that software.",
               n=plural(len(warn["risky"]), "{n} group", "{n} groups")),
            [(tr("Remove from basket"), self._remove)], tr("I understand"))

    def _ack(self, key, on):
        self.acks[key] = on
        self._gate()

    def _gate(self):
        n = len(self.s.checked)
        open_ = [k for k, cb in getattr(self, "blocking", {}).items() if cb is None or not cb.isChecked()]
        ok = n > 0 and not open_ and not self.busy
        self.go.setEnabled(ok)
        if n and open_:
            self.gate_note.setText(tr("Resolve or confirm every warning above to continue."))
        elif n:
            self.gate_note.setText(tr("You can undo this from History while the files are in the Recycle Bin."))
        else:
            self.gate_note.setText("")

    def _keep_one(self, groups):
        self.s.keep_one(groups)
        self.changed.emit()
        self.reload()

    def _remove(self, groups):
        self.s.remove_from_basket(groups)
        self.changed.emit()
        self.reload()

    def _execute(self):
        self.executeRequested.emit(self.s.basket())

    def set_busy(self, busy, text=""):
        self.busy = busy
        self.progress.setVisible(busy)
        self.progress.setRange(0, 0 if busy else 1)
        self.progress_label.setText(text)
        self._gate()

    def set_progress(self, done, total):
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(done)
        self.progress_label.setText(tr("{done} of {total} files", done=done, total=total))
