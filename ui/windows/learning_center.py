from __future__ import annotations

import json
from typing import Any

from ui.html import badge, bullet_list, esc, kv_table, styled_html
from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtCore import QSize, Qt
    from PySide6.QtGui import QColor, QFont
    from PySide6.QtWidgets import (
        QAbstractItemView,
        QCheckBox,
        QComboBox,
        QFrame,
        QHBoxLayout,
        QLabel,
        QListWidget,
        QListWidgetItem,
        QMessageBox,
        QPlainTextEdit,
        QProgressBar,
        QPushButton,
        QSplitter,
        QTabWidget,
        QTextBrowser,
        QVBoxLayout,
        QWidget,
    )

    from core.learning import (
        MASTERY_NOTE,
        MODULES,
        SIMULATION_LABEL,
        LearningProgressService,
        ProgressError,
        available_labs,
        get_lesson,
        lesson_ids_in_order,
        progress_summary,
        render_lesson_html,
        run_lab,
    )
    from ui.icons import icon

    class LearningCenter(QWidget):
        def __init__(self, parent: Any = None) -> None:
            super().__init__(parent)
            self.progress_service = LearningProgressService()
            self._lesson_items: dict[str, QListWidgetItem] = {}
            self.setObjectName("page")
            root = QVBoxLayout(self)
            root.setContentsMargins(28, 22, 28, 22)
            root.setSpacing(12)

            title = QLabel("Learning center")
            title.setObjectName("pageTitle")
            subtitle = QLabel(
                "Learn the vocabulary behind the diagnostics, practice with clearly labeled simulated labs, "
                "and review concepts at your own pace."
            )
            subtitle.setObjectName("pageSubtitle")
            subtitle.setWordWrap(True)
            root.addWidget(title)
            root.addWidget(subtitle)

            banner = QFrame()
            banner.setObjectName("panelCard")
            banner_layout = QVBoxLayout(banner)
            banner_layout.setContentsMargins(16, 12, 16, 12)
            banner_layout.setSpacing(6)
            self.progress_banner = QLabel("")
            self.progress_banner.setWordWrap(True)
            banner_layout.addWidget(self.progress_banner)
            self.overall_progress_bar = QProgressBar()
            self.overall_progress_bar.setObjectName("progressLarge")
            banner_layout.addWidget(self.overall_progress_bar)
            root.addWidget(banner)

            self.tabs = QTabWidget()
            self.tabs.addTab(self._build_lessons_tab(), "Lessons")
            self.tabs.addTab(self._build_labs_tab(), "Interactive labs")
            self.tabs.addTab(self._build_progress_tab(), "Progress and review")
            root.addWidget(self.tabs, 1)

            summary = self.progress_service.summary()
            initial_id = summary.get("next_lesson_id") or next(iter(lesson_ids_in_order()))
            item = self._lesson_items.get(str(initial_id))
            if item is not None:
                self.lesson_list.blockSignals(True)
                self.lesson_list.setCurrentItem(item)
                self.lesson_list.blockSignals(False)
            self._refresh_progress()
            self._update_lab_description()

        def _build_lessons_tab(self) -> QWidget:
            page = QWidget()
            layout = QVBoxLayout(page)
            layout.setContentsMargins(12, 12, 12, 12)
            splitter = QSplitter(Qt.Orientation.Horizontal)
            splitter.setChildrenCollapsible(False)
            left = QWidget()
            left_layout = QVBoxLayout(left)
            left_layout.setContentsMargins(0, 0, 0, 0)
            left_layout.setSpacing(6)
            path_title = QLabel("Learning path")
            path_title.setObjectName("sectionTitle")
            path_hint = QLabel("Prerequisites are guidance, not locks.")
            path_hint.setObjectName("helperText")
            left_layout.addWidget(path_title)
            left_layout.addWidget(path_hint)
            self.lesson_list = QListWidget()
            self.lesson_list.setObjectName("lessonList")
            self.lesson_list.setWordWrap(True)
            self.lesson_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.lesson_list.currentItemChanged.connect(self._show_lesson)
            self._populate_lessons()
            left_layout.addWidget(self.lesson_list, 1)
            controls = QHBoxLayout()
            controls.setSpacing(8)
            self.include_answers_check = QCheckBox("Show answers")
            self.include_answers_check.setToolTip("Show knowledge-check answers and explanations.")
            self.include_answers_check.toggled.connect(self._refresh_lesson_view)
            self.complete_button = QPushButton("Mark lesson complete")
            self.complete_button.setProperty("variant", "primary")
            self.complete_button.setIcon(icon("check", "#ffffff"))
            self.complete_button.clicked.connect(self._complete_lesson)
            controls.addWidget(self.include_answers_check)
            controls.addStretch(1)
            controls.addWidget(self.complete_button)
            left_layout.addLayout(controls)
            splitter.addWidget(left)

            self.lesson_browser = QTextBrowser()
            self.lesson_browser.setOpenExternalLinks(False)
            splitter.addWidget(self.lesson_browser)
            splitter.setStretchFactor(0, 1)
            splitter.setStretchFactor(1, 3)
            splitter.setSizes([330, 760])
            layout.addWidget(splitter, 1)
            return page

        def _build_labs_tab(self) -> QWidget:
            page = QWidget()
            layout = QVBoxLayout(page)
            layout.setContentsMargins(12, 12, 12, 12)
            layout.setSpacing(10)
            controls_card = QFrame()
            controls_card.setObjectName("panelCard")
            controls_layout = QVBoxLayout(controls_card)
            controls_layout.setContentsMargins(14, 12, 14, 12)
            controls_layout.setSpacing(8)
            lab_title = QLabel("Offline teaching labs")
            lab_title.setObjectName("sectionTitle")
            simulation_note = QLabel(SIMULATION_LABEL)
            simulation_note.setObjectName("helperText")
            simulation_note.setWordWrap(True)
            controls_layout.addWidget(lab_title)
            controls_layout.addWidget(simulation_note)
            row = QHBoxLayout()
            row.setSpacing(8)
            lab_label = QLabel("Lab")
            lab_label.setObjectName("helperText")
            self.lab_combo = QComboBox()
            for lab in available_labs():
                self.lab_combo.addItem(f"{lab.title} ({lab.lab_id})", lab.lab_id)
            self.lab_combo.currentIndexChanged.connect(self._update_lab_description)
            self.run_lab_button = QPushButton("Run lab")
            self.run_lab_button.setProperty("variant", "primary")
            self.run_lab_button.setIcon(icon("play", "#ffffff"))
            self.run_lab_button.clicked.connect(self._run_lab)
            row.addWidget(lab_label)
            row.addWidget(self.lab_combo, 1)
            row.addWidget(self.run_lab_button)
            controls_layout.addLayout(row)
            self.lab_description = QLabel("")
            self.lab_description.setObjectName("helperText")
            self.lab_description.setWordWrap(True)
            controls_layout.addWidget(self.lab_description)
            params_label = QLabel("Optional parameter overrides (JSON object; leave {} for defaults)")
            params_label.setObjectName("helperText")
            controls_layout.addWidget(params_label)
            self.lab_params = QPlainTextEdit("{}")
            self.lab_params.setMaximumHeight(70)
            controls_layout.addWidget(self.lab_params)
            layout.addWidget(controls_card)
            self.lab_output = QTextBrowser()
            self.lab_output.setHtml(
                styled_html(
                    "<p class=\"muted\">Choose a lab and select Run lab to inspect its setup, expected "
                    "result, actual output, and limitations. All lab data is synthetic and offline.</p>"
                )
            )
            layout.addWidget(self.lab_output, 1)
            return page

        def _build_progress_tab(self) -> QWidget:
            page = QWidget()
            layout = QVBoxLayout(page)
            layout.setContentsMargins(12, 12, 12, 12)
            layout.setSpacing(10)

            summary_card = QFrame()
            summary_card.setObjectName("panelCard")
            summary_layout = QVBoxLayout(summary_card)
            summary_layout.setContentsMargins(16, 14, 16, 14)
            summary_layout.setSpacing(10)
            summary_title = QLabel("Study progress")
            summary_title.setObjectName("sectionTitle")
            summary_layout.addWidget(summary_title)

            lessons_header = QHBoxLayout()
            lessons_title = QLabel("Lessons completed")
            self.lessons_count_label = QLabel("")
            self.lessons_count_label.setObjectName("helperText")
            lessons_header.addWidget(lessons_title)
            lessons_header.addStretch(1)
            lessons_header.addWidget(self.lessons_count_label)
            summary_layout.addLayout(lessons_header)
            self.lessons_progress = QProgressBar()
            self.lessons_progress.setObjectName("progressLarge")
            summary_layout.addWidget(self.lessons_progress)

            concepts_header = QHBoxLayout()
            concepts_title = QLabel("Concepts explored")
            self.concepts_count_label = QLabel("")
            self.concepts_count_label.setObjectName("helperText")
            concepts_header.addWidget(concepts_title)
            concepts_header.addStretch(1)
            concepts_header.addWidget(self.concepts_count_label)
            summary_layout.addLayout(concepts_header)
            self.concepts_progress = QProgressBar()
            self.concepts_progress.setObjectName("progressLarge")
            summary_layout.addWidget(self.concepts_progress)

            self.attempts_label = QLabel("")
            self.attempts_label.setObjectName("helperText")
            self.attempts_label.setWordWrap(True)
            summary_layout.addWidget(self.attempts_label)
            next_row = QHBoxLayout()
            self.next_lesson_label = QLabel("")
            self.next_lesson_label.setWordWrap(True)
            self.next_lesson_button = QPushButton("Open next lesson")
            self.next_lesson_button.setIcon(icon("play"))
            self.next_lesson_button.clicked.connect(self._open_next_lesson)
            next_row.addWidget(self.next_lesson_label, 1)
            next_row.addWidget(self.next_lesson_button)
            summary_layout.addLayout(next_row)
            layout.addWidget(summary_card)

            review_card = QFrame()
            review_card.setObjectName("panelCard")
            review_layout = QVBoxLayout(review_card)
            review_layout.setContentsMargins(16, 14, 16, 14)
            review_layout.setSpacing(8)
            review_title = QLabel("Review recommendations")
            review_title.setObjectName("sectionTitle")
            review_layout.addWidget(review_title)
            self.progress_browser = QTextBrowser()
            self.progress_browser.setObjectName("plainBrowser")
            review_layout.addWidget(self.progress_browser, 1)
            layout.addWidget(review_card, 1)

            footer = QHBoxLayout()
            note = QLabel(MASTERY_NOTE)
            note.setObjectName("helperText")
            note.setWordWrap(True)
            refresh = QPushButton("Refresh progress")
            refresh.setIcon(icon("refresh"))
            refresh.clicked.connect(self._refresh_progress)
            footer.addWidget(note, 1)
            footer.addWidget(refresh)
            layout.addLayout(footer)
            return page

        def _populate_lessons(self) -> None:
            current_module: str | None = None
            for lesson_id in lesson_ids_in_order():
                lesson = get_lesson(lesson_id)
                if lesson.module_id != current_module:
                    current_module = lesson.module_id
                    module = MODULES.get(lesson.module_id)
                    module_title = module.title if module else lesson.module_id
                    header = QListWidgetItem(module_title.upper())
                    header.setFlags(Qt.ItemFlag.NoItemFlags)
                    header.setForeground(QColor("#64748b"))
                    header_font = QFont()
                    header_font.setPointSizeF(8.0)
                    header_font.setWeight(QFont.Weight.DemiBold)
                    header.setFont(header_font)
                    header.setSizeHint(QSize(0, 30))
                    self.lesson_list.addItem(header)
                item = QListWidgetItem(lesson.title)
                item.setData(Qt.ItemDataRole.UserRole, lesson_id)
                item.setToolTip(f"{lesson.summary}\nDifficulty: {lesson.difficulty}")
                item.setSizeHint(QSize(0, 48))
                self.lesson_list.addItem(item)
                self._lesson_items[lesson_id] = item
            self._update_lesson_icons()

        def _update_lesson_icons(self) -> None:
            lessons = self.progress_service.progress.lessons
            for lesson_id, item in self._lesson_items.items():
                completed = bool(lessons.get(lesson_id) and lessons[lesson_id].completed)
                item.setIcon(
                    icon("check", "#059669") if completed else icon("book", "#64748b")
                )

        def _current_lesson_id(self) -> str | None:
            item = self.lesson_list.currentItem()
            if item is None:
                return None
            value = item.data(Qt.ItemDataRole.UserRole)
            return str(value) if value else None

        def _show_lesson(self, *_args: Any) -> None:
            lesson_id = self._current_lesson_id()
            if not lesson_id:
                return
            try:
                self.progress_service.start_lesson(lesson_id)
            except ProgressError as exc:
                QMessageBox.warning(self, "Learning progress", str(exc))
            self._refresh_lesson_view()
            self._refresh_progress_banner()

        def _refresh_lesson_view(self, *_args: Any) -> None:
            lesson_id = self._current_lesson_id()
            if not lesson_id:
                self.lesson_browser.clear()
                self.complete_button.setEnabled(False)
                return
            self.lesson_browser.setHtml(
                render_lesson_html(
                    lesson_id,
                    progress=self.progress_service.progress,
                    include_answers=self.include_answers_check.isChecked(),
                )
            )
            self.lesson_browser.verticalScrollBar().setValue(0)
            state = self.progress_service.progress.lessons.get(lesson_id)
            completed = bool(state and state.completed)
            self.complete_button.setEnabled(not completed)
            self.complete_button.setText("Lesson complete" if completed else "Mark lesson complete")

        def _complete_lesson(self) -> None:
            lesson_id = self._current_lesson_id()
            if not lesson_id:
                return
            try:
                completed = self.progress_service.complete_lesson(lesson_id)
            except ProgressError as exc:
                QMessageBox.warning(self, "Learning progress", str(exc))
                return
            if completed:
                self._update_lesson_icons()
                self._refresh_progress()
                self._refresh_lesson_view()

        def _update_lab_description(self, *_args: Any) -> None:
            lab_id = self.lab_combo.currentData()
            if not lab_id:
                self.lab_description.setText("")
                return
            lab = next((item for item in available_labs() if item.lab_id == lab_id), None)
            if lab is None:
                self.lab_description.setText("")
            else:
                self.lab_description.setText(lab.description)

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
            status_badge = badge("PASSED" if data["passed"] else "NOT PASSED", "good" if data["passed"] else "warn")
            body = (
                f"<p class=\"eyebrow\">SIMULATED TEACHING LAB</p>"
                f"<h1>{esc(data['title'])}</h1>"
                f"<p>{status_badge} <span class=\"muted\">{esc(data['lab_id'])}</span></p>"
                f"<div class=\"caution\"><p>{esc(data['label'])}</p></div>"
                + kv_table(
                    (
                        ("Setup", data["setup"]),
                        ("Expected", data["expected"]),
                        ("Actual", data["actual"]),
                    )
                )
                + "<h2>Limitations</h2>"
                + bullet_list(data["limitations"])
                + "<h2>Measurements</h2>"
                + f"<pre>{esc(json.dumps(data['measurements'], indent=2, sort_keys=True, default=str))}</pre>"
            )
            self.lab_output.setHtml(styled_html(body))

        def _refresh_progress_banner(self) -> None:
            summary = progress_summary(self.progress_service.progress)
            completed = int(summary.get("lessons_completed", 0))
            total = int(summary.get("lessons_total", len(lesson_ids_in_order())))
            concepts = int(summary.get("concepts_completed", 0))
            concepts_total = int(summary.get("concepts_total", 0))
            due = len(summary.get("review_recommendations", []))
            self.overall_progress_bar.setRange(0, max(1, total))
            self.overall_progress_bar.setValue(completed)
            self.progress_banner.setText(
                f"{completed} of {total} lessons complete · {concepts} of {concepts_total} concepts complete · "
                f"{due} review recommendation(s) · Mastery reflects completed lessons and exercises, "
                "not a certification."
            )

        def _refresh_progress(self, *_args: Any) -> None:
            summary = progress_summary(self.progress_service.progress)
            completed = int(summary.get("lessons_completed", 0))
            total = int(summary.get("lessons_total", len(lesson_ids_in_order())))
            concepts = int(summary.get("concepts_completed", 0))
            concepts_total = int(summary.get("concepts_total", 0))
            attempts_total = int(summary.get("attempts_total", 0))
            attempts_correct = int(summary.get("attempts_correct", 0))
            self._refresh_progress_banner()
            self.lessons_count_label.setText(f"{completed} of {total}")
            self.lessons_progress.setRange(0, max(1, total))
            self.lessons_progress.setValue(completed)
            self.concepts_count_label.setText(f"{concepts} of {concepts_total}")
            self.concepts_progress.setRange(0, max(1, concepts_total))
            self.concepts_progress.setValue(concepts)
            if attempts_total:
                self.attempts_label.setText(
                    f"Recorded knowledge-check attempts: {attempts_correct} correct out of {attempts_total}."
                )
            else:
                self.attempts_label.setText(
                    "No knowledge-check attempts recorded yet. Mark lessons complete as you study."
                )
            next_id = summary.get("next_lesson_id")
            if next_id:
                next_lesson = get_lesson(str(next_id))
                self.next_lesson_label.setText(f"Next lesson: {next_lesson.title}")
                self.next_lesson_button.setEnabled(True)
            else:
                self.next_lesson_label.setText("All lessons are marked complete.")
                self.next_lesson_button.setEnabled(False)
            recommendations = summary.get("review_recommendations", [])
            if recommendations:
                chunks = []
                for item in recommendations:
                    priority = int(item.get("priority", 0) or 0)
                    tone = "bad" if priority >= 30 else "warn" if priority >= 20 else "info"
                    lesson_ids = ", ".join(str(value) for value in item.get("lesson_ids", []))
                    chunks.append(
                        f"<p><b>{esc(item.get('title'))}</b> {badge(f'priority {priority}', tone)}"
                        f"<br><span class=\"muted\">{esc(item.get('reason'))}</span>"
                        + (f"<br><span class=\"small muted\">Related lessons: {esc(lesson_ids)}</span>" if lesson_ids else "")
                        + "</p>"
                    )
                review_html = "".join(chunks)
            else:
                review_html = '<p class="muted">No review recommendations right now.</p>'
            self.progress_browser.setHtml(styled_html("<h3>Suggested review</h3>" + review_html))
            self._refresh_lesson_view()

        def _open_next_lesson(self) -> None:
            lesson_id = self.progress_service.summary().get("next_lesson_id")
            if not lesson_id:
                return
            item = self._lesson_items.get(str(lesson_id))
            if item is None:
                return
            self.tabs.setCurrentIndex(0)
            self.lesson_list.setCurrentItem(item)
            self.lesson_list.scrollToItem(item, QAbstractItemView.ScrollHint.PositionAtCenter)

        def refresh(self) -> None:
            self._update_lesson_icons()
            self._refresh_progress()
else:

    class LearningCenter:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
