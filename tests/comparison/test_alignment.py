from __future__ import annotations

import pytest

from core.analyzers.mpegts import analyze_ts_bytes
from core.comparison import (
    AlignmentResult,
    align_hls_segments,
    align_media_timelines,
    align_rtp_packets,
    align_segment_lists,
    align_ts_packets,
    align_ts_results,
    align_ts_timestamps,
)
from core.models.finding import AlignmentQuality
from tests.fixtures.ts_builder import TSBuilder


def _ts_bytes(
    *,
    video_pid: int = 0x100,
    audio_pid: int = 0x101,
    pts_start_s: float = 1.0,
    payload_seed: int = 1,
    frames: int = 12,
    step_s: float = 0.2,
    prefix_packets: int = 0,
) -> bytes:
    builder = TSBuilder()
    for i in range(prefix_packets):
        builder.raw_packet(0x300, bytes([0xA0 + i]) + bytes([(j + i * 7) & 0xFF for j in range(180)]), pusi=True)
    total_bytes = 0
    builder.add_program_tables(
        {1: 0x1000},
        {1: (video_pid, [(0x1B, video_pid), (0x0F, audio_pid)])},
    )
    for i in range(frames):
        pts = int(round(90_000 * (pts_start_s + i * step_s)))
        for slot, pid, stream_id in ((0, video_pid, 0xE0), (1, audio_pid, 0xC0)):
            payload = bytes(
                [((0x7 + payload_seed * 13 + slot * 57 + i * 29 + j * 37) & 0xFF) for j in range(260)]
            )
            builder.add_pes(pid, stream_id, pts=pts, payload=payload)
        total_bytes += 1
    builder.add_null(1)
    return builder.bytes()


def test_align_ts_identical_streams_by_payload_fingerprints():
    data = _ts_bytes()
    a = analyze_ts_bytes(data)
    b = analyze_ts_bytes(data)
    result = align_ts_results(a, b, capture_a_id="src", capture_b_id="rx")
    assert result.method.startswith("mpegts_payload_fingerprints")
    assert result.quality == AlignmentQuality.PACKET_ALIGNED
    assert result.conclusive is True
    assert result.packet_offset == 0
    assert result.time_offset_s == pytest.approx(0.0, abs=1e-6)
    assert result.matched_anchors >= 8
    assert result.confidence > 0.7
    assert result.confidence_band.value in ("high", "medium")
    assert any("PID changes" in warning for warning in result.warnings)
    assert result.details["timestamp_alignment"]["quality"] == "timestamp_aligned"


def test_align_ts_payload_ignores_pid_and_continuity_rewrites_and_packet_insertion():
    a = analyze_ts_bytes(_ts_bytes())
    remapped = analyze_ts_bytes(_ts_bytes(video_pid=0x200, audio_pid=0x201))
    result = align_ts_packets(a, remapped)
    assert result.quality == AlignmentQuality.PACKET_ALIGNED
    assert result.packet_offset == 0
    assert result.matched_anchors >= 8
    inserted = analyze_ts_bytes(_ts_bytes(prefix_packets=1))
    shifted = align_ts_packets(a, inserted)
    assert shifted.quality == AlignmentQuality.PACKET_ALIGNED
    assert shifted.packet_offset == 1
    assert shifted.matched_anchors >= 8


def test_align_ts_remuxed_streams_fall_back_to_timestamp_alignment():
    source = analyze_ts_bytes(_ts_bytes(pts_start_s=1.0, payload_seed=1))
    receiver = analyze_ts_bytes(
        _ts_bytes(pts_start_s=6.0, payload_seed=2, video_pid=0x180, audio_pid=0x181)
    )
    packet_result = align_ts_packets(source, receiver)
    assert packet_result.quality == AlignmentQuality.INCONCLUSIVE
    assert any("remuxed" in reason or "transcoded" in reason for reason in packet_result.reasons)
    result = align_ts_results(source, receiver)
    assert result.quality == AlignmentQuality.TIMESTAMP_ALIGNED
    assert result.conclusive is True
    assert result.time_offset_s == pytest.approx(5.0, abs=1e-3)
    assert result.packet_offset is None
    assert result.matched_anchors >= 12
    assert any("No payload fingerprints matched" in warning for warning in result.warnings)
    assert "payload_alignment" in result.details


def test_align_ts_timestamps_inconclusive_for_unrelated_or_restamped_content():
    source = analyze_ts_bytes(_ts_bytes(pts_start_s=1.0, payload_seed=1))
    unrelated = analyze_ts_bytes(
        _ts_bytes(
            pts_start_s=20.0, payload_seed=9, frames=12, step_s=0.37,
            video_pid=0x180, audio_pid=0x181,
        )
    )
    # Timestamps share only the same spacing pattern, not matching absolute anchors.
    result = align_ts_results(source, unrelated)
    assert result.quality == AlignmentQuality.INCONCLUSIVE
    assert result.conclusive is False
    assert result.confidence == 0.0
    assert any("timestamp" in reason.lower() or "payload" in reason.lower() for reason in result.reasons)
    only_ts = align_ts_timestamps(source, unrelated)
    assert only_ts.quality == AlignmentQuality.INCONCLUSIVE
    assert only_ts.time_offset_s is None


def test_align_ts_timestamps_recovers_constant_offset_and_linear_drift():
    source = analyze_ts_bytes(_ts_bytes(pts_start_s=1.0, payload_seed=1))
    receiver = analyze_ts_bytes(_ts_bytes(pts_start_s=6.25, payload_seed=2))
    constant = align_ts_timestamps(source, receiver, tolerance_s=0.05)
    assert constant.quality == AlignmentQuality.TIMESTAMP_ALIGNED
    assert constant.time_offset_s == pytest.approx(5.25, abs=1e-3)
    assert constant.max_residual_s is not None and constant.max_residual_s <= 0.05

    a = [{"kind": "video", "pts_seconds": i * 0.5} for i in range(21)]
    b = [{"kind": "video", "pts_seconds": 5.0 + i * 0.5 * 1.01} for i in range(21)]
    drifted = align_media_timelines(a, b, tolerance_s=0.15)
    assert drifted.quality == AlignmentQuality.APPROXIMATE
    assert drifted.conclusive is True
    assert drifted.time_offset_s == pytest.approx(5.0, abs=0.02)
    assert drifted.drift_ratio == pytest.approx(0.01, abs=0.002)
    assert any("drift" in warning.lower() for warning in drifted.warnings)


def test_align_media_timelines_fallback_and_inconclusive():
    a = [{"kind": "audio", "pts": 0.0}, {"kind": "audio", "pts": 0.5}, {"kind": "audio", "pts": 1.0},
         {"kind": "audio", "pts": 1.5}, {"kind": "audio", "pts": 2.0}, {"kind": "audio", "pts": 2.5}]
    b = [{"kind": "audio", "pts_seconds": value + 2.0} for value in (0.0, 0.5, 1.0, 1.5, 2.0, 2.5)]
    result = align_media_timelines(a, b)
    assert result.quality == AlignmentQuality.TIMESTAMP_ALIGNED
    assert result.time_offset_s == pytest.approx(2.0)
    assert any("does not prove packet identity" in w for w in result.warnings)
    short = align_media_timelines(a[:2], b[:2])
    assert short.quality == AlignmentQuality.INCONCLUSIVE
    assert short.time_offset_s is None
    unrelated = [{"kind": "audio", "pts_seconds": value * 100} for value in (0.0, 0.5, 1.0, 1.5, 2.0, 2.5)]
    bad = align_media_timelines(a, unrelated)
    assert bad.quality == AlignmentQuality.INCONCLUSIVE


def test_align_hls_segments_by_hash_and_sequence_identity():
    seg_a = [
        {"sequence": 10, "start_time": 10.0, "duration": 2.0, "sha256": "hash-a"},
        {"sequence": 11, "start_time": 12.0, "duration": 2.0, "sha256": "hash-b"},
        {"sequence": 12, "start_time": 14.0, "duration": 2.0, "sha256": "hash-c"},
    ]
    seg_b = [
        {"sequence": 10, "start_time": 20.5, "duration": 2.0, "sha256": "hash-a"},
        {"sequence": 11, "start_time": 22.5, "duration": 2.0, "sha256": "hash-b"},
        {"sequence": 12, "start_time": 24.5, "duration": 2.0, "sha256": "hash-c"},
    ]
    hashed = align_hls_segments(seg_a, seg_b)
    assert hashed.quality == AlignmentQuality.PACKET_ALIGNED
    assert hashed.matched_anchors == 3
    assert hashed.time_offset_s == pytest.approx(10.5)
    assert hashed.max_residual_s == pytest.approx(0.0)
    assert hashed.details["hash_matches"] == 3

    # Remuxed segments: hashes differ, but sequences and durations are comparable.
    remuxed = [
        {"sequence": 10, "start_time": 20.5, "duration": 2.0, "sha256": "other-a"},
        {"sequence": 11, "start_time": 22.5, "duration": 2.0, "sha256": "other-b"},
        {"sequence": 12, "start_time": 24.5, "duration": 2.0, "sha256": "other-c"},
    ]
    sequenced = align_segment_lists(seg_a, remuxed)
    assert sequenced.quality == AlignmentQuality.TIMESTAMP_ALIGNED
    assert sequenced.time_offset_s == pytest.approx(10.5)
    assert any("hash" in warning.lower() and "without assuming" in warning.lower() for warning in sequenced.warnings)
    assert any("payload identity was not verified" in warning for warning in sequenced.warnings)
    strict = align_hls_segments(seg_a, remuxed, require_hash_match=True)
    assert strict.quality == AlignmentQuality.INCONCLUSIVE
    assert any("hash" in reason.lower() for reason in strict.reasons)

    disjoint = [{"sequence": 80, "start_time": 80.0, "duration": 2.0, "sha256": "zzz"}]
    none = align_hls_segments(seg_a, disjoint)
    assert none.quality == AlignmentQuality.INCONCLUSIVE
    assert any("sequence" in reason.lower() or "hash" in reason.lower() for reason in none.reasons)
    inconsistent = [
        {"sequence": 10, "start_time": 20.0, "duration": 2.0},
        {"sequence": 11, "start_time": 23.0, "duration": 2.0},
        {"sequence": 12, "start_time": 24.0, "duration": 2.0},
    ]
    unstable = align_hls_segments(seg_a, inconsistent, tolerance_s=0.25)
    assert unstable.quality == AlignmentQuality.INCONCLUSIVE
    assert any("offsets vary" in reason for reason in unstable.reasons)


def test_align_rtp_packets_by_sequence_and_arrival_time():
    a = [
        {"sequence_number": 100 + i, "timestamp": 1000 + i * 3000, "ssrc": 1, "arrival_time": 10.0 + i * 0.05}
        for i in range(10)
    ]
    b = [
        {"sequence_number": 500 + i, "timestamp": 9000 + i * 3000, "ssrc": 2, "arrival_time": 20.5 + i * 0.05}
        for i in range(10)
    ]
    result = align_rtp_packets(a, b)
    assert result.quality == AlignmentQuality.TIMESTAMP_ALIGNED
    assert result.packet_offset == 400
    assert result.time_offset_s == pytest.approx(10.5, abs=0.01)
    assert result.matched_anchors == 10
    assert any("SSRC differs" in warning for warning in result.warnings)
    assert result.max_residual_s is not None and result.max_residual_s < 0.01
    too_few = align_rtp_packets(a[:2], b[:2])
    assert too_few.quality == AlignmentQuality.INCONCLUSIVE
    reordered = [
        {"sequence_number": 500 + (i * 3) % 17, "timestamp": 9000, "arrival_time": 20.0}
        for i in range(10)
    ]
    bad = align_rtp_packets(a, reordered)
    assert bad.quality == AlignmentQuality.INCONCLUSIVE
    assert any("ratio" in reason.lower() or "anchors" in reason.lower() for reason in bad.reasons)


def test_alignment_result_serialization_and_conclusive_rule():
    result = AlignmentResult(
        capture_a_id="a", capture_b_id="b", method="test",
        quality=AlignmentQuality.APPROXIMATE, time_offset_s=2.0,
        matched_anchors=4, compared_anchors=5, confidence=0.6,
    )
    data = result.to_dict()
    assert data["quality"] == "approximate"
    assert data["confidence_band"] == "medium"
    assert data["conclusive"] is True
    weak = AlignmentResult(capture_a_id="a", capture_b_id="b", method="test", confidence=0.3)
    assert weak.conclusive is False
