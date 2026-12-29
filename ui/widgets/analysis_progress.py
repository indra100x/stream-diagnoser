from __future__ import annotations

from typing import Any

from core.utils.validation import redact_text
from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QFrame,
        QGridLayout,
        QHBoxLayout,
        QLabel,
        QProgressBar,
        QSizePolicy,
        QVBoxLayout,
        QWidget,
    )

    from ui.theme import set_tone

    STEP_LABELS = {
        "prepare": "Prepare session",
        "acquire": "Acquire capture",
        "media.probe": "Probe media & tracks",
        "media.transport": "Transport continuity",
        "media.timestamps": "Timestamps & A/V sync",
        "media.bitrate": "Bitrate & flow",
        "media.audio": "Audio decode & silence",
        "media.video": "Video decode & frames",
        "root_cause": "Rank hypotheses",
        "correlate": "Correlate events",
        "health": "Score health",
        "save": "Save report",
    }
    STATE_TEXT = {
        "pending": "Pending",
        "running": "Running",
        "completed": "Done",
        "skipped": "Skipped",
        "failed": "Failed",
        "cancelled": "Cancelled",
        "not_run": "Not run",
    }
    STATE_TONE = {
        "pending": "neutral",
        "running": "info",
        "completed": "good",
        "skipped": "neutral",
        "failed": "bad",
        "cancelled": "warn",
        "not_run": "neutral",
    }

    def _step_label(step: str) -> str:
        if step in STEP_LABELS:
            return STEP_LABELS[step]
        text = step.replace(".", " ").replace("_", " ").replace("-", " ").strip().title()
        if not text:
            return step
        return text if len(text) <= 30 else text[:29].rstrip() + "…"

    def _full_step_label(step: str) -> str:
        if step in STEP_LABELS:
            return STEP_LABELS[step]
        return step.replace(".", " ").replace("_", " ").replace("-", " ").strip().title() or step

    class AnalysisProgressPanel(QFrame):
        """Shows the planned analysis steps and their live execution state."""

        COLUMNS = 3

        def __init__(self, parent: Any = None) -> None:
            super().__init__(parent)
            self.setObjectName("panelCard")
            layout = QVBoxLayout(self)
            layout.setContentsMargins(16, 10, 16, 12)
            layout.setSpacing(6)

            header = QHBoxLayout()
            header.setSpacing(8)
            title = QLabel("Analysis steps")
            title.setObjectName("panelTitle")
            self.summary_label = QLabel("Waiting for analysis plan…")
            self.summary_label.setObjectName("helperText")
            self.summary_label.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
            )
            self.summary_label.setMinimumWidth(0)
            self.count_badge = QLabel("0 / 0")
            self.count_badge.setObjectName("pillBadge")
            self.count_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.count_badge.setMinimumWidth(52)
            self.count_badge.setSizePolicy(
                QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
            )
            set_tone(self.count_badge, "neutral")
            header.addWidget(title)
            header.addWidget(self.summary_label, 1)
            header.addWidget(self.count_badge)
            layout.addLayout(header)

            self.progress_bar = QProgressBar()
            self.progress_bar.setObjectName("progressLarge")
            self.progress_bar.setTextVisible(False)
            self.progress_bar.setRange(0, 1)
            self.progress_bar.setValue(0)
            self.progress_bar.setFixedHeight(8)
            layout.addWidget(self.progress_bar)

            self.grid = QGridLayout()
            self.grid.setContentsMargins(0, 2, 0, 0)
            self.grid.setHorizontalSpacing(16)
            self.grid.setVerticalSpacing(4)
            for column in range(self.COLUMNS):
                self.grid.setColumnStretch(column, 1)
            layout.addLayout(self.grid)
            layout.addStretch(1)

            self._steps: list[str] = []
            self._rows: dict[str, QWidget] = {}
            self._labels: dict[str, QLabel] = {}
            self._statuses: dict[str, QLabel] = {}
            self._states: dict[str, str] = {}
            self._finished_state: str | None = None
            self._failed_step: str | None = None

        @property
        def steps(self) -> tuple[str, ...]:
            return tuple(self._steps)

        @property
        def states(self) -> dict[str, str]:
            return dict(self._states)

        @property
        def finished_state(self) -> str | None:
            return self._finished_state

        @property
        def total(self) -> int:
            return len(self._steps)

        def label_for(self, step: str) -> str:
            return _step_label(step)

        def position_of(self, step: str) -> int:
            try:
                return self._steps.index(step) + 1
            except ValueError:
                return 0

        def _build_row(self, step: str) -> tuple[QWidget, QLabel, QLabel]:
            label = QLabel(_step_label(step))
            label.setObjectName("stepLabel")
            label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            label.setMinimumWidth(0)
            full_label = _full_step_label(step)
            label.setToolTip(full_label)
            pill = QLabel(STATE_TEXT["pending"])
            pill.setObjectName("stepStatus")
            pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pill.setMinimumWidth(62)
            pill.setToolTip(f"{full_label}: Pending")
            set_tone(label, STATE_TONE["pending"])
            set_tone(pill, STATE_TONE["pending"])
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(6)
            row_layout.addWidget(label, 1)
            row_layout.addWidget(pill)
            return row, label, pill

        def _mount_row(self, step: str, index: int) -> None:
            row, label, pill = self._build_row(step)
            self._rows[step] = row
            self._labels[step] = label
            self._statuses[step] = pill
            self._states[step] = "pending"
            self.grid.addWidget(row, index // self.COLUMNS, index % self.COLUMNS)

        def _clear_grid(self) -> None:
            while self.grid.count():
                item = self.grid.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.setParent(None)
                    widget.deleteLater()
            self._steps = []
            self._rows = {}
            self._labels = {}
            self._statuses = {}
            self._states = {}

        def reset(self) -> None:
            self._clear_grid()
            self._finished_state = None
            self._failed_step = None
            self.progress_bar.setRange(0, 1)
            self.progress_bar.setValue(0)
            self.summary_label.setText("Waiting for analysis plan…")
            self.count_badge.setText("0 / 0")
            set_tone(self.count_badge, "neutral")

        def set_plan(self, steps: list[str] | tuple[str, ...]) -> None:
            unique: list[str] = []
            for step in steps:
                value = str(step)
                if value and value not in unique:
                    unique.append(value)
            self._clear_grid()
            self._finished_state = None
            self._failed_step = None
            for index, step in enumerate(unique):
                self._steps.append(step)
                self._mount_row(step, index)
            self.progress_bar.setRange(0, max(1, len(self._steps)))
            self.progress_bar.setValue(0)
            self.count_badge.setText(f"0 / {len(self._steps)}")
            set_tone(self.count_badge, "neutral")
            if self._steps:
                self.summary_label.setText(f"Prepared {len(self._steps)} steps.")
            else:
                self.summary_label.setText("Waiting for analysis plan…")

        def _refresh_counts(self) -> tuple[int, int]:
            total = len(self._steps)
            resolved = sum(
                1
                for step in self._steps
                if self._states.get(step) in {"completed", "skipped"}
            )
            self.count_badge.setText(f"{resolved} / {total}")
            self.progress_bar.setRange(0, max(1, total))
            self.progress_bar.setValue(resolved)
            return resolved, total

        def _apply_state(
            self,
            step: str,
            state: str,
            detail: str | None = None,
        ) -> None:
            if state not in STATE_TEXT:
                return
            self._states[step] = state
            pill = self._statuses[step]
            label = self._labels[step]
            pill.setText(STATE_TEXT[state])
            tone = STATE_TONE[state]
            set_tone(pill, tone)
            set_tone(label, tone)
            full_label = _full_step_label(step)
            tooltip = f"{full_label}: {STATE_TEXT[state]}"
            if detail:
                cleaned = redact_text(str(detail)).strip()
                if len(cleaned) > 200:
                    cleaned = cleaned[:199].rstrip() + "…"
                if cleaned:
                    tooltip = f"{tooltip}\n{cleaned}"
            label.setToolTip(tooltip)
            pill.setToolTip(tooltip)

        def update_step(self, step: str, state: str, detail: str | None = None) -> None:
            if not step:
                return
            if step not in self._states:
                self._steps.append(step)
                self._mount_row(step, len(self._steps) - 1)
            self._apply_state(step, state, detail)
            resolved, total = self._refresh_counts()
            label = self.label_for(step)
            if state == "running":
                self.summary_label.setText(f"Running: {label}")
                set_tone(self.count_badge, "info")
            elif state == "completed":
                if total and resolved >= total:
                    self.summary_label.setText(f"Completed {total} of {total} steps.")
                    set_tone(self.count_badge, "good")
                else:
                    self.summary_label.setText(f"Done: {label}")
                    set_tone(self.count_badge, "neutral")
            elif state == "skipped":
                self.summary_label.setText(f"Skipped: {label}")
                set_tone(self.count_badge, "good" if total and resolved >= total else "neutral")
            elif state == "failed":
                self._failed_step = step
                self.summary_label.setText(f"Failed: {label}")
                set_tone(self.count_badge, "bad")
            elif state == "cancelled":
                self.summary_label.setText(f"Cancelled: {label}")
                set_tone(self.count_badge, "warn")

        def set_finished(self, state: str) -> None:
            self._finished_state = str(state or "").lower()
            if self._finished_state == "completed":
                resolved, total = self._refresh_counts()
                if total and resolved >= total:
                    self.summary_label.setText(f"Completed all {total} steps.")
                    set_tone(self.count_badge, "good")
                else:
                    self.summary_label.setText("Analysis finished.")
                    set_tone(self.count_badge, "neutral")
                return
            if self._finished_state in {"cancelled", "failed"}:
                terminal = "failed" if self._finished_state == "failed" else "cancelled"
                for step in self._steps:
                    current = self._states.get(step)
                    if current == "running":
                        self._apply_state(step, terminal)
                    elif current == "pending":
                        self._apply_state(step, "not_run")
                resolved, total = self._refresh_counts()
                if self._finished_state == "cancelled":
                    self.summary_label.setText(
                        f"Cancelled after {resolved} of {total} steps."
                    )
                    set_tone(self.count_badge, "warn")
                else:
                    failed = self._failed_step or next(
                        (step for step in self._steps if self._states.get(step) == "failed"),
                        None,
                    )
                    if failed:
                        self.summary_label.setText(
                            f"Failed at: {self.label_for(failed)}."
                        )
                    else:
                        self.summary_label.setText("Analysis failed.")
                    set_tone(self.count_badge, "bad")
                return
            self.summary_label.setText("Analysis finished.")
else:

    class AnalysisProgressPanel:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
