from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ui.html import bullet_list, esc, kv_table, styled_html
from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT


def format_explanation_html(explanation: Any) -> str:
    """Render an EvidenceExplanation as escaped, self-contained HTML."""
    parts = []
    if explanation.simulated:
        parts.append(
            f"<div class=\"caution\"><p><b>{esc(explanation.disclaimer or 'Simulated lab result')}</b></p></div>"
        )
    parts.append("<p class=\"eyebrow\">EVIDENCE-LINKED EXPLANATION</p>")
    parts.append(f"<h1>{esc(explanation.title)}</h1>")
    parts.append(
        kv_table(
            (
                ("Depth", explanation.depth),
                ("Concepts", ", ".join(explanation.concept_ids) or "none"),
                ("Lessons", ", ".join(explanation.lesson_ids) or "none"),
            )
        )
    )
    parts.append(f"<h2>What was measured</h2><p>{esc(explanation.what_was_measured)}</p>")
    parts.append("<h2>Measured facts</h2>" + bullet_list(explanation.measured_facts))
    parts.append(
        "<h2>Calculated or inferred</h2>" + bullet_list(explanation.calculated_or_inferred)
    )
    parts.append(
        f"<h2>Why it matters</h2><div class=\"callout\"><p>{esc(explanation.why_it_matters)}</p></div>"
    )
    parts.append(
        "<h2>Alternatives still possible</h2>" + bullet_list(explanation.alternatives)
    )
    parts.append("<h2>Additional tests</h2>" + bullet_list(explanation.additional_tests))
    if explanation.technical_terms:
        rows = "".join(
            f"<tr><td><b>{esc(term.get('term', ''))}</b></td>"
            f"<td>{esc(term.get('definition', ''))}</td></tr>"
            for term in explanation.technical_terms
        )
        parts.append(f"<h2>Technical terms</h2><table>{rows}</table>")
    if explanation.disclaimer:
        parts.append(f"<p class=\"small muted\">{esc(explanation.disclaimer)}</p>")
    return styled_html("".join(parts))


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
    from ui.icons import icon
    from ui.theme import STYLESHEET

    class LessonWindow(QDialog):
        def __init__(self, parent: Any = None) -> None:
            super().__init__(parent)
            self.setWindowTitle("Stream Diagnoser Learning Mode")
            self.resize(900, 760)
            self.setStyleSheet(STYLESHEET)
            self._render_callback: Callable[[], str] | None = None
            layout = QVBoxLayout(self)
            layout.setContentsMargins(18, 16, 18, 16)
            layout.setSpacing(10)
            depth_row = QHBoxLayout()
            depth_row.setSpacing(8)
            depth_label = QLabel("Explanation depth")
            depth_label.setObjectName("helperText")
            self.depth_combo = QComboBox()
            for depth in EXPLANATION_DEPTHS:
                self.depth_combo.addItem(depth.replace("_", " ").title(), depth)
            self.depth_combo.currentIndexChanged.connect(self._refresh)
            depth_row.addWidget(depth_label)
            depth_row.addWidget(self.depth_combo)
            depth_row.addStretch(1)
            layout.addLayout(depth_row)
            self.browser = QTextBrowser()
            self.browser.setOpenExternalLinks(False)
            layout.addWidget(self.browser, 1)
            footer = QHBoxLayout()
            footer.addStretch(1)
            close_button = QPushButton("Close")
            close_button.setIcon(icon("check"))
            close_button.clicked.connect(self.close)
            footer.addWidget(close_button)
            layout.addLayout(footer)

        def depth(self) -> str:
            return str(self.depth_combo.currentData())

        def _refresh(self, *_args: Any) -> None:
            if self._render_callback is not None:
                self.browser.setHtml(self._render_callback())
                self.browser.verticalScrollBar().setValue(0)

        def show_lesson(self, lesson_id: str) -> None:
            self._render_callback = lambda: render_lesson_html(lesson_id)
            self.setWindowTitle("Learning Mode — lesson")
            self._refresh()

        def show_explanation(self, explanation: Any) -> None:
            self._render_callback = lambda: format_explanation_html(explanation)
            self.setWindowTitle(f"Explanation — {explanation.title}")
            self._refresh()

        def show_finding(
            self,
            finding: dict[str, Any],
            events: list[dict[str, Any]],
            depth: str = "beginner",
        ) -> None:
            del depth
            self._render_callback = lambda: format_explanation_html(
                explain_finding(finding, events, depth=self.depth())
            )
            self.setWindowTitle(f"Explanation — {finding.get('hypothesis_code', 'finding')}")
            self._refresh()

        def show_event(self, event: dict[str, Any], depth: str = "beginner") -> None:
            del depth
            self._render_callback = lambda: format_explanation_html(
                explain_event(event, depth=self.depth())
            )
            self.setWindowTitle(f"Explanation — {event.get('code', 'event')}")
            self._refresh()

        def show_code(self, code: str, depth: str = "beginner") -> None:
            del depth
            self._render_callback = lambda: format_explanation_html(
                explain_code(code, depth=self.depth())
            )
            self.setWindowTitle(f"Explanation — {code}")
            self._refresh()
else:

    class LessonWindow:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
