from __future__ import annotations

from typing import Any

from core.analyzers.media.decoder import analyze_pcm_silence, run_decode_check
from core.analyzers.media.frame_inspector import (
    AUDIO_FRAME_FIELDS,
    AudioTimelineAggregator,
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

AUDIO_DETECTOR = "diagnostics.audio"
AUDIO_VERSION = "1.0.0"


class AudioDiagnosticsModule(DiagnosticModule):
    """Audio frame timestamps, decoded PCM silence, and decoder errors.

    Each observation is recorded separately: timestamp gaps are container/frame
    timing, PCM silence is decoded audio level, and decoder errors are reports
    from the decoder. They are not conflated.
    """

    name = "media.audio"
    version = AUDIO_VERSION

    def analyze(self, context: DiagnosticContext) -> ModuleResult:
        result = ModuleResult()
        artifact = artifact_source(context)
        if artifact is None:
            result.checks_not_analyzed["audio.analysis"] = "No capture artifact is available"
            return result
        cfg = section_config(context, "audio")
        gap_threshold = float(cfg.get("gap_threshold_s", 0.25))
        silence_threshold = float(cfg.get("silence_threshold_dbfs", -50.0))
        min_silence = float(cfg.get("min_silence_s", 0.5))
        window_ms = float(cfg.get("window_ms", 20.0))
        max_frames = int(cfg.get("max_frames", 20000))
        max_tracks = max(1, int(cfg.get("max_tracks", 4)))
        scan_timeout = float(cfg.get("scan_timeout_s", 60.0))
        decode_timeout = float(cfg.get("decoder_timeout_s", 60.0))
        max_events = max(1, int(cfg.get("max_gap_events_per_track", 10)))
        track_disappear_threshold = float(cfg.get("track_disappear_threshold_s", 2.0))
        try:
            probe = get_probe_result(context)
        except CancelledError:
            raise
        if probe is None:
            result.checks_not_analyzed["audio.analysis"] = "No capture artifact is available for probing"
            return result
        if not probe.ok:
            result.checks_not_analyzed["audio.analysis"] = f"Media probe failed: {probe.error or 'unknown error'}"
            return result
        audio_tracks = probe.audio_tracks()
        if not audio_tracks:
            result.checks_not_analyzed["audio.analysis"] = "No audio track was discovered by probing"
            return result
        if len(audio_tracks) > max_tracks:
            result.checks_not_analyzed["audio.additional_tracks"] = (
                f"{len(audio_tracks) - max_tracks} additional audio track(s) were not analyzed "
                f"(max_tracks={max_tracks})"
            )
        metrics_tracks: list[dict[str, Any]] = []
        for ordinal, track in enumerate(audio_tracks[:max_tracks]):
            context.cancel.raise_if_cancelled()
            label = f"audio:{track.index}"
            track_metrics: dict[str, Any] = {
                "stream_index": track.index,
                "codec": track.codec,
                "sample_rate": track.sample_rate,
                "channels": track.channels,
                "bit_rate": track.bit_rate,
            }
            # --- Frame timestamps / gaps -------------------------------------
            aggregator = AudioTimelineAggregator(
                sample_rate=track.sample_rate, gap_threshold_s=gap_threshold
            )
            scan = scan_ffprobe_records(
                artifact.path,
                entry="frame",
                fields=AUDIO_FRAME_FIELDS,
                select_streams=f"a:{ordinal}",
                ffprobe_path=ffprobe_path(context),
                cancel=context.cancel,
                timeout=scan_timeout,
                max_records=max_frames,
                on_record=aggregator.add,
            )
            if scan.cancelled or context.cancel.cancelled:
                raise CancelledError("Audio frame scan cancelled")
            timeline = aggregator.finalize()
            key_gaps = f"audio.frame_gaps[stream {track.index}]"
            if scan.timed_out or scan.start_failed or scan.error:
                reason = scan.error or "Audio frame scan failed"
                result.checks_not_analyzed[key_gaps] = reason
            elif timeline.frame_count == 0:
                event = DiagnosticEvent.create(
                    session_id=context.session_id,
                    code=DiagnosticCode.MEDIA_AUDIO_TRACK_DISAPPEARED,
                    severity=Severity.WARNING,
                    description=(
                        f"Audio track {track.index} ({track.codec or 'unknown codec'}) was reported by "
                        "the probe but produced no decodable frame timestamps"
                    ),
                    detector=AUDIO_DETECTOR,
                    detector_version=AUDIO_VERSION,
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
                result.checks_not_analyzed[key_gaps] = "No audio frame records were observed"
            else:
                result.checks_completed.append(key_gaps)
                for gap in timeline.gaps[:max_events]:
                    event = DiagnosticEvent.create(
                        session_id=context.session_id,
                        code=DiagnosticCode.MEDIA_AUDIO_GAP,
                        severity=Severity.WARNING,
                        description=(
                            f"Audio frame timestamps on track {track.index} jumped by "
                            f"{gap['delta_s']:.3f} s between {gap['previous_timestamp']:.3f} s and "
                            f"{gap['next_timestamp']:.3f} s (threshold {gap_threshold:.3f} s)"
                        ),
                        detector=AUDIO_DETECTOR,
                        detector_version=AUDIO_VERSION,
                        start_time=gap["previous_timestamp"],
                        end_time=gap["next_timestamp"],
                        stream_index=track.index,
                        track=label,
                        evidence={
                            **gap,
                            "threshold_s": gap_threshold,
                            "codec": track.codec,
                            "tracks_analyzed": timeline.frame_count,
                            "scan_truncated": scan.truncated,
                            "gap_events_capped": timeline.gap_overflow or len(timeline.gaps) > max_events,
                            "method": "FFprobe audio frame timestamps (best_effort_timestamp_time fallback pts_time); frame timestamp gaps are not proof of packet loss",
                        },
                        confidence=0.95,
                    )
                    result.events.append(event)
                if scan.truncated:
                    result.checks_not_analyzed[f"{key_gaps}.full_coverage"] = (
                        f"Frame scan stopped at max_frames={max_frames}; later frames were not analyzed"
                    )
                expected_end = probe.expected_end_time(track)
                if (
                    expected_end is not None
                    and timeline.last_timestamp is not None
                    and expected_end - timeline.last_timestamp > track_disappear_threshold
                    and not scan.truncated
                ):
                    event = DiagnosticEvent.create(
                        session_id=context.session_id,
                        code=DiagnosticCode.MEDIA_AUDIO_TRACK_DISAPPEARED,
                        severity=Severity.WARNING,
                        description=(
                            f"Audio track {track.index} stopped producing frame timestamps at "
                            f"{timeline.last_timestamp:.3f} s, about "
                            f"{expected_end - timeline.last_timestamp:.3f} s before the expected end "
                            f"{expected_end:.3f} s"
                        ),
                        detector=AUDIO_DETECTOR,
                        detector_version=AUDIO_VERSION,
                        start_time=timeline.last_timestamp,
                        end_time=expected_end,
                        stream_index=track.index,
                        track=label,
                        evidence={
                            "last_frame_timestamp": timeline.last_timestamp,
                            "expected_end_time": expected_end,
                            "probe_track_duration": track.duration,
                            "probe_track_start_time": track.start_time,
                            "threshold_s": track_disappear_threshold,
                            "frame_count": timeline.frame_count,
                            "caveat": "Capture truncation or intentional trimming can produce the same pattern",
                            "method": "probe expected end compared with last observed audio frame timestamp",
                        },
                        confidence=0.6,
                    )
                    result.events.append(event)
            track_metrics["frame_count"] = timeline.frame_count
            track_metrics["frame_span_s"] = timeline.span_s
            track_metrics["gap_count"] = len(timeline.gaps)
            track_metrics["max_gap_s"] = timeline.max_gap_s
            track_metrics["backward_count"] = timeline.backward_count
            track_metrics["missing_timestamp_frames"] = timeline.missing_timestamp_frames
            track_metrics["frame_scan_truncated"] = scan.truncated
            # --- Decoder error capture ---------------------------------------
            key_decode = f"audio.decoder_errors[stream {track.index}]"
            decode = run_decode_check(
                artifact.path,
                ffmpeg_path=ffmpeg_path(context),
                stream_selector=f"0:a:{ordinal}",
                cancel=context.cancel,
                timeout=decode_timeout,
            )
            if decode.cancelled or context.cancel.cancelled:
                raise CancelledError("Audio decode check cancelled")
            track_metrics["decode_error_count"] = decode.error_count
            track_metrics["decode_returncode"] = decode.returncode
            if decode.start_failed or decode.timed_out or (decode.error and not decode.completed):
                reason = decode.error or "Audio decoder check failed"
                result.checks_not_analyzed[key_decode] = reason
            else:
                result.checks_completed.append(key_decode)
                if decode.has_decoder_errors:
                    event = DiagnosticEvent.create(
                        session_id=context.session_id,
                        code=DiagnosticCode.MEDIA_AUDIO_DECODE_ERROR,
                        severity=Severity.ERROR,
                        description=(
                            f"Audio decoder reported {decode.error_count} error line(s) while decoding "
                            f"track {track.index} ({track.codec or 'unknown codec'})"
                        ),
                        detector=AUDIO_DETECTOR,
                        detector_version=AUDIO_VERSION,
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
            # --- Decoded PCM silence -----------------------------------------
            key_silence = f"audio.silence[stream {track.index}]"
            pcm_cfg: dict[str, Any] = {
                "sample_rate": track.sample_rate or int(cfg.get("pcm_fallback_sample_rate", 48000)),
            }
            pcm_max_seconds = cfg.get("max_pcm_seconds")
            pcm_max_bytes = cfg.get("max_pcm_bytes", 32 * 1024 * 1024)
            pcm_timeout = float(cfg.get("pcm_timeout_s", decode_timeout))
            pcm = analyze_pcm_silence(
                artifact.path,
                ffmpeg_path=ffmpeg_path(context),
                stream_selector=f"0:a:{ordinal}",
                sample_rate=int(pcm_cfg["sample_rate"]),
                threshold_dbfs=silence_threshold,
                min_silence_s=min_silence,
                window_ms=window_ms,
                max_seconds=float(pcm_max_seconds) if pcm_max_seconds is not None else None,
                max_pcm_bytes=int(pcm_max_bytes) if pcm_max_bytes is not None else None,
                timeout=pcm_timeout,
                cancel=context.cancel,
            )
            if pcm.cancelled or context.cancel.cancelled:
                raise CancelledError("Audio PCM analysis cancelled")
            track_metrics["decoded_duration_s"] = pcm.decoded_duration_s
            track_metrics["pcm_windows"] = pcm.windows_total
            track_metrics["pcm_silent_windows"] = pcm.silent_windows
            track_metrics["pcm_silence_interval_count"] = len(pcm.silence_intervals)
            track_metrics["pcm_truncated"] = pcm.truncated
            if pcm.start_failed or pcm.timed_out or pcm.error or pcm.windows_total == 0:
                reason = pcm.error or ("PCM analysis timed out" if pcm.timed_out else "No PCM windows decoded")
                result.checks_not_analyzed[key_silence] = reason
            else:
                result.checks_completed.append(key_silence)
                timeline_offset = track.start_time if track.start_time is not None else 0.0
                for interval in pcm.silence_intervals[:max_events]:
                    start_abs = timeline_offset + interval.start_time
                    end_abs = timeline_offset + interval.end_time
                    event = DiagnosticEvent.create(
                        session_id=context.session_id,
                        code=DiagnosticCode.MEDIA_AUDIO_SILENCE,
                        severity=Severity.WARNING,
                        description=(
                            f"Decoded audio on track {track.index} was near-silent for "
                            f"{interval.duration_s:.3f} s starting at {interval.start_time:.3f} s "
                            f"relative to audio decode start (RMS threshold {silence_threshold:.1f} dBFS)"
                        ),
                        detector=AUDIO_DETECTOR,
                        detector_version=AUDIO_VERSION,
                        start_time=start_abs,
                        end_time=end_abs,
                        stream_index=track.index,
                        track=label,
                        evidence={
                            **interval.to_dict(),
                            "start_time_relative_to_audio_decode_start": interval.start_time,
                            "end_time_relative_to_audio_decode_start": interval.end_time,
                            "timeline_offset_added_s": timeline_offset,
                            "threshold_dbfs": silence_threshold,
                            "sample_rate_decoded": pcm.sample_rate,
                            "channels_decoded": pcm.channels_decoded,
                            "window_ms": pcm.window_ms,
                            "decoded_duration_s": pcm.decoded_duration_s,
                            "coverage_notes": pcm.coverage_notes(),
                            "caveat": "Silence is measured from decoded PCM; it is distinct from missing audio packets or timestamp gaps and can be intentional content",
                            "method": "ffmpeg decode to mono s16le PCM, per-window RMS in dBFS",
                        },
                        confidence=0.9,
                    )
                    result.events.append(event)
                if pcm.intervals_truncated:
                    result.checks_not_analyzed[f"{key_silence}.full_coverage"] = (
                        "Silence interval list reached max_intervals; later intervals were not reported"
                    )
                if pcm.truncated or pcm.timed_out:
                    result.checks_not_analyzed[f"{key_silence}.full_coverage"] = "; ".join(pcm.coverage_notes())
            metrics_tracks.append(track_metrics)
        result.metrics = {"audio_tracks": metrics_tracks}
        return result
