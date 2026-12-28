from __future__ import annotations

from core.analyzers.mpegts import TSAnalyzer
from core.analyzers.mpegts.packet_parser import PCRSample
from core.analyzers.mpegts.pes import PESHeader
from core.analyzers.mpegts.timestamps import (
    PTS_MAX,
    TimestampAnalyzer,
    TimestampConfig,
    classify_stream_type,
)


def _pes(pid: int, pts: int | None, dts: int | None = None, stream_id: int = 0xE0) -> PESHeader:
    return PESHeader(pid=pid, stream_id=stream_id, offset=0, packet_index=0, pes_packet_length=0, pts=pts, dts=dts)


def _pcr(raw: int) -> PCRSample:
    return PCRSample(base=raw // 300, extension=raw % 300, raw=raw)


def test_pts_gap_detected_with_threshold():
    ts = TimestampAnalyzer(TimestampConfig(pts_gap_seconds=0.5))
    ts.feed_pes(_pes(0x100, 90_000))
    ts.feed_pes(_pes(0x100, 90_000 + 90_000 * 2))  # 2 second jump
    assert ts.stats["pts_gap_events"] == 1
    issue = ts.issues[0]
    assert issue.kind == "pts_gap"
    assert issue.delta_seconds == 2.0
    assert "threshold" in issue.detail


def test_pts_gap_below_threshold_not_reported():
    ts = TimestampAnalyzer(TimestampConfig(pts_gap_seconds=0.5))
    ts.feed_pes(_pes(0x100, 90_000))
    ts.feed_pes(_pes(0x100, 90_000 + 36_000))
    assert ts.issues == []


def test_pts_backward_detected_and_rebaselined():
    ts = TimestampAnalyzer()
    ts.feed_pes(_pes(0x100, 900_000))
    ts.feed_pes(_pes(0x100, 800_000))
    assert ts.stats["pts_backward_events"] == 1
    issue = ts.issues[0]
    assert issue.kind == "pts_backward"
    assert issue.delta_seconds < 0
    ts.feed_pes(_pes(0x100, 800_000 + 36_000))
    assert ts.stats["pts_gap_events"] == 0
    assert ts.stats["pts_backward_events"] == 1


def test_pts_wraparound_is_not_gap_or_backward():
    ts = TimestampAnalyzer(TimestampConfig(pts_gap_seconds=0.5))
    almost_max = PTS_MAX - 9000
    ts.feed_pes(_pes(0x100, almost_max))
    ts.feed_pes(_pes(0x100, 9000))
    assert ts.stats["pts_wrap_events"] == 1
    assert ts.stats["pts_backward_events"] == 0
    assert ts.stats["pts_gap_events"] == 0
    assert ts.issues[0].kind == "pts_wrap"
    assert abs(ts.issues[0].delta_seconds - 0.2) < 1e-9
    # Continue across wrap normally, still no errors
    ts.feed_pes(_pes(0x100, 9000 + 36_000))
    assert ts.stats["pts_gap_events"] == 0
    assert ts.wrap_counts[0x100] == 1


def test_pts_gap_detection_after_wrap_uses_unwrapped_time():
    ts = TimestampAnalyzer(TimestampConfig(pts_gap_seconds=0.5))
    ts.feed_pes(_pes(0x100, PTS_MAX - 9000))
    ts.feed_pes(_pes(0x100, 9000))
    # 0.2s later baseline; then 2.2s later across wrap -> gap
    ts.feed_pes(_pes(0x100, 9000 + int(90_000 * 2.2)))
    assert ts.stats["pts_gap_events"] == 1
    assert any(i.kind == "pts_gap" and i.delta_seconds and abs(i.delta_seconds - 2.2) < 1e-6 for i in ts.issues)


def test_dts_after_pts_detected():
    ts = TimestampAnalyzer(TimestampConfig(dts_after_pts_tolerance_seconds=0.1))
    ts.feed_pes(_pes(0x100, pts=90_000, dts=90_000 + 18_000))  # DTS 0.2s after PTS
    assert ts.stats["dts_after_pts_events"] == 1
    assert ts.issues[0].kind == "dts_after_pts"


def test_normal_dts_before_pts_not_reported():
    ts = TimestampAnalyzer()
    ts.feed_pes(_pes(0x100, pts=90_000, dts=88_200))
    assert ts.issues == []


def test_pcr_gap_and_backward_detected():
    ts = TimestampAnalyzer(TimestampConfig(pcr_gap_seconds=1.0))
    ts.feed_pcr(0x100, _pcr(27_000_000))
    ts.feed_pcr(0x100, _pcr(27_000_000 + 27_000_000 * 3))
    assert ts.stats["pcr_gap_events"] == 1
    assert abs(ts.issues[0].delta_seconds - 3.0) < 1e-9

    ts2 = TimestampAnalyzer(TimestampConfig(pcr_gap_seconds=1.0))
    ts2.feed_pcr(0x100, _pcr(27_000_000 * 5))
    ts2.feed_pcr(0x100, _pcr(27_000_000 * 1))
    assert ts2.stats["pcr_backward_events"] == 1
    assert ts2.stats["pcr_gap_events"] == 0


def test_pcr_wraparound_not_backward():
    ts = TimestampAnalyzer(TimestampConfig(pcr_gap_seconds=1.0))
    period = (1 << 33) * 300
    ts.feed_pcr(0x100, _pcr(period - 27_000_000 // 10))
    ts.feed_pcr(0x100, _pcr(27_000_000 // 10))
    assert ts.stats["pcr_backward_events"] == 0
    assert ts.stats["pcr_gap_events"] == 0


def test_av_offset_detected_with_cooldown():
    ts = TimestampAnalyzer(TimestampConfig(av_offset_tolerance_seconds=0.5, av_offset_cooldown_seconds=5.0))
    ts.set_stream_types({0x100: 0x1B, 0x101: 0x0F})
    ts.feed_pes(_pes(0x100, 90_000, stream_id=0xE0))
    ts.feed_pes(_pes(0x101, 90_000 + 90_000 * 2, stream_id=0xC0))  # audio 2s ahead
    assert ts.stats["av_offset_events"] == 1
    issue = ts.issues[0]
    assert issue.kind == "av_offset"
    assert issue.delta_seconds == 2.0
    assert issue.extra["audio_pid"] == 0x101 and issue.extra["video_pid"] == 0x100

    # Same media time window: subsequent packet should be suppressed by cooldown.
    ts.feed_pes(_pes(0x101, 90_000 + 90_000 * 2 + 36_000, stream_id=0xC0))
    assert ts.stats["av_offset_events"] == 1


def test_stream_types_audio_video_classification():
    assert classify_stream_type(0x1B) == "video"
    assert classify_stream_type(0x0F) == "audio"


def test_ts_analyzer_detects_pts_gap_in_stream():
    from tests.fixtures.ts_builder import TSBuilder

    builder = TSBuilder()
    builder.add_program_tables({1: 0x1000}, {1: (0x100, [(0x1B, 0x100)])})
    builder.add_pes(0x100, 0xE0, pts=90_000, payload=b"a" * 200)
    builder.add_pes(0x100, 0xE0, pts=90_000 + 90_000 * 3, payload=b"b" * 200)
    analyzer = TSAnalyzer(TimestampConfig(pts_gap_seconds=0.5))
    analyzer.feed(builder.bytes())
    result = analyzer.finalize()
    assert result.timestamp_summary["pts_gap_events"] == 1
    issue = result.timestamp_issues[0]
    assert issue.pid == 0x100 and issue.delta_seconds == 3.0
    assert issue.offset is not None and issue.packet_index is not None
