from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ContainerInfo:
    name: str
    confidence: float
    reason: str
    is_packet_preserving: bool = True


def detect_container(first_bytes: bytes) -> ContainerInfo | None:
    if not first_bytes:
        return None
    if first_bytes.lstrip()[:7] == b"#EXTM3U":
        return ContainerInfo("hls_playlist", 0.95, "begins with #EXTM3U", False)
    stripped = first_bytes.lstrip()
    if stripped.startswith(b"<?xml") or b"<MPD" in stripped[:512]:
        return ContainerInfo("dash_manifest", 0.8, "XML/MPD manifest content", False)
    if _looks_like_ts(first_bytes):
        return ContainerInfo("mpegts", 0.95, "sync byte 0x47 at 188-byte packet boundaries", True)
    if len(first_bytes) >= 12 and first_bytes[4:8] == b"ftyp":
        return ContainerInfo("mp4", 0.95, "ISO BMFF ftyp box", not _is_fmp4_segment(first_bytes))
    if first_bytes[:4] == b"\x1a\x45\xdf\xa3":
        return ContainerInfo("matroska", 0.95, "EBML header", False)
    if first_bytes[:3] == b"FLV":
        return ContainerInfo("flv", 0.95, "FLV header", False)
    if first_bytes[:4] == b"OggS":
        return ContainerInfo("ogg", 0.9, "Ogg page header", False)
    if first_bytes[:4] == b"RIFF" and first_bytes[8:12] == b"WAVE":
        return ContainerInfo("wav", 0.95, "RIFF/WAVE header", False)
    if first_bytes[:4] == b"fLaC":
        return ContainerInfo("flac", 0.95, "FLAC marker", False)
    if first_bytes[:3] == b"ID3" or (len(first_bytes) >= 2 and first_bytes[0] == 0xFF and (first_bytes[1] & 0xE0) == 0xE0):
        return ContainerInfo("mp3", 0.7, "MPEG audio/ID3 header", False)
    if first_bytes[:5] == b"WEBM ":
        return ContainerInfo("webm", 0.8, "WebM marker", False)
    return None


def _looks_like_ts(data: bytes) -> bool:
    if len(data) < 2:
        return data[:1] == b"\x47"
    if data[0] != 0x47:
        return False
    if len(data) >= 189:
        return data[188] == 0x47
    return True


def _is_fmp4_segment(data: bytes) -> bool:
    # fMP4 segments start with styp/moof/sidx rather than a long-lived ftyp+moov progression.
    return data[4:8] == b"styp" or data[4:8] == b"moof"


def detect_protocol_from_bytes(data: bytes) -> str | None:
    info = detect_container(data)
    return info.name if info else None
