"""Qt Widgets entry point. Keep Qt optional for CLI-only installations."""

from __future__ import annotations

import sys
from pathlib import Path


def run(target: str | None = None) -> int:
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QIcon
        from PySide6.QtWidgets import QApplication
    except ImportError:
        sys.stderr.write(
            "defaulter: the window needs Qt for Python (PySide6) with QtWidgets.\n"
            "  Debian/Ubuntu/KDE neon: sudo apt install python3-pyside6.qtwidgets\n"
            "  Fedora: sudo dnf install python3-pyside6\n"
            "  Any distro: pipx install 'defaulter[qt]'\n"
        )
        return 2
    from ..meta import APP_ID, APP_NAME, VERSION
    from .window import MainWindow

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(VERSION)
    app.setDesktopFileName(APP_ID)
    app.setWindowIcon(QIcon(str(Path(__file__).parents[1] / "data" / f"{APP_ID}.svg")))
    win = MainWindow(target)
    win.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    win.show()
    return app.exec()
