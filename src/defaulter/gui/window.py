"""The keyboard-first default application picker."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QEvent, QSignalBlocker, QSize, Qt, QTimer
from PySide6.QtGui import QFont, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QStyle,
    QToolButton,
    QVBoxLayout,
)

from .. import api
from .results import Results, Row, icon
from .search import COMMON, LINK_NAMES, app_results, type_results, with_extension


class ElidedLabel(QLabel):
    """Keep long MIME names and desktop entry names from widening the window."""

    def __init__(self):
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.full_text = ""

    def show_text(self, text):
        self.full_text = text
        self.setToolTip(text)
        self.setText(self.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, self.width()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.show_text(self.full_text)


class MainWindow(QDialog):
    def __init__(self, target: str | None) -> None:
        super().__init__()
        self.setWindowTitle("Choose Default App")
        self.ft: api.FileType | None = None
        self.choices: list[api.Choice] = []
        self.catalog: list[api.FileType] = []
        self.type_query = ""
        self.current = ""
        self.finish = QTimer(self, singleShot=True)
        self.finish.timeout.connect(self.accept)
        self.dismiss = QTimer(self, singleShot=True)
        self.dismiss.timeout.connect(self._clear_message)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 12)
        layout.setSpacing(10)
        header = QHBoxLayout()
        self.back = QToolButton(autoRaise=True)
        self.back.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ArrowBack))
        self.back.setToolTip("Back to file types (Alt+Left)")
        self.back.setAccessibleName("Back to file types")
        self.back.clicked.connect(self._browse)
        header.addWidget(self.back)
        self.image = QLabel()
        header.addWidget(self.image)
        labels = QVBoxLayout()
        labels.setSpacing(2)
        self.title = ElidedLabel()
        font = self.font()
        font.setPointSizeF(font.pointSizeF() * 1.35)
        font.setWeight(QFont.Weight.DemiBold)
        self.title.setFont(font)
        self.subtitle = ElidedLabel()
        labels.addWidget(self.title)
        labels.addWidget(self.subtitle)
        header.addLayout(labels, 1)
        self.options = QToolButton(autoRaise=True)
        self.options.setIcon(
            QIcon.fromTheme("application-menu", self.style().standardIcon(QStyle.StandardPixmap.SP_TitleBarMenuButton))
        )
        self.options.setIconSize(QSize(22, 22))
        self.options.setToolTip("More options")
        self.options.setAccessibleName("More options")
        self.options.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.options)
        menu.addAction("Browse file types…", self._browse)
        self.hidden_apps = menu.addAction("Show hidden apps")
        self.hidden_apps.setCheckable(True)
        self.hidden_apps.toggled.connect(self._refresh)
        self.reset_action = menu.addAction("Reset to system default", self._reset)
        self.options.setMenu(menu)
        header.addWidget(self.options)
        layout.addLayout(header)

        self.types = QComboBox()
        self.types.setAccessibleName("File type for this extension")
        self.types.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.types.activated.connect(self._switch_type)
        layout.addWidget(self.types)
        self.search = QLineEdit(clearButtonEnabled=True)
        self.search.setMinimumHeight(max(34, self.fontMetrics().height() + 16))
        self.search.addAction(QIcon.fromTheme("edit-find"), QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self._populate)
        layout.addWidget(self.search)
        self.results = Results()
        self.results.itemDoubleClicked.connect(self._apply)
        self.results.currentRowChanged.connect(self._update_buttons)
        layout.addWidget(self.results, 1)
        self.message = QLabel(wordWrap=True, textFormat=Qt.TextFormat.PlainText)
        self.message.hide()
        layout.addWidget(self.message)

        footer = QHBoxLayout()
        self.undo_btn = QToolButton(autoRaise=True, text="Undo")
        self.undo_btn.setIcon(QIcon.fromTheme("edit-undo"))
        self.undo_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.undo_btn.setToolTip("Undo last default change (Ctrl+Alt+Z)")
        self.undo_btn.clicked.connect(self._undo)
        footer.addWidget(self.undo_btn)
        footer.addStretch()
        self.open_btn = QPushButton(QIcon.fromTheme("document-open"), "Set and open", autoDefault=False)
        self.open_btn.clicked.connect(self._set_and_open)
        footer.addWidget(self.open_btn)
        self.set_btn = QPushButton(default=True)
        self.set_btn.clicked.connect(self._apply)
        footer.addWidget(self.set_btn)
        layout.addLayout(footer)

        QShortcut(QKeySequence("Ctrl+Alt+Z"), self, activated=self._undo)
        QShortcut(QKeySequence("Alt+Left"), self, activated=self._browse)
        QShortcut(QKeySequence.StandardKey.Find, self, activated=self._focus_search)
        for widget in (
            self,
            self.search,
            self.results,
            self.back,
            self.options,
            self.types,
            self.undo_btn,
            self.open_btn,
            self.set_btn,
        ):
            widget.installEventFilter(self)
        self.resize(max(500, self.fontMetrics().averageCharWidth() * 58), 578)
        self.search.setFocus()
        if target:
            try:
                self._choose(api.resolve(target), direct=True)
            except ValueError as error:
                self._browse()
                self._message(str(error))
        else:
            self._browse()

    def _focus_search(self):
        self.search.setFocus()
        self.search.selectAll()

    def eventFilter(self, obj, event):
        if event.type() != QEvent.Type.KeyPress:
            return False
        key = event.key()
        mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        if key == Qt.Key.Key_Escape:
            self.reject()
            return True
        if self.finish.isActive():
            return key != Qt.Key.Key_Space
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not event.isAutoRepeat():
                if mods == Qt.KeyboardModifier.ControlModifier:
                    if self.ft and self.ft.path:
                        self._apply(open_after=True)
                elif not mods:
                    self._apply()
            return True
        if not mods and key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self.results.move_selection(1 if key == Qt.Key.Key_Down else -1)
            return True
        if obj is not self.search and (
            event.matches(QKeySequence.StandardKey.Paste)
            or (
                mods in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier)
                and (key == Qt.Key.Key_Backspace or (event.text().isprintable() and event.text().strip()))
            )
        ):
            self.search.setFocus()
            QApplication.sendEvent(self.search, event)
            return True
        return False

    def _browse(self):
        if self.finish.isActive():
            return
        self._clear_message()
        self.ft = None
        self.back.hide()
        self.types.hide()
        self.options.hide()
        self.image.setToolTip("")
        self.image.setPixmap(self.windowIcon().pixmap(QSize(48, 48), self.devicePixelRatioF()))
        self.title.show_text("Default applications")
        self.subtitle.show_text("Choose a file type or link to change what opens it.")
        self._start_search("Search file types, extensions or links…", self.type_query)

    def _choose(self, ft: api.FileType, direct=False):
        self.type_query = self.search.text()
        self.back.setVisible(not direct)
        self.options.show()
        self.types.clear()
        if ft.alternatives:
            for name in (ft.mime, *ft.alternatives):
                other = api.from_mime(name)
                if other:
                    self.types.addItem(
                        f".{ft.extension}  —  {other.comment} ({name})",
                        replace(other, extension=ft.extension, path=ft.path),
                    )
        self.types.setVisible(bool(ft.alternatives))
        self._load(ft)

    def _switch_type(self, index: int):
        self._load(self.types.itemData(index))

    def _load(self, ft: api.FileType):
        self._clear_message()
        self.ft = ft
        self.title.show_text(ft.comment)
        self.image.setPixmap(icon(ft.icon_name, ft.generic_icon_name).pixmap(QSize(48, 48), self.devicePixelRatioF()))
        self.image.setToolTip(ft.path or ft.mime)
        self.open_btn.setToolTip(f"Set and open {Path(ft.path).name} (Ctrl+Enter)")
        self._start_search("Search apps…", "")

    def _start_search(self, placeholder, query):
        self.search.setPlaceholderText(placeholder)
        self.search.setAccessibleName(placeholder.rstrip("…"))
        self.results.setAccessibleName("Applications" if self.ft else "File types")
        self.open_btn.setVisible(bool(self.ft and self.ft.path))
        self.set_btn.setText("Set as default" if self.ft else "Choose app…")
        self.set_btn.setIcon(QIcon.fromTheme("dialog-ok" if self.ft else "go-next"))
        with QSignalBlocker(self.search):
            self.search.setText(query)
        self._refresh()
        self._focus_search()

    def _refresh(self):
        if self.ft:
            self.choices = api.choices_for(self.ft, include_hidden=self.hidden_apps.isChecked())
            self.current = next((c.app.name for c in self.choices if c.group == api.Group.DEFAULT), "")
            self.reset_action.setVisible(bool(api.user_default(self.ft)))
        self._populate()

    def _populate(self):
        query = self.search.text().strip()
        self.results.clear()
        if self.ft:
            self._apps(query)
        else:
            self._file_types(query)
        if self.results.count():
            self.results.move_selection(1)
            self.results.scrollToTop()
        else:
            self.results.heading("No matching apps" if self.ft else "No matching file types")
        self._update_buttons()

    def _apps(self, query: str):
        ft = self.ft
        parts = [f".{ft.extension}", ft.mime] if ft.extension else [ft.mime]
        if not self.current:
            parts.append("No default set")
        elif query:
            parts.append(f"Opens with {self.current}")
        self.subtitle.show_text("  ·  ".join(parts))
        group = None
        for choice in app_results(self.choices, query):
            if not query and choice.group != group:
                group = choice.group
                self.results.heading(group.label)
            app = choice.app
            source = app.source
            badge = source if source in ("Snap", "Flatpak") else ""
            detail = choice.group.label if query else ""
            tip = "\n".join(filter(None, (app.name, app.generic_name, app.id, choice.reason)))
            self.results.add(app.name, Row(choice, detail, badge), tip)

    def _file_types(self, query: str):
        if not query:
            for group, targets in COMMON.items():
                self.results.heading(group)
                for target in targets:
                    ft = api.from_mime(target) if "/" in target else api.from_extension(target)
                    if ft:
                        self._add_type(ft)
            return
        if not self.catalog:
            self.catalog = api.available_types()
        for ft in type_results(self.catalog, query):
            self._add_type(ft)

    def _add_type(self, ft):
        ft = with_extension(ft)
        title = LINK_NAMES.get(ft.mime, ft.comment)
        detail = f".{ft.extension}" if ft.extension else ft.mime.removeprefix("x-scheme-handler/")
        self.results.add(title, Row(ft, detail), ft.mime)

    def _update_buttons(self):
        selected = self.results.selected()
        self.open_btn.setEnabled(bool(selected))
        self.set_btn.setEnabled(bool(selected))

    def _set_and_open(self):
        self._apply(open_after=True)

    def _apply(self, *_, open_after=False):
        selected = self.results.selected()
        if not selected or self.finish.isActive():
            return
        if isinstance(selected, api.FileType):
            self._choose(selected)
            return
        app = selected.app
        try:
            api.set_default(self.ft, app.id)
        except (OSError, KeyError, ValueError) as error:
            self._message(f"Couldn’t set the default. {error}")
            return
        if open_after and self.ft.path:
            try:
                api.launch(app, [self.ft.path])
            except (OSError, ValueError) as error:
                self._refresh()
                self._message(f"Default set to {app.name}, but the file couldn’t open. {error}")
                return
        self._message(f"Default set to {app.name}.")
        self.finish.start(650)
        self._lock_picker(True)

    def _lock_picker(self, locked):
        # Keep Undo and Escape available during the short success confirmation.
        for widget in (self.back, self.options, self.types, self.search, self.results, self.open_btn, self.set_btn):
            widget.setDisabled(locked)

    def _reset(self):
        try:
            api.reset_default(self.ft)
            self._refresh()
            self._message("Restored the system default.", 2500)
        except OSError as error:
            self._message(f"Couldn’t reset the default. {error}")

    def _undo(self):
        self.finish.stop()
        self._lock_picker(False)
        self._update_buttons()
        self.search.setFocus()
        try:
            restored = api.undo()
            self._refresh()
            self._message("Last change undone." if restored else "Nothing to undo.", 2500)
        except OSError as error:
            self._message(f"Couldn’t undo the last change. {error}")

    def _clear_message(self):
        self.dismiss.stop()
        self.message.hide()

    def _message(self, text, duration=0):
        self._clear_message()
        self.message.setText(text)
        self.message.show()
        if duration:
            self.dismiss.start(duration)
