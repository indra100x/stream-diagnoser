from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.analysis.correlation import CorrelationGroup, correlate_events
from core.analysis.root_cause import ENGINE_VERSION as ROOT_CAUSE_VERSION
from core.analysis.root_cause import RootCauseEngine
from core.analysis.scoring import HealthScorer
from core.diagnostics.base import CaptureArtifact, DiagnosticContext, DiagnosticModule, ModuleResult
from core.engine.event_bus import EventBus
from core.engine.session_manager import SessionManager
from core.models.capture_point import CapturePoint
from core.models.finding import Finding
from core.models.health_report import HealthReport
from core.models.session import AnalysisSession, SessionState
from core.protocols.base import (
    AcquisitionOptions,
    AcquisitionResult,
    ProtocolAdapter,
)
from core.utils.logging import get_logger, log_event
from core.utils.subprocess import CancellationToken, CancelledError
from core.utils.time import utc_now
from core.utils.validation import redact_text

ProgressCallback = Callable[[dict[str, Any]], None]


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}{'' if count == 1 else 's'}"


def _module_detail(result: ModuleResult) -> str:
    parts = [_plural(len(result.events), "event")]
    if result.checks_completed:
        parts.append(f"{_plural(len(result.checks_completed), 'check')} completed")
    if result.checks_not_analyzed:
        parts.append(f"{len(result.checks_not_analyzed)} not analyzed")
    return " · ".join(parts)


class _ProgressReporter:
    def __init__(self, callback: ProgressCallback | None, steps: list[str]) -> None:
        self._callback = callback
        self._steps = list(steps)
        self.current: str | None = None

    def _emit(self, payload: dict[str, Any]) -> None:
        if self._callback is None:
            return
        try:
            self._callback(payload)
        except Exception:  # noqa: BLE001 - progress reporting must never break analysis
            return

    @staticmethod
    def _clean_detail(detail: str | None) -> str | None:
        if detail is None:
            return None
        cleaned = redact_text(str(detail)).strip()
        return cleaned[:180] if cleaned else None

    def plan(self) -> None:
        self._emit({"type": "plan", "steps": list(self._steps)})

    def _step(self, step: str, state: str, detail: str | None = None) -> None:
        payload: dict[str, Any] = {"type": "step", "step": step, "state": state}
        if state == "running":
            self.current = step
        elif self.current == step:
            self.current = None
        cleaned = self._clean_detail(detail)
        if cleaned:
            payload["detail"] = cleaned
        self._emit(payload)

    def running(self, step: str) -> None:
        self._step(step, "running")

    def completed(self, step: str, detail: str | None = None) -> None:
        self._step(step, "completed", detail)

    def skipped(self, step: str, detail: str | None = None) -> None:
        self._step(step, "skipped", detail)

    def failed_current(self, detail: str | None = None) -> None:
        if self.current is not None:
            self._step(self.current, "failed", detail)

    def cancelled_current(self, detail: str | None = None) -> None:
        if self.current is not None:
            self._step(self.current, "cancelled", detail)

    def finished(self, state: str) -> None:
        self._emit({"type": "finished", "state": state})


@dataclass
class OrchestrationResult:
    session: AnalysisSession
    module_results: dict[str, ModuleResult] = field(default_factory=dict)
    acquisition_results: dict[str, AcquisitionResult] = field(default_factory=dict)
    root_cause_findings: list[Finding] = field(default_factory=list)
    correlation_groups: list[CorrelationGroup] = field(default_factory=list)
    health_report: HealthReport | None = None


class Orchestrator:
    """Runs acquisition and diagnostic modules for a session, with cancellation."""

    def __init__(
        self,
        session_manager: SessionManager,
        event_bus: EventBus,
        *,
        logger: logging.Logger | None = None,
    ) -> None:
        self.session_manager = session_manager
        self.event_bus = event_bus
        self.logger = logger or get_logger()
        self._modules: list[DiagnosticModule] = []
        self._adapters: list[ProtocolAdapter] = []
        self._root_cause_engine = RootCauseEngine()
        self._health_scorer = HealthScorer()

    def register_module(self, module: DiagnosticModule) -> None:
        self._modules.append(module)

    def register_adapter(self, adapter: ProtocolAdapter) -> None:
        self._adapters.append(adapter)

    @property
    def modules(self) -> list[DiagnosticModule]:
        return list(self._modules)

    def find_adapter(self, source: str) -> ProtocolAdapter | None:
        for adapter in self._adapters:
            try:
                if adapter.can_handle(source):
                    return adapter
            except Exception:
                continue
        return None

    def progress_plan(self, *, acquire: bool = True) -> list[str]:
        steps = ["prepare"]
        if acquire:
            steps.append("acquire")
        steps.extend(module.name for module in self._modules)
        steps.extend(("root_cause", "correlate", "health"))
        return steps

    def run_session(
        self,
        session_id: str,
        cancel: CancellationToken | None = None,
        *,
        acquire: bool = True,
        metadata: dict[str, Any] | None = None,
        progress_callback: ProgressCallback | None = None,
    ) -> OrchestrationResult:
        session = self.session_manager.get(session_id)
        token = cancel or CancellationToken()
        if session.state != SessionState.CREATED:
            raise ValueError(f"Session must be in 'created' state, found {session.state.value}")
        self.session_manager.start(session_id)
        log_event(self.logger, logging.INFO, "session_started", session_id=session_id)
        reporter = _ProgressReporter(progress_callback, self.progress_plan(acquire=acquire))
        reporter.plan()
        module_results: dict[str, ModuleResult] = {}
        acquisition_results: dict[str, AcquisitionResult] = {}
        root_cause_findings: list[Finding] = []
        correlation_groups: list[CorrelationGroup] = []
        health_report: HealthReport | None = None
        try:
            reporter.running("prepare")
            token.raise_if_cancelled()
            context = DiagnosticContext(
                session_id=session_id,
                config=dict(session.config),
                cancel=token,
                logger=self.logger,
                metadata=dict(metadata or {}),
            )
            self._populate_existing_artifacts(session, context)
            reporter.completed(
                "prepare", f"{_plural(len(context.artifacts), 'artifact')} ready"
            )
            if acquire:
                targets = self._pending_acquisition_targets(session)
                if not targets:
                    reporter.skipped("acquire", "Using existing capture artifact(s)")
                else:
                    reporter.running("acquire")
                    acquisition_results = self._acquire_for_capture_points(session, context, token)
                    if acquisition_results:
                        if token.stop_requested and not any(
                            result.stats.bytes_received > 0
                            for result in acquisition_results.values()
                        ):
                            raise CancelledError("No capture data received before stop")
                        stopped_by_user = any(
                            result.stats.transport_stats.get("stopped_by_user")
                            for result in acquisition_results.values()
                        )
                        detail = f"{_plural(len(acquisition_results), 'capture')} acquired"
                        if stopped_by_user:
                            detail += " · stopped by user"
                        reporter.completed("acquire", detail)
                    else:
                        reporter.skipped("acquire", "No compatible acquisition adapter")
            token.raise_if_cancelled()
            for module in self._modules:
                token.raise_if_cancelled()
                reporter.running(module.name)
                result = module.analyze(context)
                module_results[module.name] = result
                self._merge_module_result(session, result)
                for event in sorted(result.events, key=lambda e: e.sort_key()):
                    self.event_bus.publish(event)
                session.findings.extend(result.findings)
                log_event(
                    self.logger,
                    logging.INFO,
                    "module_completed",
                    session_id=session_id,
                    module=module.name,
                    events=len(result.events),
                )
                reporter.completed(module.name, _module_detail(result))
            token.raise_if_cancelled()
            reporter.running("root_cause")
            decoder_outcomes = context.metadata.get("decoder_outcomes")
            root_cause_findings = self._root_cause_engine.analyze(
                session_id=session_id,
                events=list(session.events),
                capture_points=list(session.capture_points),
                comparison_findings=list(session.findings),
                decoder_outcomes=decoder_outcomes if decoder_outcomes else None,
                checks_completed=list(session.checks_completed),
                checks_not_analyzed=dict(session.checks_not_analyzed),
            )
            reporter.completed(
                "root_cause", f"{_plural(len(root_cause_findings), 'finding')}"
            )
            token.raise_if_cancelled()
            reporter.running("correlate")
            correlation_groups = correlate_events(
                list(session.events), tolerance_s=self._root_cause_engine.tolerance_s
            )
            reporter.completed(
                "correlate", f"{_plural(len(correlation_groups), 'group')}"
            )
            session.findings.extend(root_cause_findings)
            session.metrics["root_cause"] = {
                "engine_version": ROOT_CAUSE_VERSION,
                "rule_ids": [rule.rule_id for rule in self._root_cause_engine.rules],
                "finding_codes": [finding.hypothesis_code for finding in root_cause_findings],
                "correlation_group_ids": [group.group_id for group in correlation_groups],
            }
            token.raise_if_cancelled()
            reporter.running("health")
            health_report = self._health_scorer.score(
                session_id,
                list(session.events),
                checks_completed=list(session.checks_completed),
                checks_not_analyzed=dict(session.checks_not_analyzed),
                correlation_groups=correlation_groups,
                duration_seconds=self._observation_duration(session),
            )
            session.health_report = health_report
            token.raise_if_cancelled()
            reporter.completed(
                "health", f"score {health_report.overall_score:.1f} / 100"
            )
            self.session_manager.complete(session_id)
            log_event(self.logger, logging.INFO, "session_completed", session_id=session_id)
        except CancelledError:
            self.session_manager.cancel(session_id, reason="cancelled by user")
            reporter.cancelled_current("Cancelled by user")
            log_event(self.logger, logging.INFO, "session_cancelled", session_id=session_id)
        except Exception as exc:
            self.session_manager.fail(session_id, str(exc))
            reporter.failed_current(str(exc))
            log_event(self.logger, logging.ERROR, "session_failed", session_id=session_id, error=str(exc))
        reporter.finished(session.state.value)
        return OrchestrationResult(
            session=session,
            module_results=module_results,
            acquisition_results=acquisition_results,
            root_cause_findings=root_cause_findings,
            correlation_groups=correlation_groups,
            health_report=health_report,
        )

    def _populate_existing_artifacts(self, session: AnalysisSession, context: DiagnosticContext) -> None:
        for cp in session.capture_points:
            if cp.artifact_path and Path(cp.artifact_path).exists():
                context.artifacts.append(
                    CaptureArtifact(
                        capture_id=cp.capture_id,
                        role=cp.role.value,
                        path=Path(cp.artifact_path),
                        sha256=cp.artifact_sha256,
                        byte_count=cp.byte_count,
                        is_packet_preserving=True,
                        container_hint=cp.stream_metadata.get("container") if cp.stream_metadata else None,
                    )
                )
                context.capture_points.append(cp)

    @staticmethod
    def _pending_acquisition_targets(session: AnalysisSession) -> list[CapturePoint]:
        return [
            cp
            for cp in session.capture_points
            if not (cp.artifact_path and Path(cp.artifact_path).exists())
        ]

    def _acquire_for_capture_points(
        self,
        session: AnalysisSession,
        context: DiagnosticContext,
        token: CancellationToken,
    ) -> dict[str, AcquisitionResult]:
        results: dict[str, AcquisitionResult] = {}
        targets = self._pending_acquisition_targets(session)
        if not targets:
            return results
        options_cfg = session.config.get("acquisition", {})
        for cp in targets:
            token.raise_if_cancelled()
            source = cp.source_identifier or session.stream.source
            adapter = self.find_adapter(source)
            if adapter is None:
                cp.stream_metadata["acquisition_warning"] = "No adapter available for this source in this run"
                if cp not in context.capture_points:
                    context.capture_points.append(cp)
                continue
            options = AcquisitionOptions(
                source=source,
                allow_local=bool(options_cfg.get("allow_local", False)) or session.mode.value == "offline",
                capture_artifact=cp.artifact_path or options_cfg.get("capture_artifact"),
                connect_timeout=float(options_cfg.get("connect_timeout", 10.0)),
                read_timeout=float(options_cfg.get("read_timeout", 10.0)),
                total_timeout=options_cfg.get("total_timeout"),
                stall_threshold=float(options_cfg.get("stall_threshold", 3.0)),
                max_capture_bytes=options_cfg.get("max_capture_bytes"),
                max_duration=options_cfg.get("max_duration"),
                reconnect_attempts=int(options_cfg.get("reconnect_attempts", 0)),
                reconnect_delay=float(options_cfg.get("reconnect_delay", 1.0)),
                ffmpeg_path=options_cfg.get("ffmpeg_path", "ffmpeg"),
                ffprobe_path=options_cfg.get("ffprobe_path", "ffprobe"),
                run_seconds=options_cfg.get("run_seconds"),
                keep_media=bool(options_cfg.get("keep_media", False)),
                options=dict(options_cfg.get("adapter_options", {})),
            )
            result = adapter.acquire(options, token)
            results[cp.capture_id] = result
            self._apply_acquisition_result(session, cp, result)
            if result.artifact_path and Path(result.artifact_path).exists():
                context.artifacts.append(
                    CaptureArtifact(
                        capture_id=cp.capture_id,
                        role=cp.role.value,
                        path=Path(result.artifact_path),
                        sha256=result.stats.artifact_sha256,
                        byte_count=result.stats.bytes_received,
                        is_packet_preserving=adapter.capabilities().supports_raw_bytes,
                        container_hint=result.media_container,
                    )
                )
            if cp not in context.capture_points:
                context.capture_points.append(cp)
        return results

    def _apply_acquisition_result(
        self,
        session: AnalysisSession,
        cp: CapturePoint,
        result: AcquisitionResult,
    ) -> None:
        stats = result.stats
        cp.start_time = cp.start_time or stats.start_time
        cp.end_time = cp.end_time or stats.end_time or utc_now()
        cp.byte_count = stats.bytes_received
        cp.packet_count = stats.packet_count or 0
        cp.artifact_path = result.artifact_path or cp.artifact_path
        cp.artifact_sha256 = stats.artifact_sha256
        cp.capture_drops = dict(stats.capture_drops)
        cp.capture_method = f"{result.adapter_name or 'adapter'}:{result.protocol}"
        cp.protocol = result.protocol or cp.protocol
        cp.stream_metadata = {
            **cp.stream_metadata,
            "acquisition": stats.to_dict(),
            "media_container": result.media_container,
            "warnings": list(result.warnings),
        }
        self.session_manager.sync_capture_metadata(session.session_id, cp)

    @staticmethod
    def _observation_duration(session: AnalysisSession) -> float | None:
        capture_durations = [
            cp.duration for cp in session.capture_points if cp.duration is not None
        ]
        if capture_durations:
            return max(capture_durations)
        for key in ("duration_seconds", "media_duration_seconds"):
            value = session.metrics.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0:
                return float(value)
        return session.duration

    @staticmethod
    def _merge_module_result(session: AnalysisSession, result: ModuleResult) -> None:
        session.events.extend(result.events)
        session.events.sort(key=lambda e: e.sort_key())
        session.metrics.update(result.metrics)
        for check in result.checks_completed:
            if check not in session.checks_completed:
                session.checks_completed.append(check)
        for check, reason in result.checks_not_analyzed.items():
            session.checks_not_analyzed[check] = reason
