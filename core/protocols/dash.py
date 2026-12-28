from __future__ import annotations

from core.protocols.ffmpeg_adapter import FFmpegAdapterSpec, FFmpegRemuxAdapter


class DASHAdapter(FFmpegRemuxAdapter):
    spec = FFmpegAdapterSpec(
        protocol="dash",
        display_name="MPEG-DASH",
        schemes=("http", "https"),
        can_handle_extensions=(".mpd",),
        limitations=(
            "DASH acquisition uses FFmpeg remuxing; segment identities from the MPD are not aligned packet-by-packet.",
            "DRM-protected manifests are not circumvented.",
        ),
    )

    def can_handle(self, source: str) -> bool:
        lowered = source.strip().lower()
        path = lowered.split("?", 1)[0].split("#", 1)[0]
        return path.endswith(".mpd")
