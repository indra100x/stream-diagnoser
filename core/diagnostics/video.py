from __future__ import annotations

from typing import Any

from core.analyzers.media.decoder import run_decode_check
from core.analyzers.media.frame_inspector import (
    VIDEO_FRAME_FIELDS,
    VideoTimelineAggregator,
    scan_ffprobe_records,
)
from core.diagnostics.base import DiagnosticContext, DiagnosticModule, ModuleResult
from core.diagnostics.media import (
    artifact_source,
    ffmpeg_path,
    ffprobe_path,
    get_probe_result,
    section_config,
)
from core.models.codes import DiagnosticCode
from core.models.diagnostic_event import DiagnosticEvent, Severity
from core.utils.subprocess import CancelledError

VIDEO_DETECTOR = "diagnostics.video"
VIDEO_VERSION = "1.0.0"


class VideoDiagnosticsModule(DiagnosticModule):
    """Video frame timestamp gaps, frame rate, resolution transitions, decoder errors."""

    name = "media.video"
    version = VIDEO_VERSION

    def analyze(self, context: DiagnosticContext) -> ModuleResult:
        result = ModuleResult()
        artifact = artifact_source(context)
        if artifact is None:
            result.checks_not_analyzed["video.analysis"] = "No capture artifact is available"
            return result
        cfg = section_config(context, "video")
        gap_threshold = float(cfg.get("gap_threshold_s", 0.5))
        max_frames = int(cfg.get("max_frames", 20000))
        max_tracks = max(1, int(cfg.get("max_tracks", 4)))
        scan_timeout = float(cfg.get("scan_timeout_s", 60.0))
        decode_timeout = float(cfg.get("decoder_timeout_s", 60.0))
        max_events = max(1, int(cfg.get("max_events_per_track", 10)))
        min_fps_duration = float(cfg.get("min_frame_rate_duration_s", 1.0))
        fps_deviation = float(cfg.get("frame_rate_deviation_threshold", 0.2))
        disappear_threshold = float(cfg.get("track_disappear_threshold_s", 2.0))
        try:
            probe = get_probe_result(context)
        except CancelledError:
            raise
        if probe is None:
            result.checks_not_analyzed["video.analysis"] = "No capture artifact is available for probing"
            return result
        if not probe.ok:
            result.checks_not_analyzed["video.analysis"] = f"Media probe failed: {probe.error or 'unknown error'}"
            return result
        video_tracks = probe.video_tracks()
        if not video_tracks:
            result.checks_not_analyzed["video.analysis"] = "No video track was discovered by probing"
            return result
        if len(video_tracks) > max_tracks:
            result.checks_not_analyzed["video.additional_tracks"] = (
                f"{len(video_tracks) - max_tracks} additional video track(s) were not analyzed "
                f"(max_tracks={max_tracks})"
            )
        metrics_tracks: list[dict[str, Any]] = []
        for ordinal, track in enumerate(video_tracks[:max_tracks]):
            context.cancel.raise_if_cancelled()
            label = f"video:{track.index}"
            track_metrics: dict[str, Any] = {
                "stream_index": track.index,
                "codec": track.codec,
                "nominal_frame_rate": track.frame_rate,
                "declared_width": track.width,
                "declared_height": track.height,
            }
            aggregator = VideoTimelineAggregator(
                gap_threshold_s=gap_threshold, max_gaps=50,
                max_resolution_changes=int(cfg.get("max_resolution_changes", 20)),
            )
            scan = scan_ffprobe_records(
                artifact.path,
                entry="frame",
                fields=VIDEO_FRAME_FIELDS,
                select_streams=f"v:{ordinal}",
                ffprobe_path=ffprobe_path(context),
                cancel=context.cancel,
                timeout=scan_timeout,
                max_records=max_frames,
                on_record=aggregator.add,
            )
            if scan.cancelled or context.cancel.cancelled:
                raise CancelledError("Video frame scan cancelled")
            timeline = aggregator.finalize()
            key_gaps = f"video.frame_gaps[stream {track.index}]"
            if scan.timed_out or scan.start_failed or scan.error:
                result.checks_not_analyzed[key_gaps] = scan.error or "Video frame scan failed"
            elif timeline.frame_count == 0:
                event = DiagnosticEvent.create(
                    session_id=context.session_id,
                    code=DiagnosticCode.MEDIA_VIDEO_TRACK_DISAPPEARED,
                    severity=Severity.WARNING,
                    description=(
                        f"Video track {track.index} ({track.codec or 'unknown codec'}) was reported by "
                        "the probe but produced no decodable frame timestamps"
                    ),
                    detector=VIDEO_DETECTOR,
                    detector_version=VIDEO_VERSION,
                    stream_index=track.index,
                    track=label,
                    evidence={
                        "probe_track_present": True,
                        "frame_count": 0,
                        "missing_timestamp_frames": timeline.missing_timestamp_frames,
                        "scan": scan.to_dict(),
                        "method": "ffprobe frame timestamps",
                    },
                    confidence=0.8,
                )
                result.events.append(event)
                result.checks_not_analyzed[key_gaps] = "No video frame records were observed"
            else:
                result.checks_completed.append(key_gaps)
                for gap in timeline.gaps[:max_events]:
                    event = DiagnosticEvent.create(
                        session_id=context.session_id,
                        code=DiagnosticCode.MEDIA_VIDEO_FRAME_GAP,
                        severity=Severity.WARNING,
                        description=(
                            f"Video frame timestamps on track {track.index} jumped by "
                            f"{gap['delta_s']:.3f} s between {gap['previous_timestamp']:.3f} s and "
                            f"{gap['next_timestamp']:.3f} s (threshold {gap_threshold:.3f} s)"
                        ),
                        detector=VIDEO_DETECTOR,
                        detector_version=VIDEO_VERSION,
                        start_time=gap["previous_timestamp"],
                        end_time=gap["next_timestamp"],
                        stream_index=track.index,
                        track=label,
                        evidence={
                            **gap,
                            "threshold_s": gap_threshold,
                            "codec": track.codec,
                            "frames_analyzed": timeline.frame_count,
                            "scan_truncated": scan.truncated,
                            "gap_events_capped": timeline.gap_overflow or len(timeline.gaps) > max_events,
                            "method": "FFprobe video frame timestamps; frame timestamp gaps may reflect dropped frames, encoder behavior, or container timing",
                        },
                        confidence=0.95,
                    )
                    result.events.append(event)
                if scan.truncated:
                    result.checks_not_analyzed[f"{key_gaps}.full_coverage"] = (
                        f"Frame scan stopped at max_frames={max_frames}; later frames were not analyzed"
                    )
                # Frame rate anomaly
                key_fps = f"video.frame_rate[stream {track.index}]"
                nominal = track.frame_rate
                if nominal is None or nominal <= 0:
                    result.checks_not_analyzed[key_fps] = "Nominal frame rate was not reported by the probe"
                elif timeline.observed_fps is None or timeline.span_s < min_fps_duration:
                    result.checks_not_analyzed[key_fps] = (
                        f"Observed video span {timeline.span_s:.3f} s is shorter than the "
                        f"minimum {min_fps_duration:.3f} s for a frame-rate comparison"
                    )
                else:
                    deviation = abs(timeline.observed_fps - nominal) / nominal
                    if deviation >= fps_deviation:
                        event = DiagnosticEvent.create(
                            session_id=context.session_id,
                            code=DiagnosticCode.MEDIA_VIDEO_FRAME_RATE_ANOMALY,
                            severity=Severity.WARNING,
                            description=(
                                f"Observed video frame rate {timeline.observed_fps:.2f} fps on track "
                                f"{track.index} deviated from nominal {nominal:.2f} fps by "
                                f"{deviation * 100:.1f}% across {timeline.span_s:.3f} s"
                            ),
                            detector=VIDEO_DETECTOR,
                            detector_version=VIDEO_VERSION,
                            start_time=timeline.first_timestamp,
                            end_time=timeline.last_timestamp,
                            stream_index=track.index,
                            track=label,
                            evidence={
                                "observed_fps": timeline.observed_fps,
                                "nominal_fps": nominal,
                                "deviation_ratio": deviation,
                                "threshold_ratio": fps_deviation,
                                "frame_count": timeline.frame_count,
                                "span_s": timeline.span_s,
                                "gap_count": len(timeline.gaps),
                                "max_gap_s": timeline.max_gap_s,
                                "scan_truncated": scan.truncated,
                                "caveat": "An average frame-rate deviation can result from dropped frames, timestamp restamping, or encoder settings; it does not alone identify the cause",
                                "method": "decoded frame timestamps (best_effort_timestamp_time fallback pts_time) averaged over observed span",
                            },
                            confidence=0.8,
                        )
                        result.events.append(event)
                    if scan.truncated:
                        result.checks_not_analyzed[f"{key_fps}.full_coverage"] = (
                            f"Frame scan stopped at max_frames={max_frames}"
                        )
                    else:
                        result.checks_completed.append(key_fps)
                # Resolution changes
                key_res = f"video.resolution_changes[stream {track.index}]"
                result.checks_completed.append(key_res)
                for change in timeline.resolution_changes[:max_events]:
                    event = DiagnosticEvent.create(
                        session_id=context.session_id,
                        code=DiagnosticCode.MEDIA_VIDEO_RESOLUTION_CHANGE,
                        severity=Severity.WARNING,
                        description=(
                            f"Decoded video resolution changed on track {track.index} from "
                            f"{change['previous_width']}x{change['previous_height']} to "
                            f"{change['new_width']}x{change['new_height']} at frame "
                            f"{change['frame_index']} (media time {change['timestamp_s']:.3f} s)"
                        ),
                        detector=VIDEO_DETECTOR,
                        detector_version=VIDEO_VERSION,
                        start_time=change["timestamp_s"],
                        stream_index=track.index,
                        track=label,
                        evidence={
                            **change,
                            "frames_analyzed": timeline.frame_count,
                            "resolution_change_events_capped": timeline.resolution_change_overflow,
                            "method": "FFprobe decoded frame dimensions and timestamps",
                        },
                        confidence=0.95,
                    )
                    result.events.append(event)
                expected_end = probe.expected_end_time(track)
                if (
                    expected_end is not None
                    and timeline.last_timestamp is not None
                    and expected_end - timeline.last_timestamp > disappear_threshold
                    and not scan.truncated
                ):
                    event = DiagnosticEvent.create(
                        session_id=context.session_id,
                        code=DiagnosticCode.MEDIA_VIDEO_TRACK_DISAPPEARED,
                        severity=Severity.WARNING,
                        description=(
                            f"Video track {track.index} stopped producing frame timestamps at "
                            f"{timeline.last_timestamp:.3f} s, about "
                            f"{expected_end - timeline.last_timestamp:.3f} s before the expected end "
                            f"{expected_end:.3f} s"
                        ),
                        detector=VIDEO_DETECTOR,
                        detector_version=VIDEO_VERSION,
                        start_time=timeline.last_timestamp,
                        end_time=expected_end,
                        stream_index=track.index,
                        track=label,
                        evidence={
                            "last_frame_timestamp": timeline.last_timestamp,
                            "expected_end_time": expected_end,
                            "probe_track_duration": track.duration,
                            "probe_track_start_time": track.start_time,
                            "threshold_s": disappear_threshold,
                            "frame_count": timeline.frame_count,
                            "caveat": "Capture truncation or intentional trimming can produce the same pattern",
                            "method": "probe expected end compared with last observed video frame timestamp",
                        },
                        confidence=0.6,
                    )
                    result.events.append(event)
            # Decoder errors
            key_decode = f"video.decoder_errors[stream {track.index}]"
            decode = run_decode_check(
                artifact.path,
                ffmpeg_path=ffmpeg_path(context),
                stream_selector=f"0:v:{ordinal}",
                cancel=context.cancel,
                timeout=decode_timeout,
            )
            if decode.cancelled or context.cancel.cancelled:
                raise CancelledError("Video decode check cancelled")
            track_metrics["decode_error_count"] = decode.error_count
            track_metrics["decode_returncode"] = decode.returncode
            if decode.start_failed or decode.timed_out or (decode.error and not decode.completed):
                result.checks_not_analyzed[key_decode] = decode.error or "Video decoder check failed"
            else:
                result.checks_completed.append(key_decode)
                if decode.has_decoder_errors:
                    event = DiagnosticEvent.create(
                        session_id=context.session_id,
                        code=DiagnosticCode.MEDIA_VIDEO_DECODE_ERROR,
                        severity=Severity.ERROR,
                        description=(
                            f"Video decoder reported {decode.error_count} error line(s) while decoding "
                            f"track {track.index} ({track.codec or 'unknown codec'})"
                        ),
                        detector=VIDEO_DETECTOR,
                        detector_version=VIDEO_VERSION,
                        stream_index=track.index,
                        track=label,
                        evidence={
                            "errors": list(decode.errors),
                            "error_count": decode.error_count,
                            "returncode": decode.returncode,
                            "completed_without_error_exit": decode.completed,
                            "stderr_tail": decode.stderr_tail,
                            "command": decode.command,
                            "caveat": "Decoder error messages identify decoder-reported damage; they do not by themselves locate where damage occurred",
                            "method": "ffmpeg decode to null (-f null -)",
                        },
                        confidence=0.9,
                    )
                    result.events.append(event)
            track_metrics["frame_count"] = timeline.frame_count
            track_metrics["frame_span_s"] = timeline.span_s
            track_metrics["observed_fps"] = timeline.observed_fps
            track_metrics["gap_count"] = len(timeline.gaps)
            track_metrics["max_gap_s"] = timeline.max_gap_s
            track_metrics["backward_count"] = timeline.backward_count
            track_metrics["missing_timestamp_frames"] = timeline.missing_timestamp_frames
            track_metrics["resolution_change_count"] = len(timeline.resolution_changes)
            track_metrics["keyframe_count"] = timeline.keyframe_count
            track_metrics["picture_types"] = dict(timeline.picture_types)
            track_metrics["initial_width"] = timeline.initial_width
            track_metrics["initial_height"] = timeline.initial_height
            track_metrics["final_width"] = timeline.final_width
            track_metrics["final_height"] = timeline.final_height
            track_metrics["frame_scan_truncated"] = scan.truncated
            metrics_tracks.append(track_metrics)
        result.metrics = {"video_tracks": metrics_tracks}
        return result
