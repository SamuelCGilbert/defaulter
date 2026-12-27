"""PLACEHOLDER window. Functional, intentionally plain; to be redesigned."""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from .. import api
from ..fuzzy import match

ROLE_APP = Qt.ItemDataRole.UserRole


def _icon(name: str) -> QIcon:
    if name and os.path.isabs(name):
        return QIcon(name)
    return QIcon.fromTheme(name) if name else QIcon()


class MainWindow(QDialog):
    def __init__(self, target: str | None) -> None:
        super().__init__()
        self.setWindowTitle("Choose Default App")
        self.resize(520, 620)
        self.ft: api.FileType | None = None
        self.choices: list[api.Choice] = []

        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.type_input = QLineEdit(placeholderText="File, extension or MIME type (e.g. mkv)")
        self.type_input.returnPressed.connect(self._load_from_input)
        top.addWidget(self.type_input)
        go = QPushButton("Look up")
        go.clicked.connect(self._load_from_input)
        top.addWidget(go)
        lay.addLayout(top)

        self.header = QLabel()
        self.header.setWordWrap(True)
        lay.addWidget(self.header)

        self.search = QLineEdit(placeholderText="Search apps…")
        self.search.textChanged.connect(self._populate)
        lay.addWidget(self.search)

        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda *_: self._apply(open_after=False))
        self.list.currentItemChanged.connect(lambda *_: self._update_buttons())
        lay.addWidget(self.list, 1)

        buttons = QDialogButtonBox()
        self.undo_btn = buttons.addButton("Undo last change", QDialogButtonBox.ButtonRole.ResetRole)
        self.undo_btn.clicked.connect(self._undo)
        self.open_btn = buttons.addButton("Set and open", QDialogButtonBox.ButtonRole.ActionRole)
        self.open_btn.clicked.connect(lambda: self._apply(open_after=True))
        self.set_btn = buttons.addButton("Set as default", QDialogButtonBox.ButtonRole.AcceptRole)
        self.set_btn.clicked.connect(lambda: self._apply(open_after=False))
        buttons.addButton(QDialogButtonBox.StandardButton.Close).clicked.connect(self.reject)
        lay.addWidget(buttons)

        if target:
            self.type_input.setText(target)
            self._load(target)
        else:
            self.header.setText("Type a file extension above to begin.")
            self._update_buttons()

    def _load_from_input(self) -> None:
        self._load(self.type_input.text())

    def _load(self, target: str) -> None:
        try:
            self.ft = api.resolve(target)
        except ValueError as e:
            self.header.setText(str(e))
            self.ft = None
            self.choices = []
            self._populate()
            return
        ft = self.ft
        current = api.current_default(ft)
        ext = f".{ft.extension} — " if ft.extension else ""
        self.header.setText(
            f"<b>{ext}{ft.comment}</b> <small>({ft.mime})</small><br>"
            f"Opens with: <b>{current.name if current else 'nothing set'}</b>"
        )
        self.choices = api.choices_for(ft)
        self._populate()
        self.search.setFocus()

    def _populate(self) -> None:
        self.list.clear()
        q = self.search.text().strip()
        rows = self.choices
        if q:
            scored = [(match(q, [c.app.name, c.app.generic_name, c.app.id, " ".join(c.app.keywords)]), c) for c in rows]
            rows = [c for s, c in sorted(((s, c) for s, c in scored if s is not None), key=lambda x: (x[1].group, -x[0]))]
        group = None
        for c in rows:
            if c.group != group:
                group = c.group
                head = QListWidgetItem(group.label)
                head.setFlags(Qt.ItemFlag.NoItemFlags)
                f = head.font()
                f.setBold(True)
                head.setFont(f)
                self.list.addItem(head)
            item = QListWidgetItem(_icon(c.app.icon), c.app.name)
            item.setToolTip(f"{c.app.id}\n{c.reason}" if c.reason else c.app.id)
            item.setData(ROLE_APP, c.app.id)
            self.list.addItem(item)
        for i in range(self.list.count()):
            if self.list.item(i).data(ROLE_APP):
                self.list.setCurrentRow(i)
                break
        self._update_buttons()

    def _update_buttons(self) -> None:
        has = self.ft is not None and self.list.currentItem() is not None
        self.set_btn.setEnabled(has)
        self.open_btn.setEnabled(has and bool(self.ft and self.ft.path))

    def _apply(self, open_after: bool) -> None:
        item = self.list.currentItem()
        if not self.ft or not item or not item.data(ROLE_APP):
            return
        app = api.all_apps()[item.data(ROLE_APP)]
        try:
            api.set_default(self.ft, app.id)
        except Exception as e:  # noqa: BLE001 - show any failure to the user
            QMessageBox.critical(self, "Couldn't change the default", str(e))
            return
        if open_after and self.ft.path:
            api.launch(app, [self.ft.path])
        self.accept()

    def _undo(self) -> None:
        restored = api.undo()
        QMessageBox.information(self, "Undo", f"Restored {restored}." if restored else "Nothing to undo.")
        if self.ft:
            self._load(self.type_input.text())
