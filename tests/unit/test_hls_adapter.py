from __future__ import annotations

import hashlib
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from core.protocols import AcquisitionOptions
from core.protocols.hls import HLSAdapter
from core.utils.subprocess import CancellationToken
from tests.fixtures.ts_builder import build_basic_ts

TS1 = build_basic_ts()
TS2 = build_basic_ts(
    video_pts_list=[900_000 + i * 36_000 for i in range(5)],
    audio_pts_list=[900_000 + i * 36_000 for i in range(5)],
    pcr_list=[27_000_000 * 10 + i * 540_000 for i in range(10)],
)


def _write_playlist(path: Path, media_sequence: int, names: list[str], *, endlist: bool = False,
                    target: str = "6") -> None:
    lines = ["#EXTM3U", "#EXT-X-VERSION:3", f"#EXT-X-TARGETDURATION:{target}",
             f"#EXT-X-MEDIA-SEQUENCE:{media_sequence}"]
    for name in names:
        lines.extend(["#EXTINF:2.0,", name])
    if endlist:
        lines.append("#EXT-X-ENDLIST")
    path.write_text("\n".join(lines) + "\n")


def test_hls_local_media_playlist_downloads_segments_in_order(tmp_path):
    (tmp_path / "seg1.ts").write_bytes(TS1)
    (tmp_path / "seg2.ts").write_bytes(TS2)
    _write_playlist(tmp_path / "index.m3u8", 5, ["seg1.ts", "seg2.ts"], endlist=True)
    chunks: list[bytes] = []
    result = HLSAdapter().acquire(
        AcquisitionOptions(
            source=str(tmp_path / "index.m3u8"),
            allow_local=True,
            capture_artifact=str(tmp_path / "capture.ts"),
        ),
        CancellationToken(),
        on_chunk=lambda c, t: chunks.append(c),
    )
    assert result.success is True, result.error
    assert result.protocol == "hls"
    assert b"".join(chunks) == TS1 + TS2
    assert Path(result.artifact_path).read_bytes() == TS1 + TS2
    assert result.stats.artifact_sha256 == hashlib.sha256(TS1 + TS2).hexdigest()
    transport = result.stats.transport_stats
    assert transport["playlist_segments_seen"] == 2
    assert [s["sequence"] for s in transport["segments"]] == [5, 6]
    assert [s["bytes"] for s in transport["segments"]] == [len(TS1), len(TS2)]
    assert transport["segment_gaps"] == []
    assert transport["segment_fetch_errors"] == 0
    assert result.media_container == "mpegts"
    assert result.source_is_packet_preserving is True


def test_hls_master_playlist_selects_highest_bandwidth_variant(tmp_path):
    (tmp_path / "low").mkdir()
    (tmp_path / "high").mkdir()
    low_seg = b"low-segment-data"
    high_seg = b"high-segment-data"
    (tmp_path / "low" / "low.ts").write_bytes(low_seg)
    (tmp_path / "high" / "high.ts").write_bytes(high_seg)
    _write_playlist(tmp_path / "low" / "index.m3u8", 0, ["low.ts"], endlist=True)
    _write_playlist(tmp_path / "high" / "index.m3u8", 0, ["high.ts"], endlist=True)
    (tmp_path / "master.m3u8").write_text(
        "#EXTM3U\n"
        "#EXT-X-STREAM-INF:BANDWIDTH=100000,RESOLUTION=640x360\nlow/index.m3u8\n"
        "#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=1280x720\nhigh/index.m3u8\n"
    )
    result = HLSAdapter().acquire(
        AcquisitionOptions(source=str(tmp_path / "master.m3u8"), allow_local=True),
        CancellationToken(),
    )
    assert result.success is True, result.error
    assert result.artifact_ephemeral is True
    assert Path(result.artifact_path).read_bytes() == high_seg
    assert any("temporary file" in w.lower() for w in result.warnings)
    Path(result.artifact_path).unlink(missing_ok=True)


def test_hls_invalid_playlists_and_missing_segments_report_uncertainty(tmp_path):
    bad = tmp_path / "bad.m3u8"
    bad.write_text("not a playlist")
    result = HLSAdapter().acquire(
        AcquisitionOptions(source=str(bad), allow_local=True), CancellationToken()
    )
    assert result.success is False
    assert result.error and "M3U" in result.error

    empty = tmp_path / "empty.m3u8"
    empty.write_text("#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXT-X-ENDLIST\n")
    result2 = HLSAdapter().acquire(
        AcquisitionOptions(source=str(empty), allow_local=True), CancellationToken()
    )
    assert result2.success is False
    assert result2.error and "no downloadable segments" in result2.error.lower()

    _write_playlist(tmp_path / "missing.m3u8", 0, ["gone.ts"], endlist=True)
    result3 = HLSAdapter().acquire(
        AcquisitionOptions(
            source=str(tmp_path / "missing.m3u8"),
            allow_local=True,
            options={"max_segment_fetch_errors": 1},
        ),
        CancellationToken(),
    )
    assert result3.success is False
    assert result3.error and "fetch errors" in result3.error.lower()
    assert result3.stats.transport_stats["segment_fetch_errors"] == 1
    assert result3.stats.transport_stats["segments"][0]["error"]


def test_hls_live_refresh_detects_media_sequence_gap(tmp_path):
    (tmp_path / "seg1.ts").write_bytes(TS1)
    (tmp_path / "seg2.ts").write_bytes(TS2)
    (tmp_path / "seg3.ts").write_bytes(TS1)
    (tmp_path / "seg4.ts").write_bytes(TS2)
    playlist = tmp_path / "live.m3u8"
    _write_playlist(playlist, 0, ["seg1.ts", "seg2.ts"], target="0.2")

    def rewrite() -> None:
        time.sleep(0.1)
        _write_playlist(playlist, 4, ["seg3.ts", "seg4.ts"], target="0.2")

    thread = threading.Thread(target=rewrite, daemon=True)
    thread.start()
    try:
        result = HLSAdapter().acquire(
            AcquisitionOptions(
                source=str(playlist),
                allow_local=True,
                options={"follow_live": True, "max_playlist_polls": 2, "live_poll_fraction": 0.1},
            ),
            CancellationToken(),
        )
    finally:
        thread.join(timeout=2)

    assert result.success is True, result.error
    assert result.stats.truncated is True
    transport = result.stats.transport_stats
    assert [s["sequence"] for s in transport["segments"]] == [0, 1, 4, 5]
    assert transport["segment_gaps"] == [
        {"previous_sequence": 1, "next_sequence": 4, "missing_count": 2}
    ]
    assert any("gap" in w.lower() for w in result.warnings)
    assert Path(result.artifact_path).read_bytes() == TS1 + TS2 + TS1 + TS2
    Path(result.artifact_path).unlink(missing_ok=True)


def test_hls_encrypted_playlist_records_limitation_and_acquires_bytes(tmp_path):
    encrypted = b"encrypted-segment-bytes-not-mpegts"
    (tmp_path / "enc.ts").write_bytes(encrypted)
    (tmp_path / "enc.m3u8").write_text(
        "#EXTM3U\n#EXT-X-TARGETDURATION:4\n"
        '#EXT-X-KEY:METHOD=SAMPLE-AES,URI="https://example.com/key"\n'
        "#EXTINF:4,\nenc.ts\n#EXT-X-ENDLIST\n"
    )
    result = HLSAdapter().acquire(
        AcquisitionOptions(source=str(tmp_path / "enc.m3u8"), allow_local=True),
        CancellationToken(),
    )
    assert result.success is True
    assert result.stats.transport_stats["encryption_methods"] == ["SAMPLE-AES"]
    assert any("encrypt" in w.lower() for w in result.warnings)
    assert Path(result.artifact_path).read_bytes() == encrypted
    Path(result.artifact_path).unlink(missing_ok=True)


class _HLSHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):  # noqa: A002
        pass

    def do_GET(self):  # noqa: N802
        path = self.path.split("?", 1)[0]
        state = self.server.state  # type: ignore[attr-defined]
        if path == "/live.m3u8":
            body = (
                b"#EXTM3U\n#EXT-X-TARGETDURATION:4\n#EXT-X-MEDIA-SEQUENCE:0\n"
                b"#EXTINF:4,\nseg1.ts?token=topsecret\n"
                b"#EXTINF:4,\nseg2.ts\n#EXT-X-ENDLIST\n"
            )
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.apple.mpegurl")
        elif path == "/seg1.ts":
            body = state["ts1"]
            self.send_response(200)
            self.send_header("Content-Type", "video/mp2t")
        elif path == "/seg2.ts":
            body = state["ts2"]
            self.send_response(200)
            self.send_header("Content-Type", "video/mp2t")
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def test_hls_http_download_redacts_segment_urls(tmp_path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), _HLSHandler)
    server.daemon_threads = True
    server.state = {"ts1": TS1, "ts2": TS2}  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        result = HLSAdapter().acquire(
            AcquisitionOptions(source=base + "/live.m3u8", allow_local=True),
            CancellationToken(),
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
    assert result.success is True, result.error
    assert Path(result.artifact_path).read_bytes() == TS1 + TS2
    uris = [s["uri"] for s in result.stats.transport_stats["segments"]]
    assert len(uris) == 2
    assert all("topsecret" not in u for u in uris)
    assert "REDACTED" in uris[0]
    Path(result.artifact_path).unlink(missing_ok=True)


def test_hls_denies_local_files_without_permission(tmp_path):
    playlist = tmp_path / "index.m3u8"
    _write_playlist(playlist, 0, ["seg.ts"], endlist=True)
    result = HLSAdapter().acquire(
        AcquisitionOptions(source=str(playlist), allow_local=False), CancellationToken()
    )
    assert result.success is False
    assert "local" in (result.error or "").lower()
