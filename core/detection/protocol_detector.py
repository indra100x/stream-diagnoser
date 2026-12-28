from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class DetectedProtocol:
    name: str
    scheme: str
    reason: str
    is_local: bool = False


def detect_protocol(source: str, first_bytes: bytes | None = None) -> DetectedProtocol:
    if not source or not source.strip():
        raise ValueError("Source must not be empty")
    source = source.strip()
    parts = urlsplit(source)
    scheme = (parts.scheme or "").lower()
    path = (parts.path or "").lower()
    if not scheme:
        # local path
        if path.endswith(".m3u8"):
            return DetectedProtocol("hls", "file", "local .m3u8 playlist", True)
        if path.endswith(".mpd"):
            return DetectedProtocol("dash", "file", "local DASH manifest", True)
        return DetectedProtocol("file", "file", "local filesystem path", True)
    if scheme == "file":
        return DetectedProtocol("file", "file", "file:// URI", True)
    if scheme in ("http", "https"):
        if path.endswith(".m3u8"):
            return DetectedProtocol("hls", scheme, "HTTP(S) URL ending in .m3u8")
        if path.endswith(".mpd"):
            return DetectedProtocol("dash", scheme, "HTTP(S) URL ending in .mpd")
        if first_bytes and first_bytes.lstrip()[:7] == b"#EXTM3U":
            return DetectedProtocol("hls", scheme, "HTTP(S) content begins with #EXTM3U")
        if first_bytes and first_bytes.lstrip()[:4] in (b"<?xm", b"<MPD") and b"<MPD" in first_bytes[:512]:
            return DetectedProtocol("dash", scheme, "HTTP(S) content looks like an MPD manifest")
        if first_bytes and looks_like_mpegts(first_bytes):
            return DetectedProtocol("mpegts_http", scheme, "HTTP(S) raw bytes look like MPEG-TS")
        return DetectedProtocol("http", scheme, "HTTP(S) raw byte stream")
    if scheme in ("rtsp", "rtsps"):
        return DetectedProtocol("rtsp", scheme, "RTSP URL")
    if scheme in ("rtmp", "rtmps"):
        return DetectedProtocol("rtmp", scheme, "RTMP URL")
    if scheme == "srt":
        return DetectedProtocol("srt", scheme, "SRT URL")
    if scheme in ("rtp", "udp"):
        return DetectedProtocol("rtp", scheme, "RTP/UDP address")
    if scheme in ("rtp", "rtsp"):
        return DetectedProtocol("rtsp", scheme, "RTSP URL")
    if path.endswith(".sdp"):
        return DetectedProtocol("rtp", scheme or "rtp", "SDP-described RTP stream")
    return DetectedProtocol("unknown", scheme, f"unknown scheme {scheme}")


def looks_like_mpegts(data: bytes) -> bool:
    if len(data) < 1:
        return False
    if data[0] != 0x47:
        return False
    if len(data) >= 189 and data[188] != 0x47:
        return False
    return True
