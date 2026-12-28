from __future__ import annotations

from typing import Any

from core.analyzers.media.ffprobe import ProbeResult, probe_media
from core.diagnostics.base import CaptureArtifact, DiagnosticContext, DiagnosticModule, ModuleResult
from core.models.codes import DiagnosticCode
from core.models.diagnostic_event import DiagnosticEvent, Severity
from core.utils.subprocess import CancelledError
from core.utils.validation import redact_text

PROBE_DETECTOR = "diagnostics.media_probe"
PROBE_VERSION = "1.0.0"


def section_config(context: DiagnosticContext, section: str) -> dict[str, Any]:
    value = context.config.get(section)
    return value if isinstance(value, dict) else {}


def ffmpeg_path(context: DiagnosticContext) -> str:
    value = section_config(context, "media").get("ffmpeg_path")
    if isinstance(value, str) and value:
        return value
    value = section_config(context, "acquisition").get("ffmpeg_path")
    return value if isinstance(value, str) and value else "ffmpeg"


def ffprobe_path(context: DiagnosticContext) -> str:
    value = section_config(context, "media").get("ffprobe_path")
    if isinstance(value, str) and value:
        return value
    value = section_config(context, "acquisition").get("ffprobe_path")
    return value if isinstance(value, str) and value else "ffprobe"


def artifact_source(context: DiagnosticContext) -> CaptureArtifact | None:
    return context.primary_artifact()


def get_probe_result(context: DiagnosticContext, *, timeout: float | None = None) -> ProbeResult | None:
    cached = context.metadata.get("_media_probe_result")
    if isinstance(cached, ProbeResult):
        return cached
    artifact = artifact_source(context)
    if artifact is None:
        return None
    cfg = section_config(context, "media")
    probe_timeout = timeout if timeout is not None else float(cfg.get("probe_timeout_s", 30.0))
    result = probe_media(
        artifact.path,
        ffprobe_path=ffprobe_path(context),
        cancel=context.cancel,
        timeout=probe_timeout,
    )
    if result.cancelled or context.cancel.cancelled:
        raise CancelledError("Probe cancelled")
    context.metadata["_media_probe_result"] = result
    context.metadata["media_probe"] = result.to_summary()
    return result


def track_kind_label(track_kind: str) -> str:
    return track_kind


class MediaProbeModule(DiagnosticModule):
    """FFprobe metadata extraction and track discovery."""

    name = "media.probe"
    version = PROBE_VERSION

    def analyze(self, context: DiagnosticContext) -> ModuleResult:
        result = ModuleResult()
        artifact = artifact_source(context)
        if artifact is None:
            result.checks_not_analyzed["media.probe"] = "No capture artifact is available for probing"
            return result
        try:
            probe = get_probe_result(context)
        except CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - reported as evidence
            result.checks_not_analyzed["media.probe"] = redact_text(f"Probe setup failed: {exc}")
            return result
        assert probe is not None
        if not probe.ok:
            message = probe.error or "FFprobe could not probe the capture"
            result.checks_not_analyzed["media.probe"] = message
            if probe.timed_out:
                message = "FFprobe timed out while probing the capture"
            event = DiagnosticEvent.create(
                session_id=context.session_id,
                code=DiagnosticCode.MEDIA_PROBE_ERROR,
                severity=Severity.ERROR,
                description=f"Media probe failed: {message}",
                detector=PROBE_DETECTOR,
                detector_version=PROBE_VERSION,
                track="container",
                evidence={
                    **probe.to_summary(),
                    "artifact_path": redact_text(str(artifact.path)),
                    "method": "ffprobe metadata extraction",
                },
                confidence=0.95,
            )
            result.events.append(event)
            result.metrics = {"probe_ok": False, "probe_error": message}
            return result
        source_identifier = context.metadata.get("source_identifier") or artifact.path.name
        detected_protocol = context.metadata.get("protocol")
        stream_info = probe.to_stream_info(
            source_identifier=str(source_identifier),
            detected_protocol=str(detected_protocol) if detected_protocol else artifact.container_hint,
        )
        context.stream_info = stream_info
        track_counts: dict[str, int] = {}
        for track in probe.tracks:
            track_counts[track.kind.value] = track_counts.get(track.kind.value, 0) + 1
        summary = probe.to_summary()
        evidence = {
            **summary,
            "artifact_path": redact_text(str(artifact.path)),
            "artifact_sha256": artifact.sha256,
            "artifact_bytes": artifact.byte_count,
            "track_counts": track_counts,
            "warnings": list(probe.warnings),
            "method": "ffprobe -show_format -show_streams -show_programs",
        }
        event = DiagnosticEvent.create(
            session_id=context.session_id,
            code=DiagnosticCode.MEDIA_TRACK_DISCOVERY,
            severity=Severity.INFO,
            description=(
                f"Discovered {len(probe.tracks)} track(s) in container "
                f"'{probe.format_name or 'unknown'}'"
                + (f"; duration {probe.duration_seconds:.3f} s" if probe.duration_seconds is not None else "")
            ),
            detector=PROBE_DETECTOR,
            detector_version=PROBE_VERSION,
            track="container",
            evidence=evidence,
            confidence=1.0,
        )
        result.events.append(event)
        result.checks_completed.extend(["media.probe", "media.track_discovery"])
        result.metrics = {
            "probe_ok": True,
            "container_format": probe.format_name,
            "format_long_name": probe.format_long_name,
            "duration_seconds": probe.duration_seconds,
            "start_time": probe.start_time,
            "bit_rate": probe.bit_rate,
            "track_count": len(probe.tracks),
            "track_counts": track_counts,
            "ffprobe_version": probe.tool_version,
            "warnings": list(probe.warnings),
        }
        return result
