import os

import pytest

from defaulter import api, apps, mimeapps
from defaulter.desktop_entry import KeyFile, locale_candidates, split_list
from defaulter.fuzzy import match

# --- desktop entries ---------------------------------------------------------


def test_split_list_escapes():
    assert split_list(r"a;b\;c;;d;") == ["a", "b;c", "d"]


def test_locale_candidates():
    assert locale_candidates("sr_YU.UTF-8@Latn") == ["sr_YU@Latn", "sr_YU", "sr@Latn", "sr"]
    assert locale_candidates("C") == []


def test_localized_name():
    kf = KeyFile.parse("[Desktop Entry]\nName=Files\nName[de]=Dateien\nName[de_AT]=Dateien AT\n")
    assert kf.get_localized("Desktop Entry", "Name", ["de_DE", "de"]) == "Dateien"
    assert kf.get_localized("Desktop Entry", "Name", ["de_AT", "de"]) == "Dateien AT"
    assert kf.get_localized("Desktop Entry", "Name", []) == "Files"


def test_desktop_ids_and_precedence(xdg_env):
    xdg_env.app(xdg_env.sys_apps, "kde/foo.desktop", "Name=Foo system\nExec=foo")
    xdg_env.app(xdg_env.user_apps, "kde-foo.desktop", "Name=Foo user\nExec=foo")
    found = apps.load_apps()
    assert found["kde-foo.desktop"].name == "Foo user"


def test_hidden_entry_removes_app(xdg_env):
    xdg_env.app(xdg_env.sys_apps, "bar.desktop", "Name=Bar\nExec=bar")
    xdg_env.app(xdg_env.user_apps, "bar.desktop", "Name=Bar\nExec=bar\nHidden=true")
    assert "bar.desktop" not in apps.load_apps()


def test_filters(xdg_env):
    xdg_env.app(xdg_env.sys_apps, "gnome-only.desktop", "Name=G\nExec=g\nOnlyShowIn=GNOME;")
    xdg_env.app(xdg_env.sys_apps, "missing.desktop", "Name=M\nExec=m\nTryExec=/nonexistent/binary")
    xdg_env.app(xdg_env.sys_apps, "link.desktop", "Type=Link\nName=L\nURL=https://x")
    xdg_env.app(xdg_env.sys_apps, "ok.desktop", "Name=OK\nExec=ok %U")
    assert set(apps.load_apps()) == {"ok.desktop"}


def test_expand_exec(xdg_env):
    p = xdg_env.app(xdg_env.sys_apps, "e.desktop", 'Name=E\nExec=e --title "%c" %F --flag=%%x')
    app = apps.parse_app("e.desktop", p)
    assert apps.expand_exec(app, ["/a b", "/c"]) == ["e", "--title", "E", "/a b", "/c", "--flag=%x"]
    p2 = xdg_env.app(xdg_env.sys_apps, "n.desktop", "Name=N\nExec=n")
    assert apps.expand_exec(apps.parse_app("n.desktop", p2), ["/f"]) == ["n", "/f"]


# --- mimeapps.list editing ------------------------------------------------------


ORIGINAL = """\
# my comment stays
[Added Associations]
text/plain=org.kde.kate.desktop;

[Default Applications]
text/html=firefox.desktop;
image/png=gwenview.desktop;

[Removed Associations]
text/markdown=mpv.desktop;other.desktop;
"""


def test_set_preserves_everything_else(xdg_env):
    path = xdg_env.mimeapps(ORIGINAL)
    mimeapps.set_default("text/markdown", "mpv.desktop")
    text = path.read_text()
    assert text.startswith("# my comment stays\n")
    f = mimeapps.MimeAppsFile.load(path)
    assert f.get(mimeapps.DEFAULTS, "text/markdown") == ["mpv.desktop"]
    assert f.get(mimeapps.ADDED, "text/markdown") == ["mpv.desktop"]
    assert f.get(mimeapps.REMOVED, "text/markdown") == ["other.desktop"]
    # untouched keys
    assert f.get(mimeapps.DEFAULTS, "text/html") == ["firefox.desktop"]
    assert f.get(mimeapps.ADDED, "text/plain") == ["org.kde.kate.desktop"]
    # the new default sits inside its section, not at the end of the file
    lines = text.splitlines()
    assert lines.index("text/markdown=mpv.desktop;") < lines.index("[Removed Associations]")


def test_set_replaces_existing_and_moves_added_to_front(xdg_env):
    path = xdg_env.mimeapps(ORIGINAL)
    mimeapps.set_default("text/plain", "gedit.desktop")
    f = mimeapps.MimeAppsFile.load(path)
    assert f.get(mimeapps.ADDED, "text/plain") == ["gedit.desktop", "org.kde.kate.desktop"]
    mimeapps.set_default("text/plain", "org.kde.kate.desktop")
    f = mimeapps.MimeAppsFile.load(path)
    assert f.get(mimeapps.ADDED, "text/plain") == ["org.kde.kate.desktop", "gedit.desktop"]
    assert f.get(mimeapps.DEFAULTS, "text/plain") == ["org.kde.kate.desktop"]


def test_set_creates_missing_file(xdg_env):
    mimeapps.set_default("video/mp4", "mpv.desktop")
    f = mimeapps.MimeAppsFile.load(xdg_env.config / "mimeapps.list")
    assert f.get(mimeapps.DEFAULTS, "video/mp4") == ["mpv.desktop"]


def test_desktop_specific_file_is_updated(xdg_env):
    xdg_env.mimeapps(ORIGINAL)
    kde = xdg_env.mimeapps("[Default Applications]\ntext/html=old.desktop;\n", "kde-mimeapps.list")
    change = mimeapps.set_default("text/html", "new.desktop")
    assert kde in change.files
    assert mimeapps.MimeAppsFile.load(kde).get(mimeapps.DEFAULTS, "text/html") == ["new.desktop"]


def test_symlinked_file_stays_a_symlink(xdg_env):
    real = xdg_env.root / "dotfiles" / "mimeapps.list"
    real.parent.mkdir()
    real.write_text(ORIGINAL)
    link = xdg_env.config / "mimeapps.list"
    link.symlink_to(real)
    mimeapps.set_default("video/mp4", "mpv.desktop")
    assert link.is_symlink()
    assert "video/mp4=mpv.desktop;" in real.read_text()


def test_backup_and_undo(xdg_env):
    path = xdg_env.mimeapps(ORIGINAL)
    change = mimeapps.set_default("text/html", "chromium.desktop")
    assert change.backups and change.backups[0].read_text() == ORIGINAL
    assert mimeapps.undo_last() == path
    assert path.read_text() == ORIGINAL
    assert mimeapps.undo_last() is None


def test_undo_of_newly_created_file_empties_it(xdg_env):
    mimeapps.set_default("video/mp4", "mpv.desktop")
    mimeapps.undo_last()
    assert (xdg_env.config / "mimeapps.list").read_text() == ""


def test_reset(xdg_env):
    path = xdg_env.mimeapps(ORIGINAL)
    mimeapps.reset_default("text/html")
    f = mimeapps.MimeAppsFile.load(path)
    assert f.get(mimeapps.DEFAULTS, "text/html") == []
    assert f.get(mimeapps.DEFAULTS, "image/png") == ["gwenview.desktop"]


def test_removed_at_higher_level_wins(xdg_env):
    sys_list = xdg_env.sys_apps / "mimeapps.list"
    sys_list.write_text("[Added Associations]\ntext/plain=a.desktop;b.desktop;\n")
    xdg_env.mimeapps("[Removed Associations]\ntext/plain=a.desktop;\n")
    assoc = mimeapps.associations_for(["text/plain"])
    assert assoc.added == ["b.desktop"]
    assert "a.desktop" in assoc.removed


# --- api ------------------------------------------------------------------------


def _setup_apps(xdg_env):
    xdg_env.app(xdg_env.sys_apps, "mkvplayer.desktop", "Name=MKV Player\nExec=mkvp %f\nMimeType=video/x-matroska;")
    xdg_env.app(xdg_env.sys_apps, "anyvideo.desktop", "Name=Any Video\nExec=av %f\nMimeType=video/*;")
    xdg_env.app(xdg_env.sys_apps, "editor.desktop", "Name=Editor\nExec=ed %f\nMimeType=text/plain;")
    xdg_env.app(xdg_env.sys_apps, "hidden.desktop", "Name=Hidden\nExec=h\nNoDisplay=true")
    xdg_env.app(xdg_env.sys_apps, "pref.desktop", "Name=Pref\nExec=p %f\nMimeType=video/x-matroska;\nInitialPreference=5")


def test_choices_grouping(xdg_env):
    _setup_apps(xdg_env)
    ft = api.resolve("mkv")
    assert ft.mime == "video/x-matroska"
    groups = {c.app.id: c.group for c in api.choices_for(ft)}
    assert groups["pref.desktop"] == api.Group.DEFAULT  # highest InitialPreference
    assert groups["mkvplayer.desktop"] == api.Group.RECOMMENDED
    assert groups["anyvideo.desktop"] == api.Group.COMPATIBLE
    assert groups["editor.desktop"] == api.Group.OTHER
    assert "hidden.desktop" not in groups
    assert "hidden.desktop" in {c.app.id for c in api.choices_for(ft, include_hidden=True)}


def test_set_default_roundtrip(xdg_env):
    _setup_apps(xdg_env)
    ft = api.resolve(".mkv")
    api.set_default(ft, "mkvplayer.desktop")
    assert api.current_default(ft).id == "mkvplayer.desktop"
    assert api.user_default(ft) == "mkvplayer.desktop"
    api.reset_default(ft)
    assert api.current_default(ft).id == "pref.desktop"
    with pytest.raises(KeyError):
        api.set_default(ft, "not-installed.desktop")


def test_parent_type_fallback(xdg_env):
    _setup_apps(xdg_env)
    ft = api.resolve("text/x-python")
    assert api.current_default(ft).id == "editor.desktop"


def test_resolve_forms(xdg_env, tmp_path):
    f = tmp_path / "Clip [2026].MKV"
    f.write_bytes(b"\x1a\x45\xdf\xa3")
    ft = api.resolve(str(f))
    assert ft.mime == "video/x-matroska" and ft.path == str(f)
    assert api.resolve("notes.md").mime == "text/markdown"
    assert api.resolve("https://example.com").mime == "x-scheme-handler/https"
    assert api.resolve("x-scheme-handler/mailto").comment.startswith("Email")
    assert api.resolve(str(tmp_path)).mime == "inode/directory"
    assert "video/mp2t" in (api.resolve("ts").names + list(api.resolve("ts").alternatives))
    with pytest.raises(ValueError):
        api.resolve("not/a-real-type")


# --- fuzzy ------------------------------------------------------------------------


def test_fuzzy():
    assert match("vlc", ["VLC media player"]) is not None
    assert match("lbof", ["LibreOffice Writer"]) is not None
    assert match("zzz", ["Kate"]) is None
    # word-start matches beat scattered ones
    assert match("ok", ["Okular"]) > match("ok", ["Brook"])
    # every term must match somewhere
    assert match("kate editor", ["Kate", "Advanced Text Editor"]) is not None
    assert match("kate zz", ["Kate", "Advanced Text Editor"]) is None


def test_cli_get_and_set(xdg_env, capsys):
    from defaulter.cli import main

    _setup_apps(xdg_env)
    assert main(["set", "mkv", "MKV Player"]) == 0
    assert "now opens with MKV Player" in capsys.readouterr().out
    assert main(["get", "mkv"]) == 0
    assert "mkvplayer.desktop" in capsys.readouterr().out
    assert main(["undo"]) == 0


def test_integration_install_and_remove(xdg_env, monkeypatch):
    from defaulter import integration

    monkeypatch.setattr(integration.shutil, "which", lambda name: f"/usr/bin/{name}")
    paths = integration.install()
    dolphin = xdg_env.user_apps.parent / "kio" / "servicemenus" / "io.github.samuelcgilbert.Defaulter.desktop"
    assert dolphin in paths and os.access(dolphin, os.X_OK)
    text = dolphin.read_text()
    assert "Exec=" in text and " gui %f" in text and "MimeType=all/allfiles;" in text
    assert integration.remove() and not dolphin.exists()


def test_available_types(xdg_env):
    xdg_env.app(xdg_env.sys_apps, "chat.desktop", "Name=Chat\nExec=chat\nMimeType=x-scheme-handler/chat;")
    types = {ft.mime: ft for ft in api.available_types()}
    assert "*.txt" in types["text/plain"].patterns
    assert api.from_extension("txt").mime == "text/plain"
    assert types["x-scheme-handler/https"] == api.resolve("https://example.org")
    assert types["x-scheme-handler/chat"] == api.resolve("chat://room")
