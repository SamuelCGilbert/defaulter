"""GUI entry point.

PLACEHOLDER: a plain, working window so the app is usable end to end. The
real interface is designed separately (see agent-notes/gui-handoff.md); it
must keep `run(target: str | None) -> int` as the entry point and talk to the
system only through `defaulter.api`.
"""

from __future__ import annotations

import sys


def run(target: str | None = None) -> int:
    try:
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
    win = MainWindow(target)
    win.show()
    return app.exec()
