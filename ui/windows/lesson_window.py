from __future__ import annotations

import html
from typing import Any

from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT


def format_explanation_html(explanation: Any) -> str:
    """Render an EvidenceExplanation as escaped, self-contained HTML."""
    e = html.escape
    parts = [f"<h1>{e(explanation.title)}</h1>"]
    if explanation.simulated:
        parts.append(f"<p><b>{e(explanation.disclaimer or 'Simulated lab result')}</b></p>")
    parts.append(
        f"<p>Depth: {e(explanation.depth)} · Concepts: {e(', '.join(explanation.concept_ids) or 'none')} · "
        f"Lessons: {e(', '.join(explanation.lesson_ids) or 'none')}</p>"
    )
    parts.append(f"<p><b>What was measured:</b> {e(explanation.what_was_measured)}</p>")
    parts.append("<h2>Measured facts</h2><ul>" + "".join(f"<li>{e(item)}</li>" for item in explanation.measured_facts) + "</ul>")
    parts.append(
        "<h2>Calculated or inferred</h2><ul>"
        + "".join(f"<li>{e(item)}</li>" for item in explanation.calculated_or_inferred)
        + "</ul>"
    )
    parts.append(f"<p><b>Why it matters:</b> {e(explanation.why_it_matters)}</p>")
    parts.append(
        "<h2>Alternatives still possible</h2><ul>"
        + "".join(f"<li>{e(item)}</li>" for item in explanation.alternatives)
        + "</ul>"
    )
    parts.append(
        "<h2>Additional tests</h2><ul>"
        + "".join(f"<li>{e(item)}</li>" for item in explanation.additional_tests)
        + "</ul>"
    )
    if explanation.technical_terms:
        rows = "".join(
            f"<tr><td><b>{e(term.get('term', ''))}</b></td><td>{e(term.get('definition', ''))}</td></tr>"
            for term in explanation.technical_terms
        )
        parts.append(f"<h2>Technical terms</h2><table>{rows}</table>")
    if explanation.disclaimer:
        parts.append(f"<p><i>{e(explanation.disclaimer)}</i></p>")
    return "".join(parts)


if QT_AVAILABLE:
    from PySide6.QtWidgets import (
        QComboBox,
        QDialog,
        QHBoxLayout,
        QLabel,
        QPushButton,
        QTextBrowser,
        QVBoxLayout,
    )

    from core.learning import (
        EXPLANATION_DEPTHS,
        explain_code,
        explain_event,
        explain_finding,
        render_lesson_html,
    )

    class LessonWindow(QDialog):
        def __init__(self, parent: Any = None) -> None:
            super().__init__(parent)
            self.setWindowTitle("Stream Diagnoser Learning Mode")
            self.resize(860, 720)
            layout = QVBoxLayout(self)
            depth_row = QHBoxLayout()
            depth_row.addWidget(QLabel("Explanation depth"))
            self.depth_combo = QComboBox()
            for depth in EXPLANATION_DEPTHS:
                self.depth_combo.addItem(depth.replace("_", " ").title(), depth)
            depth_row.addWidget(self.depth_combo)
            depth_row.addStretch(1)
            layout.addLayout(depth_row)
            self.browser = QTextBrowser()
            layout.addWidget(self.browser)
            close_button = QPushButton("Close")
            close_button.clicked.connect(self.close)
            layout.addWidget(close_button)

        def depth(self) -> str:
            return str(self.depth_combo.currentData())

        def show_lesson(self, lesson_id: str) -> None:
            self.browser.setHtml(render_lesson_html(lesson_id))
            self.setWindowTitle("Learning Mode — lesson")

        def show_explanation(self, explanation: Any) -> None:
            self.browser.setHtml(format_explanation_html(explanation))
            self.setWindowTitle(f"Explanation — {explanation.title}")

        def show_finding(self, finding: dict[str, Any], events: list[dict[str, Any]], depth: str = "beginner") -> None:
            explanation = explain_finding(finding, events, depth=depth)
            self.show_explanation(explanation)

        def show_event(self, event: dict[str, Any], depth: str = "beginner") -> None:
            explanation = explain_event(event, depth=depth)
            self.show_explanation(explanation)

        def show_code(self, code: str, depth: str = "beginner") -> None:
            explanation = explain_code(code, depth=depth)
            self.show_explanation(explanation)
else:

    class LessonWindow:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
