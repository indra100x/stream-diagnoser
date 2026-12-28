from __future__ import annotations

import json
from typing import Any

from core.learning import (
    MODULES,
    SIMULATION_LABEL,
    LearningProgressService,
    available_labs,
    lesson_ids_in_order,
    progress_summary,
    render_lesson_html,
    run_lab,
)
from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtWidgets import (
        QCheckBox,
        QComboBox,
        QHBoxLayout,
        QLabel,
        QListWidget,
        QListWidgetItem,
        QMessageBox,
        QPlainTextEdit,
        QPushButton,
        QSplitter,
        QTabWidget,
        QTextBrowser,
        QVBoxLayout,
        QWidget,
    )

    class LearningCenter(QWidget):
        def __init__(self, parent: Any = None) -> None:
            super().__init__(parent)
            self.progress_service = LearningProgressService()
            root = QVBoxLayout(self)
            title = QLabel("Learning center")
            title.setObjectName("pageTitle")
            root.addWidget(title)
            self.progress_banner = QLabel("")
            self.progress_banner.setWordWrap(True)
            root.addWidget(self.progress_banner)
            tabs = QTabWidget()
            tabs.addTab(self._build_lessons_tab(), "Lessons")
            tabs.addTab(self._build_labs_tab(), "Interactive labs")
            tabs.addTab(self._build_progress_tab(), "Progress & review")
            root.addWidget(tabs, 1)
            self._refresh_progress()

        def _build_lessons_tab(self) -> QWidget:
            page = QWidget()
            layout = QVBoxLayout(page)
            splitter = QSplitter()
            left = QWidget()
            left_layout = QVBoxLayout(left)
            left_layout.addWidget(QLabel("Learning path (prerequisites are guidance, not locks)"))
            self.lesson_list = QListWidget()
            for lesson_id in lesson_ids_in_order():
                from core.learning import get_lesson

                lesson = get_lesson(lesson_id)
                module = MODULES.get(lesson.module_id)
                module_title = module.title if module else lesson.module_id
                item = QListWidgetItem(f"{module_title} · {lesson.title}")
                item.setData(256, lesson_id)
                self.lesson_list.addItem(item)
            self.lesson_list.currentItemChanged.connect(self._show_lesson)
            left_layout.addWidget(self.lesson_list)
            controls = QHBoxLayout()
            self.include_answers_check = QCheckBox("Show knowledge-check answers")
            self.include_answers_check.toggled.connect(self._refresh_lesson)
            self.complete_button = QPushButton("Mark lesson complete")
            self.complete_button.clicked.connect(self._complete_lesson)
            controls.addWidget(self.include_answers_check)
            controls.addWidget(self.complete_button)
            left_layout.addLayout(controls)
            splitter.addWidget(left)
            self.lesson_browser = QTextBrowser()
            self.lesson_browser.setOpenExternalLinks(False)
            splitter.addWidget(self.lesson_browser)
            splitter.setStretchFactor(1, 2)
            layout.addWidget(splitter, 1)
            return page

        def _build_labs_tab(self) -> QWidget:
            page = QWidget()
            layout = QVBoxLayout(page)
            layout.addWidget(QLabel(SIMULATION_LABEL))
            row = QHBoxLayout()
            self.lab_combo = QComboBox()
            for lab in available_labs():
                self.lab_combo.addItem(f"{lab.title} ({lab.lab_id})", lab.lab_id)
            self.run_lab_button = QPushButton("Run lab")
            self.run_lab_button.clicked.connect(self._run_lab)
            row.addWidget(QLabel("Lab"))
            row.addWidget(self.lab_combo, 1)
            row.addWidget(self.run_lab_button)
            layout.addLayout(row)
            layout.addWidget(QLabel("Optional parameter overrides (JSON object)"))
            self.lab_params = QPlainTextEdit("{}")
            self.lab_params.setMaximumHeight(70)
            layout.addWidget(self.lab_params)
            self.lab_output = QTextBrowser()
            layout.addWidget(self.lab_output, 1)
            return page

        def _build_progress_tab(self) -> QWidget:
            page = QWidget()
            layout = QVBoxLayout(page)
            self.progress_browser = QTextBrowser()
            layout.addWidget(self.progress_browser, 1)
            refresh = QPushButton("Refresh progress")
            refresh.clicked.connect(self._refresh_progress)
            layout.addWidget(refresh)
            return page

        def _current_lesson_id(self) -> str | None:
            item = self.lesson_list.currentItem()
            return item.data(256) if item is not None else None

        def _show_lesson(self, *_args: Any) -> None:
            self._refresh_lesson()

        def _refresh_lesson(self, *_args: Any) -> None:
            lesson_id = self._current_lesson_id()
            if not lesson_id:
                return
            self.lesson_browser.setHtml(
                render_lesson_html(
                    lesson_id,
                    progress=self.progress_service.progress,
                    include_answers=self.include_answers_check.isChecked(),
                )
            )

        def _complete_lesson(self) -> None:
            lesson_id = self._current_lesson_id()
            if not lesson_id:
                return
            self.progress_service.complete_lesson(lesson_id)
            self._refresh_progress()
            self._refresh_lesson()

        def _run_lab(self) -> None:
            lab_id = self.lab_combo.currentData()
            if not lab_id:
                return
            try:
                params = json.loads(self.lab_params.toPlainText() or "{}")
                if not isinstance(params, dict):
                    raise ValueError("Parameters must be a JSON object")
                result = run_lab(lab_id, params)
            except Exception as exc:  # noqa: BLE001 - show lab validation feedback
                QMessageBox.warning(self, "Lab could not run", str(exc))
                return
            data = result.to_dict()
            self.lab_output.setHtml(
                f"<h3>{data['title']}</h3><p><b>{data['label']}</b></p>"
                f"<p><b>Setup:</b> {data['setup']}</p>"
                f"<p><b>Expected:</b> {data['expected']}</p>"
                f"<p><b>Actual:</b> {data['actual']}</p>"
                f"<p><b>Passed:</b> {'yes' if data['passed'] else 'no'}</p>"
                f"<p><b>Limitations:</b></p><ul>"
                + "".join(f"<li>{item}</li>" for item in data["limitations"])
                + f"</ul><pre>{json.dumps(data['measurements'], indent=2, default=str)}</pre>"
            )

        def _refresh_progress(self) -> None:
            summary = progress_summary(self.progress_service.progress)
            completed = summary.get("lessons_completed", 0)
            total = summary.get("lessons_total", len(lesson_ids_in_order()))
            due = len(summary.get("review_recommendations", []))
            self.progress_banner.setText(
                f"{completed} of {total} lessons complete · {due} review recommendation(s) · "
                "Mastery reflects completed lessons and exercises, not a certification."
            )
            self.progress_browser.setHtml(
                "<pre>" + json.dumps(summary, indent=2, sort_keys=True, default=str) + "</pre>"
            )
            self._refresh_lesson()
else:

    class LearningCenter:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
