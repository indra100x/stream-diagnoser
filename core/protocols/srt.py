from __future__ import annotations

from core.protocols.ffmpeg_adapter import FFmpegAdapterSpec, FFmpegRemuxAdapter


class SRTAdapter(FFmpegRemuxAdapter):
    spec = FFmpegAdapterSpec(
        protocol="srt",
        display_name="Secure Reliable Transport (SRT)",
        schemes=("srt",),
        limitations=(
            "SRT native transport statistics (retransmits, RTT, loss) are not exposed unless the FFmpeg build provides them in logs; availability is recorded as a limitation.",
            "Only FFmpeg remuxed output is inspectable.",
        ),
        exposed_transport_stats=("ffmpeg_decode_stats", "ffmpeg_exit_code", "srt_log_stats_if_present"),
    )
