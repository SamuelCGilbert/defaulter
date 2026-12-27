"""Exercise the actual Qt widgets without connecting to a desktop or starting apps."""

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QDialog

from defaulter import api
from defaulter.gui.window import MainWindow


@pytest.fixture
def picker(xdg_env, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    xdg_env.app(xdg_env.sys_apps, "old.desktop", "Name=Old editor\nExec=old\nMimeType=text/plain;\nKeywords=nova;")
    xdg_env.app(xdg_env.sys_apps, "pen.desktop", "Name=Pen\nExec=pen\nMimeType=text/plain;")
    xdg_env.app(xdg_env.sys_apps, "nova.desktop", "Name=Nova\nExec=nova\nX-Flatpak=nova")
    xdg_env.app(xdg_env.sys_apps, "hidden.desktop", "Name=Hidden\nExec=hidden\nNoDisplay=true")
    xdg_env.mimeapps("[Default Applications]\ntext/plain=old.desktop;")
    windows = []

    def create(target="txt"):
        win = MainWindow(target)
        windows.append(win)
        win.show()
        app.processEvents()
        return win

    yield create
    for win in windows:
        win.close()
        win.deleteLater()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def press(widget, key, modifiers=Qt.KeyboardModifier.NoModifier, text=""):
    QApplication.sendEvent(widget, QKeyEvent(QEvent.Type.KeyPress, key, modifiers, text))


def test_picker_keyboard(picker):
    win = picker()
    assert win.search.hasFocus()
    assert win.results.selected().app.id == "old.desktop"
    assert win.open_btn.isHidden()
    press(win.search, Qt.Key.Key_Down)
    assert win.results.selected().app.id == "pen.desktop"
    press(win.search, Qt.Key.Key_Up)
    assert win.results.selected().app.id == "old.desktop"
    win.results.setFocus()
    press(win.results, Qt.Key.Key_N, text="n")
    press(win.search, Qt.Key.Key_V, text="v")
    assert win.search.hasFocus() and win.search.text() == "nv"
    assert win.results.selected().app.id == "nova.desktop"
    press(win.search, Qt.Key.Key_Return)
    assert api.user_default(win.ft) == "nova.desktop"
    assert win.finish.isActive()
    win.finish.timeout.emit()
    assert win.result() == QDialog.DialogCode.Accepted and not win.isVisible()


def test_file_open_and_undo(picker, xdg_env, monkeypatch):
    path = xdg_env.root / "notes.txt"
    path.touch()
    opened = []
    monkeypatch.setattr(api, "launch", lambda app, paths: opened.append((app.id, paths)))
    win = picker(str(path))
    assert win.open_btn.isVisible()
    win.search.setText("pen")
    press(win.search, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    assert opened == [("pen.desktop", [str(path)])]
    assert api.user_default(win.ft) == "pen.desktop"
    win.undo_btn.click()
    assert api.user_default(win.ft) == "old.desktop"
    assert not win.finish.isActive()


def test_reset_hidden_and_no_results(picker):
    win = picker()
    win.search.setText("hdn")
    assert not win.set_btn.isEnabled()
    press(win.search, Qt.Key.Key_Return)
    assert api.user_default(win.ft) == "old.desktop"
    win.hidden_apps.trigger()
    assert win.results.selected().app.id == "hidden.desktop"
    assert win.reset_action.isVisible()
    win.reset_action.trigger()
    assert not win.reset_action.isVisible()
    assert api.user_default(win.ft) is None
    win.undo_btn.click()
    assert api.user_default(win.ft) == "old.desktop"
    press(win.search, Qt.Key.Key_Escape)
    assert not win.isVisible()


def test_browse_types_and_links(picker):
    win = picker(None)
    assert win.ft is None
    for query, mime in [
        ("web brwsr", "x-scheme-handler/https"),
        ("mail", "x-scheme-handler/mailto"),
        ("mrkdwn", "text/markdown"),
        (".txt", "text/plain"),
        ("application/pdf", "application/pdf"),
    ]:
        win.search.setText(query)
        press(win.search, Qt.Key.Key_Return)
        assert win.ft.mime == mime
        assert win.search.hasFocus() and not win.search.text()
        assert win.back.isVisible() and win.open_btn.isHidden()
        win.back.click()
        assert win.search.text() == query


def test_ambiguous_file_keeps_path(picker, xdg_env, monkeypatch):
    from dataclasses import replace

    path = str(xdg_env.root / "notes.example")
    ft = replace(api.resolve("txt"), path=path, alternatives=("application/pdf",))
    monkeypatch.setattr(api, "resolve", lambda _: ft)
    win = picker(path)
    assert win.types.count() == 2
    win.types.activated.emit(1)
    assert win.ft.mime == "application/pdf"
    assert win.ft.path == path and win.ft.extension == ft.extension


def test_failed_edit_keeps_picker_open(picker, monkeypatch):
    def fail(*args):
        raise OSError("Disk full")

    win = picker()
    monkeypatch.setattr(api, "set_default", fail)
    win.set_btn.click()
    assert "Disk full" in win.message.text()
    assert not win.finish.isActive()


def test_launch_error_after_setting_default(picker, xdg_env, monkeypatch):
    def fail(*args):
        raise OSError("Cannot start app")

    path = xdg_env.root / "notes.txt"
    path.touch()
    monkeypatch.setattr(api, "launch", fail)
    win = picker(str(path))
    win.search.setText("pen")
    win.open_btn.click()
    assert api.user_default(win.ft) == "pen.desktop"
    assert "Cannot start app" in win.message.text()
    assert not win.finish.isActive()
