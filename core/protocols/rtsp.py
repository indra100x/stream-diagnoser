from __future__ import annotations

from core.protocols.ffmpeg_adapter import FFmpegAdapterSpec, FFmpegRemuxAdapter


class RTSPAdapter(FFmpegRemuxAdapter):
    spec = FFmpegAdapterSpec(
        protocol="rtsp",
        display_name="RTSP/RTP session",
        schemes=("rtsp", "rtsps"),
        limitations=(
            "RTSP/RTP transport sequence numbers, SSRC, and original RTP packet timing are not exposed by this adapter.",
            "Session authentication credentials must be supplied in the URL by the user; they are redacted from logs and reports.",
        ),
    )
