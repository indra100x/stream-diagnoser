from __future__ import annotations

from dataclasses import dataclass, field

# Map FFprobe codec names to friendly codec family names.
_KNOWN_CODECS = {
    "aac": "AAC",
    "aac_latm": "AAC LATM",
    "mp3": "MPEG Audio Layer III",
    "mp2": "MPEG Audio Layer II",
    "ac3": "AC-3",
    "eac3": "E-AC-3",
    "h264": "H.264/AVC",
    "hevc": "H.265/HEVC",
    "mpeg2video": "MPEG-2 Video",
    "vp8": "VP8",
    "vp9": "VP9",
    "av1": "AV1",
}


@dataclass
class CodecInfo:
    raw_name: str
    family: str
    kind: str = "unknown"
    decoder_available: bool | None = None
    notes: list[str] = field(default_factory=list)


def describe_codec(codec_name: str | None, kind: str = "unknown") -> CodecInfo | None:
    if not codec_name:
        return None
    lowered = codec_name.lower()
    family = _KNOWN_CODECS.get(lowered, codec_name)
    notes: list[str] = []
    if lowered not in _KNOWN_CODECS:
        notes.append("codec not in built-in family table; using reported name")
    return CodecInfo(raw_name=codec_name, family=family, kind=kind, notes=notes)


def supported_codec_families() -> list[str]:
    return sorted(set(_KNOWN_CODECS.values()))
