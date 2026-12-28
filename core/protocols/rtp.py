from __future__ import annotations

from core.protocols.ffmpeg_adapter import FFmpegAdapterSpec, FFmpegRemuxAdapter


class RTPAdapter(FFmpegRemuxAdapter):
    spec = FFmpegAdapterSpec(
        protocol="rtp",
        display_name="RTP/UDP stream",
        schemes=("rtp", "udp"),
        can_handle_extensions=(".sdp",),
        limitations=(
            "RTP sequence numbers, SSRC, and arrival timing are not exposed by FFmpeg remuxing.",
            "A raw RTP URL may require codec/SDP information; unsupported inputs fail clearly instead of guessing.",
            "UDP streams cannot confirm per-packet loss without lower-layer capture statistics.",
        ),
    )

    def can_handle(self, source: str) -> bool:
        lowered = source.strip().lower()
        path = lowered.split("?", 1)[0]
        if lowered.startswith(("rtp://", "udp://")):
            return True
        return path.endswith(".sdp")
