"""Command line: `defaulter [FILE]` opens the window; subcommands script it."""

from __future__ import annotations

import argparse
import json
import sys

from .meta import APP_NAME, VERSION

SUBCOMMANDS = {"gui", "get", "set", "reset", "apps", "undo", "integrate", "info"}


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="defaulter",
        description=f"{APP_NAME}: choose which app opens each type of file (XDG mimeapps.list).",
        epilog="TARGET is a file path, an extension (mkv, .mkv) or a MIME type (video/x-matroska).",
    )
    p.add_argument("--version", action="version", version=f"{APP_NAME} {VERSION}")
    sub = p.add_subparsers(dest="cmd", metavar="COMMAND")

    g = sub.add_parser("gui", help="open the window (default)")
    g.add_argument("target", nargs="?", help="file, extension or MIME type to start with")

    s = sub.add_parser("get", help="show the current default app")
    s.add_argument("target")
    s.add_argument("--json", action="store_true")

    s = sub.add_parser("info", help="show the file type and every app, grouped by fit")
    s.add_argument("target")
    s.add_argument("--all", action="store_true", help="include hidden (NoDisplay) apps")
    s.add_argument("--json", action="store_true")

    s = sub.add_parser("apps", help="list installed apps (ID and name)")
    s.add_argument("--json", action="store_true")

    s = sub.add_parser("set", help="set the default app")
    s.add_argument("target")
    s.add_argument("app", help="desktop file ID, e.g. org.kde.kate.desktop (the .desktop suffix is optional)")

    s = sub.add_parser("reset", help="remove your own default so the system default applies")
    s.add_argument("target")

    sub.add_parser("undo", help="restore mimeapps.list from before the last change")

    s = sub.add_parser("integrate", help="add the right-click entry to your file manager and the app menu")
    s.add_argument("--remove", action="store_true", help="remove what integrate installed")
    s.add_argument("--status", action="store_true", help="show what is installed")
    s.add_argument("--only", help="comma-separated: menu,dolphin,nautilus,nemo")
    return p


def _app_dict(app) -> dict:
    return {
        "id": app.id,
        "name": app.name,
        "generic_name": app.generic_name,
        "comment": app.comment,
        "icon": app.icon,
        "path": str(app.path),
        "source": app.source,
        "no_display": app.no_display,
    }


def _ft_dict(ft) -> dict:
    return {
        "mime": ft.mime,
        "comment": ft.comment,
        "icon": ft.icon_name,
        "patterns": list(ft.patterns),
        "aliases": list(ft.aliases),
        "ancestors": list(ft.ancestors),
        "extension": ft.extension,
        "path": ft.path,
        "alternatives": list(ft.alternatives),
    }


def _resolve(target: str):
    from . import api

    try:
        return api.resolve(target)
    except ValueError as e:
        sys.exit(f"defaulter: {e}")


def _find_app(app_id: str):
    from . import api

    apps = api.all_apps()
    for cand in (app_id, f"{app_id}.desktop"):
        if cand in apps:
            return apps[cand]
    lowered = app_id.casefold()
    by_name = [a for a in apps.values() if a.name.casefold() == lowered]
    if len(by_name) == 1:
        return by_name[0]
    sys.exit(f"defaulter: no installed app with ID or name {app_id!r} (see `defaulter apps`)")


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # `defaulter FILE` is shorthand for `defaulter gui FILE`.
    if not argv or (argv[0] not in SUBCOMMANDS and not argv[0].startswith("-")):
        argv = ["gui", *argv]
    args = _parser().parse_args(argv)

    if args.cmd == "gui":
        from .gui import run

        return run(args.target)

    from . import api

    if args.cmd == "get":
        ft = _resolve(args.target)
        app = api.current_default(ft)
        if args.json:
            print(json.dumps({"type": _ft_dict(ft), "default": _app_dict(app) if app else None, "user_default": api.user_default(ft)}, indent=2))
        else:
            print(f"{ft.comment} ({ft.mime})")
            print(f"  opens with: {app.name} [{app.id}]" if app else "  opens with: nothing set")
        return 0

    if args.cmd == "info":
        ft = _resolve(args.target)
        choices = api.choices_for(ft, include_hidden=args.all)
        if args.json:
            print(json.dumps({"type": _ft_dict(ft), "choices": [{**_app_dict(c.app), "group": c.group.name.lower(), "reason": c.reason} for c in choices]}, indent=2))
            return 0
        print(f"{ft.comment} ({ft.mime})")
        if ft.patterns:
            print(f"  patterns: {' '.join(ft.patterns)}")
        if ft.alternatives:
            print(f"  .{ft.extension} can also mean: {', '.join(ft.alternatives)}")
        group = None
        for c in choices:
            if c.group != group:
                group = c.group
                print(f"\n{group.label}:")
            extra = f"  ({c.reason})" if c.reason and c.group != api.Group.DEFAULT else ""
            print(f"  {c.app.name:<34} {c.app.id}{extra}")
        return 0

    if args.cmd == "apps":
        apps = sorted(api.all_apps().values(), key=lambda a: a.name.casefold())
        if args.json:
            print(json.dumps([_app_dict(a) for a in apps], indent=2))
        else:
            for a in apps:
                print(f"{a.name:<38} {a.id}")
        return 0

    if args.cmd == "set":
        ft = _resolve(args.target)
        app = _find_app(args.app)
        change = api.set_default(ft, app.id)
        print(f"{ft.comment} ({ft.mime}) now opens with {app.name}.")
        for f in change.files:
            print(f"  updated {f}")
        return 0

    if args.cmd == "reset":
        ft = _resolve(args.target)
        change = api.reset_default(ft)
        if not change.files:
            print(f"You had no default of your own for {ft.mime}; nothing to reset.")
        else:
            app = api.current_default(ft)
            print(f"Reset {ft.mime}. It now opens with {app.name if app else 'nothing'}.")
        return 0

    if args.cmd == "undo":
        restored = api.undo()
        print(f"Restored {restored}." if restored else "Nothing to undo.")
        return 0 if restored else 1

    if args.cmd == "integrate":
        from . import integration

        keys = [k.strip() for k in args.only.split(",")] if args.only else None
        if args.status:
            for t, installed in integration.status():
                state = "installed" if installed else ("not installed" if t.available else "not available")
                print(f"  {t.label:<22} {state:<14} {t.path}")
            return 0
        paths = integration.remove(keys) if args.remove else integration.install(keys)
        verb = "Removed" if args.remove else "Installed"
        for p in paths:
            print(f"{verb} {p}")
        if not paths:
            print("Nothing to do.")
        return 0

    _parser().print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
