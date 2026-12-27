import textwrap
from pathlib import Path

import pytest

from defaulter import filetypes, xdg

# Qt reads the MIME database location once; load it from the real system
# before any test points XDG_DATA_DIRS at a temporary folder.
filetypes.db().mimeTypeForName("text/plain")


@pytest.fixture
def xdg_env(tmp_path, monkeypatch):
    """An isolated XDG layout: home, config, state, one user and one system data dir."""
    home = tmp_path / "home"
    cfg = home / ".config"
    data = home / ".local" / "share"
    state = home / ".local" / "state"
    sysdata = tmp_path / "usr" / "share"
    for d in (cfg, data / "applications", state, sysdata / "applications"):
        d.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(cfg))
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    monkeypatch.setenv("XDG_STATE_HOME", str(state))
    monkeypatch.setenv("XDG_CONFIG_DIRS", str(tmp_path / "etc" / "xdg"))
    monkeypatch.setenv("XDG_DATA_DIRS", str(sysdata))
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    for var in ("LC_ALL", "LC_MESSAGES"):
        monkeypatch.delenv(var, raising=False)

    monkeypatch.setattr(xdg, "FALLBACK_DATA_DIRS", [])

    from defaulter import api

    monkeypatch.setattr(api, "_cache", None)
    monkeypatch.setattr(api, "refresh_caches", lambda: None)

    class Env:
        root = tmp_path
        config = cfg
        user_apps = data / "applications"
        sys_apps = sysdata / "applications"
        state_dir = state

        @staticmethod
        def app(where: Path, file_id: str, body: str) -> Path:
            p = where / file_id
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("[Desktop Entry]\nType=Application\n" + textwrap.dedent(body).strip() + "\n")
            return p

        @staticmethod
        def mimeapps(text: str, name: str = "mimeapps.list") -> Path:
            p = cfg / name
            p.write_text(textwrap.dedent(text).lstrip())
            return p

    return Env
