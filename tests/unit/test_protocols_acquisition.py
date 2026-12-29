from __future__ import annotations

import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from core.detection import detect_protocol
from core.protocols import (
    AcquisitionOptions,
    AcquisitionResult,
    AdapterCapabilities,
    AdapterRegistry,
    ProtocolAdapter,
    create_default_registry,
)
from core.protocols.base import AcquisitionStats, ChunkCallback
from core.protocols.file import FileAdapter
from core.protocols.http import HTTPAdapter, MpegTsHttpAdapter
from core.protocols.rtsp import RTSPAdapter
from core.utils.subprocess import CancellationToken
from tests.fixtures.ts_builder import build_basic_ts


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "TestMedia/1.0"

    def log_message(self, format, *args):  # noqa: A002
        pass

    @property
    def state(self):
        return self.server.state  # type: ignore[attr-defined]

    def _send_ts(self, *, count_chunks: int = 3, delay: float = 0.0) -> None:
        data: bytes = self.state["ts"]
        self.send_response(200)
        self.send_header("Content-Type", "video/mp2t")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        step = max(1, len(data) // count_chunks)
        for i in range(0, len(data), step):
            self.wfile.write(data[i : i + step])
            self.wfile.flush()
            if delay:
                time.sleep(delay)
        self.close_connection = True

    def do_GET(self):  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path == "/ts":
            self._send_ts()
            return
        if path == "/big":
            self._send_ts(count_chunks=8, delay=0.005)
            return
        if path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/ts?token=topsecret")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path == "/missing":
            body = b"not found"
            self.send_response(404)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/drip":
            data = self.state["ts"]
            chunks = [data[i : i + 188] for i in range(0, len(data), 188)]
            self.send_response(200)
            self.send_header("Content-Type", "video/mp2t")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            try:
                self.wfile.write(f"{len(chunks[0]):X}\r\n".encode() + chunks[0] + b"\r\n")
                self.wfile.flush()
                for part in chunks[1:9]:
                    time.sleep(0.12)
                    self.wfile.write(f"{len(part):X}\r\n".encode() + part + b"\r\n")
                    self.wfile.flush()
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        if path == "/slow_headers":
            time.sleep(0.4)
            self._send_ts()
            return
        if path == "/flaky":
            with self.state["lock"]:
                self.state["flaky_count"] += 1
                n = self.state["flaky_count"]
            if n == 1:
                time.sleep(0.4)
            self._send_ts()
            return
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()


@pytest.fixture()
def http_server():
    data = build_basic_ts()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.daemon_threads = True
    server.state = {  # type: ignore[attr-defined]
        "ts": data,
        "lock": threading.Lock(),
        "flaky_count": 0,
    }
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, f"http://127.0.0.1:{server.server_address[1]}", data
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _opts(source: str, tmp_path: Path, **kw) -> AcquisitionOptions:
    base = {"source": source, "allow_local": True, "capture_artifact": str(tmp_path / "capture.ts")}
    base.update(kw)
    return AcquisitionOptions(**base)


def test_file_adapter_reads_hashes_and_callbacks(tmp_path):
    data = build_basic_ts()
    src = tmp_path / "input.ts"
    src.write_bytes(data)
    chunks: list[bytes] = []
    times: list = []
    result = FileAdapter().acquire(
        _opts(str(src), tmp_path),
        CancellationToken(),
        on_chunk=lambda chunk, ts: (chunks.append(chunk), times.append(ts)),
    )
    assert result.success is True
    assert result.error is None
    assert b"".join(chunks) == data
    assert len(times) == len(chunks)
    stats = result.stats
    assert stats.bytes_received == len(data)
    assert stats.artifact_sha256 == hashlib.sha256(data).hexdigest()
    assert stats.first_byte_time is not None and stats.end_time is not None
    assert stats.total_time is not None and stats.total_time >= 0
    assert result.artifact_path == str(tmp_path / "capture.ts")
    assert Path(result.artifact_path).read_bytes() == data
    assert result.source_is_packet_preserving is True
    assert result.media_container == "mpegts"
    assert result.artifact_ephemeral is False


def test_file_adapter_requires_local_permission_and_reports_missing(tmp_path):
    src = tmp_path / "input.bin"
    src.write_bytes(b"\x00" * 10)
    denied = FileAdapter().acquire(
        AcquisitionOptions(source=str(src), allow_local=False), CancellationToken()
    )
    assert denied.success is False
    assert "local" in (denied.error or "").lower()
    missing = FileAdapter().acquire(
        AcquisitionOptions(source=str(tmp_path / "nope.ts"), allow_local=True), CancellationToken()
    )
    assert missing.success is False and "not found" in (missing.error or "").lower()
    # Without a copy destination, a local file is analyzed in place (not ephemeral).
    in_place = FileAdapter().acquire(
        AcquisitionOptions(source=str(src), allow_local=True), CancellationToken()
    )
    assert in_place.success is True
    assert in_place.artifact_ephemeral is False
    assert in_place.artifact_path == str(src)
    assert in_place.stats.artifact_sha256 == hashlib.sha256(b"\x00" * 10).hexdigest()


def test_file_adapter_pre_cancel_and_limits(tmp_path):
    data = build_basic_ts()
    src = tmp_path / "input.ts"
    src.write_bytes(data)
    token = CancellationToken()
    token.cancel()
    cancelled = FileAdapter().acquire(_opts(str(src), tmp_path), token)
    assert cancelled.cancelled is True and cancelled.success is False
    limited = FileAdapter().acquire(_opts(str(src), tmp_path, max_capture_bytes=188), CancellationToken())
    assert limited.success is True
    assert limited.stats.truncated is True
    assert limited.stats.capture_drops.get("max_capture_bytes") == 188
    assert len(Path(limited.artifact_path).read_bytes()) <= 188
    assert any("truncated" in w.lower() for w in limited.warnings)


def test_http_adapter_streams_captures_and_redacts_redirect(http_server, tmp_path):
    server, base, data = http_server
    chunks: list[bytes] = []
    result = HTTPAdapter().acquire(
        _opts(base + "/redirect", tmp_path, read_timeout=1.0, total_timeout=5.0),
        CancellationToken(),
        on_chunk=lambda c, t: chunks.append(c),
    )
    assert result.success is True, result.error
    assert result.protocol == "http"
    assert result.stats.response_status == 200
    assert result.stats.content_type == "video/mp2t"
    assert b"".join(chunks) == data
    assert result.stats.bytes_received == len(data)
    assert result.stats.artifact_sha256 == hashlib.sha256(data).hexdigest()
    assert result.stats.final_url is not None
    assert "topsecret" not in result.stats.final_url
    assert "REDACTED" in result.stats.final_url
    assert result.source_is_packet_preserving is True
    assert result.media_container == "mpegts"
    assert Path(result.artifact_path).read_bytes() == data


def test_http_adapter_rejects_private_target_without_opt_in_and_handles_404(http_server, tmp_path):
    server, base, data = http_server
    denied = HTTPAdapter().acquire(
        AcquisitionOptions(source=base + "/ts", allow_local=False), CancellationToken()
    )
    assert denied.success is False
    assert "local" in (denied.error or "").lower()
    missing = HTTPAdapter().acquire(_opts(base + "/missing", tmp_path), CancellationToken())
    assert missing.success is False
    assert missing.stats.response_status == 404
    assert missing.error and "404" in missing.error
    assert missing.stats.bytes_received == 0


def test_http_adapter_detects_stalls_and_cancels_on_chunk_callback(http_server, tmp_path):
    server, base, data = http_server
    result = HTTPAdapter(chunk_size=256).acquire(
        _opts(base + "/drip", tmp_path, read_timeout=1.0, total_timeout=5.0, stall_threshold=0.08),
        CancellationToken(),
    )
    assert result.success is True, result.error
    assert result.stats.read_stalls >= 1
    assert result.stats.stall_events
    assert result.stats.stall_events[0]["kind"] in ("arrival_gap", "read_timeout")

    token = CancellationToken()
    seen: list[bytes] = []

    def on_chunk(chunk: bytes, ts) -> None:
        seen.append(chunk)
        token.cancel()

    cancelled = HTTPAdapter(chunk_size=256).acquire(
        _opts(base + "/drip", tmp_path, read_timeout=1.0, total_timeout=5.0),
        token,
        on_chunk=on_chunk,
    )
    assert cancelled.cancelled is True
    assert cancelled.success is False
    assert len(seen) == 1
    assert cancelled.stats.bytes_received < len(data)


def test_http_adapter_soft_stop_keeps_captured_bytes(http_server, tmp_path):
    server, base, data = http_server
    token = CancellationToken()
    seen: list[bytes] = []

    def on_chunk(chunk: bytes, ts) -> None:
        seen.append(chunk)
        token.stop()

    result = HTTPAdapter(chunk_size=256).acquire(
        _opts(base + "/drip", tmp_path, read_timeout=1.0, total_timeout=5.0),
        token,
        on_chunk=on_chunk,
    )
    assert result.success is True, result.error
    assert result.cancelled is False
    assert result.stats.truncated is True
    assert result.stats.transport_stats["stopped_by_user"] is True
    assert 0 < result.stats.bytes_received < len(data)
    assert Path(result.artifact_path).stat().st_size > 0
    assert any("user" in warning.lower() for warning in result.warnings)


def test_http_adapter_max_capture_bytes_truncates(http_server, tmp_path):
    server, base, data = http_server
    limit = len(data) // 3
    result = HTTPAdapter(chunk_size=512).acquire(
        _opts(base + "/ts", tmp_path, max_capture_bytes=limit, total_timeout=5.0),
        CancellationToken(),
    )
    assert result.success is True
    assert result.stats.truncated is True
    assert result.stats.capture_drops.get("max_capture_bytes") == limit
    assert len(Path(result.artifact_path).read_bytes()) <= limit
    assert any("truncated" in w.lower() for w in result.warnings)


def test_http_adapter_timeout_and_reconnect(http_server, tmp_path):
    server, base, data = http_server
    timed_out = HTTPAdapter().acquire(
        _opts(base + "/slow_headers", tmp_path, read_timeout=0.15, connect_timeout=0.15,
              reconnect_attempts=0, total_timeout=2.0),
        CancellationToken(),
    )
    assert timed_out.success is False
    assert any("timeout" in e.lower() or "timed out" in e.lower() for e in timed_out.stats.errors)

    server.state["flaky_count"] = 0
    retried = HTTPAdapter().acquire(
        _opts(base + "/flaky", tmp_path, read_timeout=0.15, connect_timeout=0.15,
              reconnect_attempts=2, reconnect_delay=0.01, total_timeout=3.0),
        CancellationToken(),
    )
    assert retried.success is True, retried.error
    assert retried.stats.reconnect_count >= 1
    assert retried.stats.bytes_received == len(data)


def test_http_adapter_connection_refused(tmp_path):
    result = HTTPAdapter().acquire(
        _opts("http://127.0.0.1:1/ts", tmp_path, read_timeout=0.3, connect_timeout=0.3,
              reconnect_attempts=0, total_timeout=2.0),
        CancellationToken(),
    )
    assert result.success is False
    assert result.error
    assert result.stats.bytes_received == 0


def test_mpegts_http_adapter_selection_and_protocol_label(http_server, tmp_path):
    server, base, data = http_server
    registry = create_default_registry()
    assert isinstance(registry.find(base + "/live.ts"), MpegTsHttpAdapter)
    assert isinstance(registry.find(base + "/live.m3u8"), type(registry.adapters[0]))
    assert registry.find(base + "/live.bin") is not None
    assert registry.find("rtsp://example.com/live").capabilities().protocol == "rtsp"
    assert registry.find("rtmp://example.com/live").capabilities().protocol == "rtmp"
    assert registry.find("srt://example.com:9000").capabilities().protocol == "srt"
    assert registry.find("rtp://example.com:5000").capabilities().protocol == "rtp"
    assert registry.find("https://example.com/manifest.mpd").capabilities().protocol == "dash"
    assert detect_protocol(base + "/live.ts", first_bytes=data).name == "mpegts_http"
    assert detect_protocol(base + "/live.ts").name == "http"
    result = registry.find(base + "/live.ts").acquire(_opts(base + "/ts", tmp_path), CancellationToken())
    assert result.protocol == "mpegts_http" and result.adapter_name == "mpegts_http"
    assert result.success is True


def test_registry_capabilities_and_limits():
    registry = create_default_registry()
    caps = registry.capabilities()
    protocols = [c.protocol for c in caps]
    assert protocols == ["hls", "dash", "rtsp", "rtp", "rtmp", "srt", "mpegts_http", "http", "file"]
    by_proto = {c.protocol: c for c in caps}
    assert by_proto["rtsp"].requires_ffmpeg is True
    assert by_proto["rtsp"].supports_raw_bytes is False
    assert by_proto["rtsp"].supports_packet_level_diagnostics is False
    assert by_proto["rtsp"].known_limitations
    assert by_proto["hls"].supports_raw_bytes is True
    assert by_proto["file"].supports_raw_bytes is True
    assert "rtsp" in by_proto["rtsp"].supported_schemes
    assert by_proto["dash"].known_limitations
    assert "No adapter" in registry.unsupported_reason("weird://thing")
    assert registry.find("") is None
    # A protocol that advertises transport packet support must say what it means.
    for cap in caps:
        if cap.supports_packet_level_diagnostics:
            assert cap.supports_raw_bytes, cap.protocol


def test_adapter_registry_ordering_custom_and_capability_consistency():
    registry = AdapterRegistry()

    class Fake(ProtocolAdapter):
        def capabilities(self) -> AdapterCapabilities:
            return AdapterCapabilities(
                protocol="fake", display_name="Fake", supported_schemes=("fake",),
                acquisition_method="mock", supports_packet_level_diagnostics=False,
                supports_raw_bytes=True, supported_modules=(),
            )

        def can_handle(self, source: str) -> bool:
            return source.startswith("fake://")

        def acquire(self, options, cancel, on_chunk: ChunkCallback | None = None) -> AcquisitionResult:
            return AcquisitionResult(success=True, stats=AcquisitionStats(), protocol="fake", adapter_name="fake")

    registry.register(Fake())
    assert registry.find("fake://x").capabilities().protocol == "fake"
    assert len(registry.adapters) == 1


def _script(tmp_path: Path, name: str, body: str) -> str:
    path = tmp_path / name
    path.write_text("#!/usr/bin/env python3\n" + body)
    path.chmod(0o755)
    return str(path)


def test_ffmpeg_adapter_command_and_capabilities():
    adapter = RTSPAdapter()
    caps = adapter.capabilities()
    assert caps.protocol == "rtsp"
    assert caps.requires_ffmpeg is True
    assert caps.supports_raw_bytes is False
    assert caps.supports_packet_level_diagnostics is False
    assert "original" in " ".join(caps.known_limitations).lower()
    opts = AcquisitionOptions(
        source="rtsp://user:pass@example.com/live?token=secret",
        options={"ffmpeg_input_args": ["-rtsp_transport", "tcp"]},
        ffmpeg_path="/usr/bin/ffmpeg",
    )
    cmd = adapter.build_command(opts)
    assert cmd[0] == "/usr/bin/ffmpeg"
    assert "-rtsp_transport" in cmd and "tcp" in cmd
    assert "-i" in cmd and opts.source in cmd
    assert cmd[-3:] == ["-f", "mpegts", "pipe:1"]
    assert all(isinstance(x, str) for x in cmd)
    # Options that are not a list are ignored instead of being injected.
    weird = AcquisitionOptions(source="rtsp://example.com/live", options={"ffmpeg_input_args": "tcp"}, ffmpeg_path="/x")
    assert "tcp" not in adapter.build_command(weird)


def test_ffmpeg_adapter_success_updates_artifact_and_stats(tmp_path):
    data = build_basic_ts()
    payload = data[:376]
    script = _script(
        tmp_path,
        "fake_ok.py",
        f"import sys\nsys.stdout.buffer.write({payload!r})\nsys.stdout.buffer.flush()\n"
        f"sys.stderr.write('frame= 10 fps= 25 q=28.0 size= 1kB time=00:00:01.00 bitrate= 100.0kbits/s speed=1.0x\\n')\n",
    )
    result = RTSPAdapter().acquire(
        _opts("rtsp://example.com/live", tmp_path, ffmpeg_path=script, total_timeout=5.0),
        CancellationToken(),
    )
    assert result.success is True, result.error
    assert result.protocol == "rtsp"
    assert result.source_is_packet_preserving is False
    assert result.stats.bytes_received == len(payload)
    assert result.stats.artifact_sha256 == hashlib.sha256(payload).hexdigest()
    assert Path(result.artifact_path).read_bytes() == payload
    assert result.stats.transport_stats["ffmpeg_exit_code"] == 0
    assert result.stats.transport_stats.get("ffmpeg_stats", {}).get("fps") == "25"
    assert any("remuxed" in w.lower() for w in result.warnings)
    assert result.media_container == "mpegts"


def test_ffmpeg_adapter_missing_executable_reports_actionable_error(tmp_path):
    result = RTSPAdapter().acquire(
        _opts("rtsp://example.com/live", tmp_path, ffmpeg_path=str(tmp_path / "nope-ffmpeg")),
        CancellationToken(),
    )
    assert result.success is False
    assert "could not be started" in (result.error or "").lower()
    assert result.stats.bytes_received == 0


def test_ffmpeg_adapter_timeout_kills_process_and_marks_truncated(tmp_path):
    script = _script(
        tmp_path,
        "fake_slow.py",
        "import sys,time\nsys.stdout.buffer.write(bytes([0x47])*188*2)\nsys.stdout.buffer.flush()\ntime.sleep(10)\n",
    )
    started = time.monotonic()
    result = RTSPAdapter().acquire(
        _opts("rtsp://example.com/live", tmp_path, ffmpeg_path=script, total_timeout=0.35),
        CancellationToken(),
    )
    elapsed = time.monotonic() - started
    assert elapsed < 3.0
    assert result.success is False
    assert result.error == "Acquisition timed out"
    assert result.stats.truncated is True
    assert any("NET_TIMEOUT" in e for e in result.stats.errors)
    assert result.stats.bytes_received == 2 * 188


def test_ffmpeg_adapter_run_seconds_is_intentional_truncation(tmp_path):
    script = _script(
        tmp_path,
        "fake_endless.py",
        "import sys,time\n"
        "while True:\n"
        "    sys.stdout.buffer.write(bytes([0x47])*188)\n"
        "    sys.stdout.buffer.flush()\n"
        "    time.sleep(0.02)\n",
    )
    result = RTSPAdapter().acquire(
        _opts("rtsp://example.com/live", tmp_path, ffmpeg_path=script, run_seconds=0.3, total_timeout=5.0),
        CancellationToken(),
    )
    assert result.success is True
    assert result.stats.truncated is True
    assert result.stats.transport_stats.get("stopped_at_run_seconds") == 0.3
    assert result.stats.bytes_received > 0


def test_ffmpeg_adapter_cancellation(tmp_path):
    script = _script(
        tmp_path,
        "fake_cancel.py",
        "import sys,time\nsys.stdout.buffer.write(bytes([0x47])*188)\nsys.stdout.buffer.flush()\ntime.sleep(10)\n",
    )
    token = CancellationToken()
    timer = threading.Timer(0.15, token.cancel)
    timer.start()
    started = time.monotonic()
    try:
        result = RTSPAdapter().acquire(
            _opts("rtsp://example.com/live", tmp_path, ffmpeg_path=script, total_timeout=5.0), token
        )
    finally:
        timer.cancel()
    assert time.monotonic() - started < 3.0
    assert result.cancelled is True
    assert result.success is False


def test_ffmpeg_adapter_nonzero_exit_and_stderr_parsing(tmp_path):
    script = _script(
        tmp_path,
        "fake_fail.py",
        "import sys\nprint('Invalid data found when processing input', file=sys.stderr)\n"
        "print('rtsp://user:pass@example.com/live: Connection refused', file=sys.stderr)\n"
        "sys.exit(1)\n",
    )
    result = RTSPAdapter().acquire(
        _opts("rtsp://example.com/live", tmp_path, ffmpeg_path=script, total_timeout=5.0),
        CancellationToken(),
    )
    assert result.success is False
    assert result.stats.transport_stats["ffmpeg_exit_code"] == 1
    joined = "\n".join(result.stats.errors)
    assert "Invalid data found" in joined
    assert "Connection refused" in joined
    assert "user:pass" not in joined and "REDACTED" in joined
    assert "user:pass" not in json.dumps(result.stats.transport_stats)
