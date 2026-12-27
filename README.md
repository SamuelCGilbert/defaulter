# <img src="src/defaulter/data/io.github.samuelcgilbert.Defaulter.svg" width="36" alt=""> Defaulter

**Choose which app opens each type of file on Linux, from a right-click.**

Right-click any file in Dolphin, GNOME Files or Nemo, pick **Choose Default App…**, choose an app, and from then on every file of that type opens with it. Defaulter also sets link handlers such as your default browser or mail client.

It writes the standard XDG `mimeapps.list`, so the choice applies everywhere: KDE Plasma, GNOME, `xdg-open`, Flatpak portals and every toolkit.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshot-dark.png">
  <img src="docs/screenshot.png" width="500" alt="Defaulter showing Okular as the current PDF viewer and recommended apps, including Flatpak and Snap choices">
</picture>

## Using the picker

Start typing an app name, use **↑** and **↓** to move through matches, then press **Enter** to set the default. **Ctrl+Enter** also opens the file. **Esc** closes the picker.

Open Defaulter from the app menu to search for a type such as `.md`, `markdown`, or `text/markdown`, or a link handler such as `web browser` or `mail`. Press **Enter** to choose the type, then search for an app. HTTP and HTTPS are separate entries. **Alt+Left** returns to the type list.

The top-right menu lets you show hidden apps and reset a personal default. **Undo** (**Ctrl+Alt+Z**) restores the most recent backup, even after you reopen Defaulter.

## Why

Linux desktops do let you change default apps, but the setting is buried. KDE's is in *System Settings → Applications → File Associations*, where you search for a MIME type by name. GNOME only offers it for a handful of categories. Defaulter starts from the file you have in front of you:

- **Detects the type the way your file manager does.** It uses the shared-mime-info database, so `.mkv` gives *Matroska video (`video/x-matroska`)*. It warns when an extension is ambiguous (`.ts` can mean a Qt translation file or MPEG transport stream).
- **Ranks apps by how well they fit:**
  - **Current default**
  - **Recommended:** declares this exact type
  - **Also works:** handles a parent type such as `text/plain`, or a wildcard such as `video/*`
  - **Other applications**
- **Fuzzy search** over app names, generic names, desktop IDs and keywords.
- **Safe edits.** Only the lines for the type you change are touched. Comments, ordering and symlinked dotfiles are kept, the file is replaced atomically, and a timestamped backup is taken every time, so **Undo** always works.
- **Correct by the spec.** It honours desktop-file precedence, `Hidden`, `NoDisplay`, `OnlyShowIn`/`NotShowIn`, `TryExec`, KDE's `InitialPreference`, aliases, removed associations and desktop-specific files such as `kde-mimeapps.list`. Its answers are checked against GLib's `gio mime`.
- **Flatpak and Snap apps** are included.

## Install

Defaulter needs Python 3.10+ and Qt for Python (PySide6). The distro package is best, because it follows your system theme:

```sh
# Debian, Ubuntu, KDE neon
sudo apt install python3-pyside6.qtwidgets pipx
pipx install --system-site-packages git+https://github.com/SamuelCGilbert/defaulter
defaulter integrate        # add the right-click entries and an app-menu launcher
```

On **KDE neon** (or any rolling Qt), fully update the system first (`sudo apt full-upgrade`). Installing the PySide6 package on its own can upgrade only part of Qt and stop Dolphin and KWin from starting.

If your distro has no PySide6 package, use the PyPI wheels instead: `pipx install "defaulter[qt] @ git+https://github.com/SamuelCGilbert/defaulter"`.

`defaulter integrate --status` shows what is installed, and `defaulter integrate --remove` takes it all out again.

## Command line

Every action in the window can also be scripted. A TARGET is a file path, an extension (`mkv`, `.mkv`), a MIME type (`video/x-matroska`) or a URL (`https://…` selects the browser).

```sh
defaulter ~/Videos/clip.mkv          # open the window for this file's type
defaulter get mkv                     # Matroska video (video/x-matroska) → opens with: VLC
defaulter info .md                    # the type, plus every app grouped by fit
defaulter set mkv mpv                 # by app name or desktop ID (mpv.desktop)
defaulter set https://x org.mozilla.firefox.desktop   # default browser
defaulter reset mkv                   # drop your choice; the system default applies
defaulter undo                        # restore mimeapps.list from before the last change
defaulter apps --json                 # installed apps, for scripts
```

Backups are kept in `~/.local/state/defaulter/backups/` (the newest 30).

## How it works

| Piece | What it does |
|---|---|
| `filetypes.py` | Finds the MIME type with Qt's `QMimeDatabase` (the same shared-mime-info data as Dolphin and `xdg-mime`). It goes by the extension first, like file managers do, and reads the file's content only when the extension is unknown. |
| `apps.py` | Reads `.desktop` files from `$XDG_DATA_HOME` and `$XDG_DATA_DIRS` (plus the Flatpak export folders), and works out desktop IDs and precedence following the Desktop Entry spec. |
| `mimeapps.py` | Reads every `mimeapps.list` in spec order, and edits the user's one line by line. A new default goes first in `[Default Applications]` and `[Added Associations]` (the same as KDE's own settings) and is taken out of `[Removed Associations]`. |
| `api.py` | The interface the window and the CLI share. |

## Development

```sh
uv venv --system-site-packages && uv pip install -e . pytest ruff
.venv/bin/pytest && .venv/bin/ruff check src tests
```

The tests run in a throwaway XDG home and never touch your real settings.

## License

[GPL-3.0-or-later](LICENSE) © Samuel C. Gilbert
