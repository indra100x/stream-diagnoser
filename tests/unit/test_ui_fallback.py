from __future__ import annotations

import importlib
import subprocess
import sys

import pytest

from core.learning import explain_code
from ui.qt_compat import QT_AVAILABLE
from ui.windows.lesson_window import format_explanation_html


def test_ui_modules_import_without_qt_and_fail_clearly_when_instantiated():
    modules = (
        "ui.theme",
        "ui.workers",
        "ui.widgets.metric_card",
        "ui.widgets.stream_input",
        "ui.widgets.analysis_progress",
        "ui.widgets.capture_role_selector",
        "ui.widgets.event_table",
        "ui.widgets.timeline",
        "ui.widgets.charts",
        "ui.windows.dashboard",
        "ui.windows.analysis_window",
        "ui.windows.comparison_window",
        "ui.windows.learning_center",
        "ui.windows.lesson_window",
        "ui.windows.settings_window",
        "ui.windows.history_window",
        "ui.windows.main_window",
    )
    for name in modules:
        module = importlib.import_module(name)
        assert module is not None
    if QT_AVAILABLE:
        pytest.skip("PySide6 is installed in this environment")
    from ui.theme import STYLESHEET
    from ui.windows.main_window import MainWindow

    assert "QMainWindow" in STYLESHEET
    with pytest.raises(ImportError, match="PySide6"):
        MainWindow(object())


def test_format_explanation_html_is_escaped_and_shows_uncertainty():
    explanation = explain_code("TS_CONTINUITY_GAP")
    rendered = format_explanation_html(explanation)
    assert explanation.title.replace("<", "&lt;") in rendered or "html" in rendered.lower()
    assert "Alternatives still possible" in rendered
    assert "Additional tests" in rendered
    assert "<script" not in rendered.lower()


def test_app_main_cli_fallback_when_qt_missing():
    root = __import__("pathlib").Path(__file__).resolve().parents[2]
    version = subprocess.run(
        [sys.executable, "-m", "app.main", "--version"],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert version.returncode == 0
    assert version.stdout.strip()

    help_result = subprocess.run(
        [sys.executable, "-m", "app.main", "--help"],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert help_result.returncode == 0
    assert "scripts/diagnose.py" in help_result.stdout

    if not QT_AVAILABLE:
        gui = subprocess.run(
            [sys.executable, "-m", "app.main"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert gui.returncode == 1
        assert "PySide6" in gui.stderr
