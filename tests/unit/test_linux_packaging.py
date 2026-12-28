from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from app.bootstrap import default_data_dir, default_database_path, default_settings_path
from ui.qt_compat import QT_AVAILABLE

ROOT = Path(__file__).resolve().parents[2]
LINUX = ROOT / "packaging" / "linux"


def _parse_desktop(path: Path) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            fields[key.strip()] = value.strip()
    return fields


def test_linux_desktop_entry_and_icon_assets():
    entry = _parse_desktop(LINUX / "stream-diagnoser.desktop")
    assert entry["Type"] == "Application"
    assert entry["Exec"] == "stream-diagnoser %F"
    assert entry["TryExec"] == "stream-diagnoser"
    assert entry["Icon"] == "stream-diagnoser"
    assert entry["Terminal"] == "false"
    assert "AudioVideo" in entry["Categories"].split(";")
    assert "video/mp2t" in entry["MimeType"].split(";")
    icon = (LINUX / "stream-diagnoser.svg").read_text(encoding="utf-8")
    assert icon.startswith("<svg")
    assert "viewBox" in icon


def test_linux_build_and_install_scripts_are_valid_shell():
    for script in ("build_linux.sh", "install-desktop.sh"):
        path = LINUX / script
        assert path.stat().st_mode & 0o111
        result = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, result.stderr
        help_result = subprocess.run([str(path), "--help"], capture_output=True, text=True, timeout=30)
        assert help_result.returncode == 0
        assert "Usage:" in help_result.stdout
    build = (LINUX / "build_linux.sh").read_text(encoding="utf-8")
    assert "--appimage" in build
    assert "--bundle-ffmpeg" in build
    assert "TryExec=StreamDiagnoser" in build
    assert "AppRun" in build


def test_linux_desktop_installer_round_trip_with_isolated_xdg_home(tmp_path):
    if shutil.which("bash") is None:
        pytest.skip("bash unavailable")
    data_home = tmp_path / "xdg-data"
    env = dict(os.environ)
    env["XDG_DATA_HOME"] = str(data_home)
    env["STREAM_DIAGNOSER_EXEC"] = sys.executable
    install = subprocess.run(
        [str(LINUX / "install-desktop.sh")],
        capture_output=True,
        text=True,
        timeout=30,
        env=env,
    )
    assert install.returncode == 0, install.stderr
    desktop_file = data_home / "applications" / "stream-diagnoser.desktop"
    icon_file = data_home / "icons" / "hicolor" / "scalable" / "apps" / "stream-diagnoser.svg"
    assert desktop_file.is_file()
    assert icon_file.is_file()
    fields = _parse_desktop(desktop_file)
    assert fields["Exec"] == f"{sys.executable} %F"
    assert fields["TryExec"] == sys.executable

    uninstall = subprocess.run(
        [str(LINUX / "install-desktop.sh"), "--uninstall"],
        capture_output=True,
        text=True,
        timeout=30,
        env=env,
    )
    assert uninstall.returncode == 0, uninstall.stderr
    assert not desktop_file.exists()
    assert not icon_file.exists()


def test_linux_default_data_locations_respect_xdg(monkeypatch, tmp_path):
    monkeypatch.delenv("STREAM_DIAGNOSER_HOME", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    expected = tmp_path / "xdg" / "stream-diagnoser"
    assert default_data_dir() == expected
    assert default_database_path() == expected / "history.sqlite3"
    assert default_settings_path() == expected / "settings.json"

    override = tmp_path / "override"
    monkeypatch.setenv("STREAM_DIAGNOSER_HOME", str(override))
    assert default_data_dir() == override


def test_app_main_accepts_linux_capture_argument_without_qt(tmp_path):
    if QT_AVAILABLE:
        pytest.skip("would open the GUI in this environment")
    result = subprocess.run(
        [sys.executable, "-m", "app.main", str(tmp_path / "capture.ts")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 1
    assert "PySide6" in result.stderr
    assert "unrecognized arguments" not in result.stderr
