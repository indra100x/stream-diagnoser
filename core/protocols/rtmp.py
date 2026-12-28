from __future__ import annotations

from core.protocols.ffmpeg_adapter import FFmpegAdapterSpec, FFmpegRemuxAdapter


class RTMPAdapter(FFmpegRemuxAdapter):
    spec = FFmpegAdapterSpec(
        protocol="rtmp",
        display_name="RTMP/RTMPS",
        schemes=("rtmp", "rtmps"),
        limitations=(
            "RTMP chunk-level transport statistics are not exposed; only FFmpeg remuxed output is inspectable.",
            "Connection failures are reported from FFmpeg's error output without claiming packet loss.",
        ),
    )
