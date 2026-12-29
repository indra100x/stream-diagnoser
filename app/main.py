#!/usr/bin/env python3
"""Desktop entry point for Stream Diagnoser (Windows and Linux)."""
from __future__ import annotations

import argparse
import sys

VERSION = "0.1.0"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="stream-diagnoser",
        description=(
            "Open the Stream Diagnoser desktop UI. The UI requires PySide6. "
            "For headless diagnosis use scripts/diagnose.py, comparison use scripts/compare.py, "
            "and Learning Mode use scripts/learning_info.py."
        ),
    )
    parser.add_argument("capture", nargs="?", help="Optional saved capture to prefill in the dashboard")
    parser.add_argument("--version", action="store_true", help="Print the application version")
    return parser


def run(argv: list[str] | None = None) -> int:
    raw_args = list(sys.argv if argv is None else argv)
    parsed = _parser().parse_args(raw_args[1:])
    if parsed.version:
        print(VERSION)
        return 0
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError as exc:
        print(
            "Stream Diagnoser desktop UI requires PySide6. Install it with: "
            "pip install 'stream-diagnoser[gui]'. "
            f"Import error: {exc}",
            file=sys.stderr,
        )
        return 1
    from app.application import ApplicationController
    from ui.icons import app_icon
    from ui.windows.main_window import MainWindow

    application = QApplication(raw_args[:1])
    application.setApplicationName("Stream Diagnoser")
    application.setWindowIcon(app_icon())
    application.setOrganizationName("Stream Diagnoser")
    controller = ApplicationController()
    window = MainWindow(controller, initial_source=parsed.capture)
    window.show()
    return application.exec()


def main() -> int:
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
