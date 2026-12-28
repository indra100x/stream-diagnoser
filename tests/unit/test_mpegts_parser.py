from __future__ import annotations

from core.analyzers.mpegts import (
    ContinuityTracker,
    PESParser,
    TSAnalyzer,
    TSFramer,
    analyze_ts_bytes,
    analyze_ts_file,
    classify_stream_type,
    crc32_mpeg2,
    parse_packet,
)
from core.analyzers.mpegts.packet_parser import TS_PACKET_SIZE
from tests.fixtures.ts_builder import (
    TSBuilder,
    build_basic_ts,
    build_pat_section,
    build_pes,
    drop_packet_bytes,
    set_packet_sync,
    set_packet_tei,
)


def test_parse_packet_fields_and_adaptation_pcr():
    builder = TSBuilder()
    pcr_raw = 27_000_000 + 123
    builder.add_pes(0x100, 0xE0, pts=90_000, dts=88_200, pcr_raw=pcr_raw, payload=b"A" * 100)
    builder.raw_packet(0x200, b"B" * 100, pusi=True, tei=True)
    data = builder.bytes()
    p1, issues1 = parse_packet(data[:188], offset=0, packet_index=0)
    assert issues1 == []
    assert p1.pid == 0x100 and p1.payload_unit_start_indicator and p1.has_payload
    assert p1.adaptation is not None and p1.adaptation.pcr_flag
    assert p1.adaptation.pcr is not None and p1.adaptation.pcr.raw == pcr_raw
    assert p1.adaptation.pcr.base == pcr_raw // 300
    assert p1.adaptation.pcr.extension == pcr_raw % 300
    assert p1.continuity_counter == 0
    p2, _ = parse_packet(data[188:376], offset=188, packet_index=1)
    assert p2.pid == 0x200 and p2.transport_error_indicator and p2.payload[:100] == b"B" * 100


def test_packet_sync_and_truncation_issues():
    data = bytearray(build_basic_ts())
    # corrupt the sync byte of packet 3
    data[3 * 188] = 0x00
    analyzer = TSAnalyzer()
    for i in range(0, len(data), 188 * 3):
        analyzer.feed(bytes(data[i : i + 188 * 3]))
    result = analyzer.finalize()
    assert len(result.sync_losses) >= 1
    assert result.sync_losses[0].skipped_bytes >= 1
    assert result.packets_total == len(data) // 188 - 1

    # truncated trailing bytes
    analyzer2 = TSAnalyzer()
    full = build_basic_ts()
    analyzer2.feed(full + b"\x47\x00\x01")
    result2 = analyzer2.finalize()
    assert len(result2.truncated_packets) == 1
    assert result2.truncated_packets[0].remaining_bytes == 3
    assert result2.truncated_packets[0].offset == len(full)


def test_framer_resynchronizes_after_garbage_and_across_chunks():
    packet = TSBuilder()
    packet.add_pes(0x100, 0xE0, pts=9000, payload=b"x" * 100)
    p0 = packet.bytes()[:188]
    b2 = TSBuilder()
    b2.add_pes(0x100, 0xE0, pts=9000, payload=b"y" * 100)
    p1 = b2.bytes()[:188]
    garbage = b"\x01\x02ABC"
    stream = p0 + garbage + p1
    framer = TSFramer()
    packets = []
    for i in range(0, len(stream), 37):
        packets.extend(framer.feed(stream[i : i + 37]))
    framer.finalize()
    assert len(packets) == 2
    assert packets[0].offset == 0
    assert packets[1].offset == 188 + len(garbage)
    assert len(framer.sync_losses) == 1
    loss = framer.sync_losses[0]
    assert loss.offset == 188
    assert loss.skipped_bytes == len(garbage)
    assert loss.resync_offset == 188 + len(garbage)


def test_framer_handles_garbage_at_start():
    packet = TSBuilder()
    packet.add_pes(0x100, 0xE0, pts=9000, payload=b"z" * 100)
    data = packet.bytes()[:188]
    framer = TSFramer()
    packets = framer.feed(b"\x00\x11" + data)
    framer.finalize()
    assert len(packets) == 1
    assert packets[0].offset == 2
    assert framer.sync_losses[0].skipped_bytes == 2


def _packet(pid=0x100, cc=0, payload=b"data", pusi=False, afc=1, adaptation=None, tei=False):
    raw = bytearray(188)
    raw[0] = 0x47
    raw[1] = (0x80 if tei else 0) | (0x40 if pusi else 0) | ((pid >> 8) & 0x1F)
    raw[2] = pid & 0xFF
    raw[3] = ((afc & 3) << 4) | (cc & 0xF)
    pos = 4
    if afc in (2, 3) and adaptation is not None:
        raw[4] = len(adaptation)
        raw[5 : 5 + len(adaptation)] = adaptation
        pos = 5 + len(adaptation)
    if afc in (1, 3):
        raw[pos : pos + len(payload)] = payload
    p, _ = parse_packet(bytes(raw), 0, 0)
    return p


def test_continuity_counter_wraparound():
    tracker = ContinuityTracker()
    for cc in range(16):
        tracker.feed(_packet(cc=cc, payload=f"{cc}".encode()))
    tracker.feed(_packet(cc=0, payload=b"after-wrap"))
    assert tracker.issues == []


def test_continuity_counter_gap_records_exact_missing_count():
    tracker = ContinuityTracker()
    tracker.feed(_packet(cc=3, payload=b"a"))
    tracker.feed(_packet(cc=7, payload=b"b"))
    assert len(tracker.issues) == 1
    issue = tracker.issues[0]
    assert issue.kind == "gap"
    assert issue.expected == 4 and issue.actual == 7
    assert issue.missing_packets == 3
    assert issue.pid == 0x100
    tracker.feed(_packet(cc=8, payload=b"c"))
    assert len(tracker.issues) == 1


def test_continuity_wrap_gap_missing_count():
    tracker = ContinuityTracker()
    tracker.feed(_packet(cc=14, payload=b"a"))
    tracker.feed(_packet(cc=1, payload=b"b"))
    assert tracker.issues[0].missing_packets == 2


def test_adaptation_only_packets_do_not_advance_counter():
    tracker = ContinuityTracker()
    tracker.feed(_packet(cc=0, payload=b"a"))
    # adaptation-only packet with unchanged or other CC must not create a gap
    tracker.feed(_packet(cc=0, afc=2, adaptation=bytes([0x00])))
    tracker.feed(_packet(cc=0, afc=2, adaptation=bytes([0x80])))  # discontinuity resets!
    tracker.feed(_packet(cc=1, payload=b"b"))
    kinds = [i.kind for i in tracker.issues]
    assert "gap" not in kinds


def test_adaptation_only_without_discontinuity_keeps_expected_counter():
    tracker = ContinuityTracker()
    tracker.feed(_packet(cc=5, payload=b"a"))
    tracker.feed(_packet(cc=5, afc=2, adaptation=bytes([0x00])))
    tracker.feed(_packet(cc=6, payload=b"b"))
    assert tracker.issues == []


def test_duplicate_packet_is_recorded_but_not_loss():
    tracker = ContinuityTracker()
    tracker.feed(_packet(cc=2, payload=b"same"))
    tracker.feed(_packet(cc=2, payload=b"same"))
    tracker.feed(_packet(cc=3, payload=b"next"))
    assert len(tracker.issues) == 1
    issue = tracker.issues[0]
    assert issue.kind == "duplicate"
    assert issue.duplicate_allowed is True
    assert issue.missing_packets == 0
    assert tracker.summary()["continuity_gap_events"] == 0


def test_repeated_counter_with_different_payload_is_suspicious():
    tracker = ContinuityTracker()
    tracker.feed(_packet(cc=2, payload=b"first"))
    tracker.feed(_packet(cc=2, payload=b"different"))
    assert tracker.issues[0].kind == "repeat"
    assert tracker.issues[0].duplicate_allowed is False


def test_third_identical_same_counter_is_repeat():
    tracker = ContinuityTracker()
    tracker.feed(_packet(cc=2, payload=b"same"))
    tracker.feed(_packet(cc=2, payload=b"same"))
    tracker.feed(_packet(cc=2, payload=b"same"))
    assert [i.kind for i in tracker.issues] == ["duplicate", "repeat"]


def test_discontinuity_indicator_resets_without_gap():
    tracker = ContinuityTracker()
    tracker.feed(_packet(cc=2, payload=b"a"))
    tracker.feed(_packet(cc=9, payload=b"b", afc=3, adaptation=bytes([0x80, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF])))
    tracker.feed(_packet(cc=10, payload=b"c"))
    assert [i.kind for i in tracker.issues] == ["discontinuity"]
    assert tracker.discontinuity_resets[0]["pid"] == 0x100


def test_tei_resets_tracking_without_false_gap():
    tracker = ContinuityTracker()
    tracker.feed(_packet(cc=1, payload=b"a"))
    tracker.feed(_packet(cc=2, payload=b"bad", tei=True))
    tracker.feed(_packet(cc=7, payload=b"b"))
    assert tracker.issues == []
    assert tracker.tei_counts[0x100] == 1


def test_null_pid_ignored():
    tracker = ContinuityTracker()
    tracker.feed(_packet(pid=0x1FFF, cc=0, payload=b"a"))
    tracker.feed(_packet(pid=0x1FFF, cc=7, payload=b"b"))
    assert tracker.issues == []
    assert tracker.summary()["continuity_gap_events"] == 0


def test_psi_pat_and_pmt_parsing():
    analyzer = TSAnalyzer()
    data = build_basic_ts(
        video_pid=0x100,
        audio_pid=0x101,
        pmt_pid=0x1000,
        program_number=1,
    )
    analyzer.feed(data)
    result = analyzer.finalize()
    assert result.pat is not None
    assert result.pat.programs == {1: 0x1000}
    assert result.pmts[1].pcr_pid == 0x100
    stream_map = {s.pid: s.stream_type for s in result.pmts[1].streams}
    assert stream_map == {0x100: 0x1B, 0x101: 0x0F}
    assert result.pid_stats[0x100].stream_kind == "video"
    assert result.pid_stats[0x101].stream_kind == "audio"


def test_psi_multiple_programs_and_multiple_pmt_pids():
    builder = TSBuilder()
    builder.add_program_tables(
        {1: 0x1000, 2: 0x1200},
        {
            1: (0x100, [(0x1B, 0x100), (0x0F, 0x101)]),
            2: (0x200, [(0x1B, 0x200)]),
        },
    )
    builder.add_pes(0x100, 0xE0, pts=9000, payload=b"v1" * 100)
    builder.add_pes(0x200, 0xE0, pts=9000, payload=b"v2" * 100)
    result = analyze_ts_bytes(builder.bytes())
    assert len(result.psi_errors) == 0
    assert result.pat is not None and result.pat.programs == {1: 0x1000, 2: 0x1200}
    assert set(result.pmts.keys()) == {1, 2}
    assert result.pid_stats[0x100].stream_kind == "video"
    assert result.pid_stats[0x200].stream_kind == "video"


def test_psi_crc_error_detected():
    builder = TSBuilder()
    section = bytearray(build_pat_section({1: 0x1000}))
    section[-1] ^= 0xFF
    builder.add_section(0, bytes(section))
    result = analyze_ts_bytes(builder.bytes())
    assert result.pat is None
    assert any(e.kind == "crc_error" for e in result.psi_errors)


def test_psi_malformed_section_reports_error_not_pat():
    builder = TSBuilder()
    bad = bytes([0x00, 0xB0, 0x05, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF])
    builder.add_section(0, bad)
    result = analyze_ts_bytes(builder.bytes())
    assert any(e.kind in ("section_malformed", "crc_error", "pat_malformed") for e in result.psi_errors)


def test_crc32_mpeg2_known_value():
    # MPEG-2 CRC of "123456789" is 0x0376E6E7.
    assert crc32_mpeg2(b"123456789") == 0x0376E6E7


def test_pes_pts_dts_extraction_and_malformed_detection():
    builder = TSBuilder()
    builder.add_pes(0x100, 0xE0, pts=90_000, dts=88_200, payload=b"v" * 300)
    builder.add_pes(0x101, 0xC0, pts=90_000, payload=b"a" * 200)
    result = analyze_ts_bytes(builder.bytes())
    headers = {h.pid: h for h in result.pes_headers}
    assert headers[0x100].pts == 90_000
    assert headers[0x100].dts == 88_200
    assert headers[0x101].pts == 90_000 and headers[0x101].dts is None
    assert len(result.pes_malformed) == 0

    # Corrupt the PES start code on a PUSI packet
    b2 = TSBuilder()
    b2.add_pes(0x100, 0xE0, pts=9000, payload=b"p" * 50)
    data = bytearray(b2.bytes())
    data[4:7] = b"\x00\x00\x02"
    result2 = analyze_ts_bytes(bytes(data))
    assert len(result2.pes_malformed) >= 1
    assert "start code" in result2.pes_malformed[0].detail


def test_pes_forbidden_pts_dts_flags_is_malformed():
    parser = PESParser()
    payload = bytes([0, 0, 1, 0xE0, 0, 10, 0x80, 0x40, 0]) + b"\x00" * 10
    pkt = _packet(pid=0x100, pusi=True, payload=payload)
    parser.feed(pkt)
    assert len(parser.issues) == 1
    assert "forbidden" in parser.issues[0].detail


def test_analyzer_clean_known_good_fixture_has_no_errors():
    result = analyze_ts_bytes(build_basic_ts())
    assert result.packets_total > 0
    assert result.bytes_total % TS_PACKET_SIZE == 0
    assert result.sync_losses == []
    assert result.truncated_packets == []
    assert result.tei_packet_count == 0
    assert result.continuity_summary["continuity_gap_events"] == 0
    assert result.psi_summary["pat_present"] is True
    assert result.pes_summary["pes_malformed"] == 0
    assert result.timestamp_summary["pts_gap_events"] == 0
    assert result.timestamp_summary["pcr_gap_events"] == 0
    assert result.timestamp_summary["av_offset_events"] == 0
    assert result.null_packets == 2


def test_analyzer_retains_raw_offsets_for_findings():
    builder = TSBuilder()
    builder.add_program_tables({1: 0x1000}, {1: (0x100, [(0x1B, 0x100)])})
    for i in range(5):
        builder.add_pes(0x100, 0xE0, pts=90_000 + i * 36_000, payload=b"x" * 250)
    data = builder.bytes()
    # Drop packet index 3 (third packet of first PES group after PAT/PMT)
    damaged = drop_packet_bytes(data, 3)
    result = analyze_ts_bytes(damaged)
    gaps = [i for i in result.continuity_issues if i.kind == "gap"]
    assert len(gaps) == 1
    assert gaps[0].pid == 0x100
    # Gap recorded at exact byte offset in damaged stream.
    packet_index = gaps[0].packet_index
    assert gaps[0].offset == packet_index * TS_PACKET_SIZE
    assert result.pid_stats[0x100].first_offset == 2 * TS_PACKET_SIZE


def test_damaged_fixture_sync_corruption_triggers_resync():
    data = bytearray(build_basic_ts())
    damaged = set_packet_sync(bytes(data), packet_index=4)
    result = analyze_ts_bytes(damaged)
    assert len(result.sync_losses) >= 1
    assert result.sync_losses[0].offset <= 4 * TS_PACKET_SIZE


def test_damaged_fixture_tei_is_reported():
    data = build_basic_ts()
    damaged = set_packet_tei(data, packet_index=4)
    result = analyze_ts_bytes(damaged)
    assert result.tei_packet_count == 1
    assert result.tei_packets[0]["packet_index"] == 4


def test_discontinuity_indicator_in_stream_resets_timestamps_and_continuity():
    builder = TSBuilder()
    builder.add_program_tables({1: 0x1000}, {1: (0x100, [(0x1B, 0x100)])})
    builder.add_pes(0x100, 0xE0, pts=90_000, payload=b"a" * 100)
    builder.add_pes(0x100, 0xE0, pts=126_000, payload=b"b" * 100)
    # jump CC and PTS with discontinuity indicator
    big_pes = build_pes(0xE0, b"c" * 300, pts=900_000)
    builder.raw_packet(0x100, big_pes[:184], pusi=True, cc=9, discontinuity=True)
    builder.raw_packet(0x100, big_pes[184:368], pusi=False, cc=10)
    result = analyze_ts_bytes(builder.bytes())
    assert result.discontinuity_indicator_count == 1
    assert any(i.kind == "discontinuity" for i in result.continuity_issues)
    assert not any(i.kind == "gap" for i in result.continuity_issues)
    assert result.timestamp_summary["pts_backward_events"] == 0
    assert result.timestamp_summary["pts_gap_events"] == 0


def test_classify_stream_type_helpers():
    assert classify_stream_type(0x1B) == "video"
    assert classify_stream_type(0x0F) == "audio"
    assert classify_stream_type(0x06) == "data_or_private"
    assert classify_stream_type(None) == "unknown"


def test_analyze_ts_file_reads_incrementally(tmp_path):
    data = build_basic_ts()
    path = tmp_path / "sample.ts"
    path.write_bytes(data)
    result = analyze_ts_file(path)
    assert result.packets_total == len(data) // 188
    assert result.bytes_total == len(data)
