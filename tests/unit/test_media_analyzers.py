from __future__ import annotations

import pytest

from core.analyzers.media.decoder import (
    analyze_pcm_silence,
    build_decode_command,
    run_decode_check,
)
from core.analyzers.media.ffprobe import probe_media
from core.analyzers.media.frame_inspector import (
    AUDIO_FRAME_FIELDS,
    PACKET_FIELDS,
    VIDEO_FRAME_FIELDS,
    AudioTimelineAggregator,
    BitrateAggregator,
    VideoTimelineAggregator,
    find_bitrate_changes,
    scan_ffprobe_records,
)
from core.utils.subprocess import CancellationToken
from tests.fixtures.media_generator import (
    ffmpeg_available,
    generate_media_fixtures,
    write_fake_script,
)

pytestmark = pytest.mark.skipif(not ffmpeg_available(), reason="ffmpeg/ffprobe not available")


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    return generate_media_fixtures(tmp_path_factory.mktemp("media_fixtures"))


def test_probe_media_extracts_stream_container_metadata(media):
    result = probe_media(media["clean_ts"])
    assert result.ok is True and result.error is None
    assert result.format_name == "mpegts"
    assert result.duration_seconds and result.duration_seconds > 2.5
    assert result.tool_version
    assert len(result.tracks) == 2
    video = result.track_by_index(0)
    audio = result.track_by_index(1)
    assert video is not None and video.kind.value == "video"
    assert video.codec == "h264" and video.width == 320 and video.height == 240
    assert video.frame_rate == 25.0
    assert audio is not None and audio.kind.value == "audio"
    assert audio.codec == "aac" and audio.sample_rate == 48000
    assert result.audio_tracks() and result.video_tracks()
    info = result.to_stream_info(source_identifier="https://example.com/live?token=secret")
    assert info.probed is True and len(info.tracks) == 2
    assert "secret" not in info.source_identifier
    summary = result.to_summary()
    assert summary["ok"] is True
    assert summary["container_format"] == "mpegts"
    assert summary["ffprobe_version"]
    assert len(summary["tracks"]) == 2
    assert result.expected_end_time(audio) is not None
    assert "container_format" not in result.streams_detail[0]  # detail is per-stream, sanitized


def test_probe_media_errors_and_cancellation(tmp_path):
    missing = probe_media(tmp_path / "does-not-exist.ts")
    assert missing.ok is False
    assert missing.error
    assert missing.command and all(isinstance(a, str) for a in missing.command)
    bad_tool = probe_media(tmp_path / "x.ts", ffprobe_path=str(tmp_path / "missing-ffprobe"))
    assert bad_tool.ok is False and "could not be started" in (bad_tool.error or "").lower()
    token = CancellationToken()
    token.cancel()
    cancelled = probe_media(tmp_path / "x.ts", cancel=token)
    assert cancelled.ok is False and cancelled.cancelled is True
    # Fake ffprobe returning non-JSON / timeout paths.
    bad_json = write_fake_script(tmp_path / "fake_badprobe.py", "print('not json')\n")
    res = probe_media(tmp_path / "x.ts", ffprobe_path=bad_json, tool_version="fake")
    assert res.ok is False and "json" in (res.error or "").lower()
    slow = write_fake_script(tmp_path / "fake_slowprobe.py", "import time\ntime.sleep(5)\nprint('{}')\n")
    timed = probe_media(tmp_path / "x.ts", ffprobe_path=slow, timeout=0.2, tool_version="fake")
    assert timed.ok is False and timed.timed_out is True and "timed out" in (timed.error or "").lower()


def test_decode_command_array_and_clean_decode(media):
    cmd = build_decode_command(media["clean_ts"], stream_selector="0:a:0")
    assert isinstance(cmd, list) and all(isinstance(a, str) for a in cmd)
    assert "-f" in cmd and "null" in cmd
    assert "0:a:0" in cmd and "shell" not in " ".join(cmd)
    result = run_decode_check(media["clean_ts"], timeout=30.0)
    assert result.completed is True, result.stderr_tail
    assert result.has_decoder_errors is False
    assert result.error_count == 0 and result.returncode == 0
    assert result.errors == []


def test_decode_check_captures_damaged_media_errors_without_claiming_clean(media):
    audio = run_decode_check(media["truncated_ts"], stream_selector="0:a:0", timeout=30.0)
    assert audio.completed is True
    assert audio.has_decoder_errors is True
    assert audio.error_count > 0
    assert audio.stderr_tail
    clean = run_decode_check(media["clean_ts"], timeout=30.0)
    assert clean.has_decoder_errors is False


def test_decode_check_redacts_stderr_and_handles_tools(tmp_path):
    fake = write_fake_script(
        tmp_path / "fake_ffmpeg.py",
        "import sys\n"
        "print('rtsp://user:pass@example.com/live?token=secret: error decoding packet', file=sys.stderr)\n"
        "sys.exit(1)\n",
    )
    result = run_decode_check("rtsp://example.com/live", ffmpeg_path=fake, timeout=5.0)
    assert result.returncode == 1 and result.has_decoder_errors is True
    text = " ".join(result.errors + [result.stderr_tail or ""])
    assert "user:pass" not in text and "secret" not in text and "REDACTED" in text
    missing = run_decode_check("x.ts", ffmpeg_path=str(tmp_path / "missing-ffmpeg"))
    assert missing.start_failed is True and "could not be started" in (missing.error or "").lower()
    token = CancellationToken()
    token.cancel()
    cancelled = run_decode_check(str(tmp_path / "x.ts"), cancel=token)
    assert cancelled.cancelled is True
    slow = write_fake_script(tmp_path / "fake_sleep_ffmpeg.py", "import time\ntime.sleep(5)\n")
    timed = run_decode_check("x.ts", ffmpeg_path=slow, timeout=0.2)
    assert timed.timed_out is True and "timed out" in (timed.error or "").lower()


def test_pcm_silence_analysis_detects_silence_separately_from_emitted_audio(media):
    silence = analyze_pcm_silence(media["silence_aac"], sample_rate=48000, min_silence_s=0.5)
    assert silence.error is None, silence.stderr_tail
    assert silence.reached_eof is True
    assert silence.decoded_duration_s > 1.8
    assert silence.windows_total > 50
    assert silence.silent_windows == silence.windows_total
    assert len(silence.silence_intervals) == 1
    interval = silence.silence_intervals[0]
    assert abs(interval.duration_s - silence.decoded_duration_s) < 0.05
    assert interval.mean_rms_dbfs <= -170.0

    clean = analyze_pcm_silence(media["clean_ts"], stream_selector="0:a:0", sample_rate=48000, min_silence_s=0.5)
    assert clean.error is None, clean.stderr_tail
    assert clean.decoded_duration_s > 2.5
    assert clean.silence_intervals == []
    assert clean.silent_windows < clean.windows_total

    short = analyze_pcm_silence(
        media["clean_ts"], stream_selector="0:a:0", sample_rate=48000, max_seconds=0.5,
        min_silence_s=0.5,
    )
    assert short.truncated is True
    assert short.decoded_duration_s <= 0.55
    assert any("limit" in n.lower() for n in short.coverage_notes())


def test_pcm_silence_timeout_cancel_and_missing_tool(tmp_path):
    token = CancellationToken()
    token.cancel()
    cancelled = analyze_pcm_silence(tmp_path / "x.ts", cancel=token)
    assert cancelled.cancelled is True and cancelled.decoded_samples == 0
    missing = analyze_pcm_silence(tmp_path / "x.ts", ffmpeg_path=str(tmp_path / "missing-ffmpeg"))
    assert missing.start_failed is True and "could not be started" in (missing.error or "").lower()
    slow = write_fake_script(tmp_path / "fake_silence_ffmpeg.py", "import time\ntime.sleep(5)\n")
    timed = analyze_pcm_silence(tmp_path / "x.ts", ffmpeg_path=slow, timeout=0.2)
    assert timed.timed_out is True
    assert "timed out" in (timed.error or "").lower()
    # Fake PCM stream containing a silent first 0.5 s then a loud tone.
    fake = write_fake_script(
        tmp_path / "fake_pcm_ffmpeg.py",
        "import sys, struct, math, time\n"
        "sr=48000\n"
        "silent=struct.pack('<%dh' % int(sr*0.5), *([0]*int(sr*0.5)))\n"
        "n=int(sr*0.5)\n"
        "tone=struct.pack('<%dh' % n, *[int(12000*math.sin(2*math.pi*440*i/sr)) for i in range(n)])\n"
        "sys.stdout.buffer.write(silent+tone)\n"
        "sys.stdout.buffer.flush()\n",
    )
    pcm = analyze_pcm_silence(
        tmp_path / "x.ts", ffmpeg_path=fake, sample_rate=48000, min_silence_s=0.3,
        threshold_dbfs=-50.0, window_ms=20.0, timeout=5.0,
    )
    assert pcm.error is None, pcm.stderr_tail
    assert pcm.decoded_samples == 48000
    assert pcm.windows_total == 50
    assert len(pcm.silence_intervals) == 1
    assert pcm.silence_intervals[0].start_time == 0.0
    assert abs(pcm.silence_intervals[0].end_time - 0.5) <= 0.02
    assert pcm.silence_intervals[0].mean_rms_dbfs <= -170.0
    assert pcm.silent_windows == 25


def test_record_scanner_streams_limits_and_handles_failures(media, tmp_path):
    scan = scan_ffprobe_records(
        media["clean_ts"], entry="frame", fields=AUDIO_FRAME_FIELDS,
        select_streams="a:0", collect_records=True, max_records=5, timeout=20.0,
    )
    assert scan.records_parsed == 3 or scan.records_parsed <= 5
    assert scan.records_seen <= 5
    assert scan.truncated is True
    assert len(scan.records) <= 5
    assert all("pts_time" in r or "best_effort_timestamp_time" in r for r in scan.records)
    assert scan.stderr_tail is None
    full = scan_ffprobe_records(
        media["clean_ts"], entry="frame", fields=VIDEO_FRAME_FIELDS,
        select_streams="v:0", collect_records=True, timeout=20.0,
    )
    assert full.records_parsed >= 25
    assert full.truncated is False and full.error is None
    missing = scan_ffprobe_records("x.ts", entry="frame", fields=VIDEO_FRAME_FIELDS,
                                   ffprobe_path=str(tmp_path / "nope"))
    assert missing.start_failed is True and "could not be started" in (missing.error or "").lower()
    token = CancellationToken()
    token.cancel()
    cancelled = scan_ffprobe_records(media["clean_ts"], entry="frame", fields=VIDEO_FRAME_FIELDS,
                                     cancel=token)
    assert cancelled.cancelled is True
    slow = write_fake_script(tmp_path / "fake_probe_slow.py", "import time\ntime.sleep(5)\n")
    timed = scan_ffprobe_records("x.ts", entry="frame", fields=VIDEO_FRAME_FIELDS,
                                 ffprobe_path=slow, timeout=0.2)
    assert timed.timed_out is True and "timed out" in (timed.error or "").lower()


def test_audio_timeline_aggregator_gap_backward_and_overflow():
    agg = AudioTimelineAggregator(sample_rate=48000, gap_threshold_s=0.25, max_gaps=2)
    for pts in (0.0, 0.021333, 0.042667, 2.0, 2.021333, 0.5, 4.5, 5.0):
        agg.add({"best_effort_timestamp_time": str(pts), "nb_samples": "1024"})
    result = agg.finalize()
    assert result.frame_count == 8
    assert result.frame_count == 8 and result.missing_timestamp_frames == 0
    assert len(result.gaps) == 2
    assert result.gap_overflow is True
    assert result.gaps[0]["previous_timestamp"] == 0.042667
    assert result.gaps[0]["next_timestamp"] == 2.0
    assert result.max_gap_s == 4.0
    assert result.backward_count == 1
    assert result.estimated_frame_duration_s is not None
    no_sample_rate = AudioTimelineAggregator(sample_rate=None)
    no_sample_rate.add({"best_effort_timestamp_time": "1.0", "pkt_duration_time": "0.02"})
    no_sample_rate.add({"pts_time": "1.5", "pkt_duration_time": "0.02"})
    no_sample_rate.add({"nb_samples": "1024"})
    out = no_sample_rate.finalize()
    assert out.frame_count == 2 and out.missing_timestamp_frames == 1
    assert len(out.gaps) == 1 and out.last_frame_duration_s == 0.02


def test_video_timeline_aggregator_gap_fps_resolution_keyframes():
    records = []
    ts = 0.0
    for i in range(50):
        if i == 20:
            ts += 1.0
        width, height = (320, 240) if i < 30 else (640, 360)
        records.append({
            "best_effort_timestamp_time": str(ts),
            "width": str(width), "height": str(height),
            "key_frame": "1" if i % 25 == 0 else "0",
            "pict_type": "I" if i % 25 == 0 else "P",
        })
        ts += 0.04
    agg = VideoTimelineAggregator(gap_threshold_s=0.5)
    for record in records:
        agg.add(record)
    result = agg.finalize()
    assert result.frame_count == 50
    assert len(result.gaps) == 1
    assert result.gaps[0]["delta_s"] == 1.04
    assert len(result.resolution_changes) == 1
    change = result.resolution_changes[0]
    assert change["timestamp_s"] == pytest.approx(2.2)
    assert change["frame_index"] == 30
    assert change["previous_width"] == 320 and change["previous_height"] == 240
    assert change["new_width"] == 640 and change["new_height"] == 360
    assert result.initial_width == 320 and result.final_height == 360
    assert result.keyframe_count == 2
    assert result.picture_types == {"I": 2, "P": 48}
    assert result.observed_fps is not None and result.observed_fps < 25.0
    assert result.backward_count == 0


def test_bitrate_aggregator_and_change_detection():
    agg = BitrateAggregator(window_duration_s=1.0, max_streams=2, max_windows_per_stream=3)
    # stream 0: full windows 0 and 1 with a 2x rate change, plus partial window 2.
    for pts, size in ((0.0, 500), (0.5, 500), (1.0, 1000), (1.5, 1000), (2.0, 100)):
        agg.add({"stream_index": "0", "pts_time": str(pts), "size": str(size)})
    # stream 1: only one packet in a window -> not eligible for change detection.
    agg.add({"stream_index": "1", "pts_time": "0.0", "size": "200"})
    # third stream is beyond max_streams and is recorded as dropped.
    agg.add({"stream_index": "2", "pts_time": "0.0", "size": "300"})
    agg.add({"stream_index": "0", "pts_time": None, "size": "10"})
    analyses = agg.finalize()
    assert agg.dropped_stream_limit == 1
    assert set(analyses) == {0, 1}
    s0 = analyses[0]
    assert s0.total_bytes == 3100 and s0.total_packets == 5
    assert len(s0.windows) == 3
    assert s0.windows[0]["bitrate_bps"] == 8000.0
    assert s0.windows[1]["bitrate_bps"] == 16000.0
    assert s0.windows[2]["observed_span_s"] == 0.0
    changes = find_bitrate_changes(
        analyses, min_relative_change=0.4, min_window_packets=2, max_events_per_stream=5
    )
    assert len(changes) == 1
    change = changes[0]
    assert change["stream_index"] == 0
    assert change["previous_bitrate_bps"] == 8000.0
    assert change["current_bitrate_bps"] == 16000.0
    assert change["relative_change"] == 0.5
    assert find_bitrate_changes(analyses, min_relative_change=0.6) == []
    # Window cap: max_windows_per_stream=1 holds only the first window and flags overflow.
    tiny = BitrateAggregator(window_duration_s=1.0, max_windows_per_stream=1)
    for pts in (0.0, 1.0):
        tiny.add({"stream_index": "0", "pts_time": str(pts), "size": "100"})
    assert tiny.window_overflow is True
    assert tiny.finalize()[0].window_overflow is True


def test_real_media_packet_and_frame_scans(media):
    video = VideoTimelineAggregator(gap_threshold_s=0.5)
    vscan = scan_ffprobe_records(
        media["clean_ts"], entry="frame", fields=VIDEO_FRAME_FIELDS,
        select_streams="v:0", on_record=video.add, timeout=20.0,
    )
    assert vscan.error is None and vscan.truncated is False
    va = video.finalize()
    assert va.frame_count >= 70
    assert va.observed_fps is not None and abs(va.observed_fps - 25.0) < 1.0
    assert va.gaps == [] and va.resolution_changes == []

    bit = BitrateAggregator(window_duration_s=1.0)
    pscan = scan_ffprobe_records(
        media["clean_ts"], entry="packet", fields=PACKET_FIELDS,
        on_record=bit.add, timeout=20.0,
    )
    assert pscan.error is None
    analyses = bit.finalize()
    assert len(analyses) == 2
    assert all(a.total_packets > 10 for a in analyses.values())
    assert all(a.average_bitrate_bps and a.average_bitrate_bps > 0 for a in analyses.values())
