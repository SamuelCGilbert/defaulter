"""Install the right-click entries and the app-menu launcher."""

from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from . import xdg
from .meta import APP_ID, APP_NAME

MENU_LABEL = "Choose Default App…"
ICON = APP_ID  # installed by `defaulter integrate`; themes may also ship one
FALLBACK_ICON = "preferences-desktop-default-applications"


def _quote(arg: str) -> str:
    """Quote an argument for a desktop-entry Exec line."""
    if arg and not any(c in arg for c in ' \t\n"\'\\><~|&;$*?#()`'):
        return arg
    escaped = arg.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$")
    return f'"{escaped}"'


def command() -> list[str]:
    """How to start Defaulter. Absolute, because file managers are often
    started with a bare PATH that lacks ~/.local/bin."""
    exe = shutil.which("defaulter")
    if exe and Path(exe).resolve().parent == Path(sys.executable).resolve().parent:
        return [exe]
    return [sys.executable, "-m", "defaulter"]


def exec_line(*extra: str) -> str:
    # Exec lines double their backslashes once more as key-file escapes.
    return " ".join(_quote(a) for a in [*command(), *extra]).replace("\\", "\\\\")


def _icon_name() -> str:
    return ICON if _icon_path().exists() else FALLBACK_ICON


def _icon_path() -> Path:
    return xdg.data_home() / "icons" / "hicolor" / "scalable" / "apps" / f"{APP_ID}.svg"


@dataclass(frozen=True)
class Target:
    key: str
    label: str
    path: Path
    available: bool


def targets() -> list[Target]:
    dh = xdg.data_home()
    return [
        Target("menu", "App menu launcher", dh / "applications" / f"{APP_ID}.desktop", True),
        Target("dolphin", "Dolphin (KDE)", dh / "kio" / "servicemenus" / f"{APP_ID}.desktop", bool(shutil.which("dolphin"))),
        Target("nautilus", "Files (GNOME)", dh / "nautilus" / "scripts" / MENU_LABEL.rstrip("…"), bool(shutil.which("nautilus"))),
        Target("nemo", "Nemo (Cinnamon)", dh / "nemo" / "actions" / "defaulter.nemo_action", bool(shutil.which("nemo"))),
    ]


def _content(key: str) -> tuple[str, int]:
    icon = _icon_name()
    if key == "menu":
        return (
            ("[Desktop Entry]\n"
            "Type=Application\n"
            f"Name={APP_NAME}\n"
            "GenericName=Default Applications\n"
            "Comment=Choose which app opens each type of file\n"
            f"Exec={exec_line('gui')} %f\n"
            f"Icon={icon}\n"
            "Terminal=false\n"
            "Categories=Settings;DesktopSettings;Qt;\n"
            "Keywords=open with;default;association;mime;file type;extension;\n"
            "StartupNotify=true\n"
            f"StartupWMClass={APP_ID}\n"),
            0o644,
        )
    if key == "dolphin":
        return (
            ("[Desktop Entry]\n"
            "Type=Service\n"
            "MimeType=all/allfiles;\n"
            "Actions=chooseDefault;\n"
            "X-KDE-Priority=TopLevel\n"
            "\n"
            "[Desktop Action chooseDefault]\n"
            f"Name={MENU_LABEL}\n"
            f"Icon={icon}\n"
            f"Exec={exec_line('gui')} %f\n"),
            0o755,  # KF6 ignores user service menus that are not executable
        )
    if key == "nautilus":
        cmd = " ".join(_sh_quote(a) for a in command())
        return (
            ("#!/bin/sh\n"
            f"# {APP_NAME}: installed by `defaulter integrate`\n"
            'first=$(printf "%s\\n" "$NAUTILUS_SCRIPT_SELECTED_FILE_PATHS" | head -n1)\n'
            f'exec {cmd} gui "${{first:-$1}}"\n'),
            0o755,
        )
    if key == "nemo":
        return (
            ("[Nemo Action]\n"
            f"Name={MENU_LABEL}\n"
            "Comment=Choose which app opens this type of file\n"
            f"Exec={exec_line('gui')} %F\n"
            f"Icon-Name={icon}\n"
            "Selection=s\n"
            "Extensions=nodirs;\n"),
            0o644,
        )
    raise KeyError(key)


def _sh_quote(a: str) -> str:
    return "'" + a.replace("'", "'\\''") + "'"


def install(keys: list[str] | None = None) -> list[Path]:
    """Install the given targets (default: every available one)."""
    _install_icon()
    done = []
    for t in targets():
        if (keys is None and not t.available) or (keys is not None and t.key not in keys):
            continue
        text, mode = _content(t.key)
        t.path.parent.mkdir(parents=True, exist_ok=True)
        t.path.write_text(text, encoding="utf-8")
        os.chmod(t.path, mode)
        done.append(t.path)
    return done


def remove(keys: list[str] | None = None) -> list[Path]:
    gone = []
    for t in targets():
        if keys is not None and t.key not in keys:
            continue
        if t.path.exists():
            t.path.unlink()
            gone.append(t.path)
    if keys is None and _icon_path().exists():
        _icon_path().unlink()
        gone.append(_icon_path())
    return gone


def _install_icon() -> None:
    src = Path(__file__).parent / "data" / f"{APP_ID}.svg"
    if src.exists():
        dest = _icon_path()
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)


def status() -> list[tuple[Target, bool]]:
    return [(t, t.path.exists()) for t in targets()]
