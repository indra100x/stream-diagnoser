from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def _run(args: list[str], cwd: Path | None = None) -> None:
    proc = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise RuntimeError(f"Fixture command failed ({args[:6]}): {proc.stderr[-500:]}")


def write_fake_script(path: Path, body: str) -> str:
    path.write_text("#!/usr/bin/env python3\n" + body, encoding="utf-8")
    path.chmod(0o755)
    return str(path)


def generate_media_fixtures(directory: Path) -> dict[str, Path]:
    """Create known-good and intentionally damaged media fixtures with FFmpeg."""
    directory.mkdir(parents=True, exist_ok=True)
    ffmpeg = "ffmpeg"
    fixtures: dict[str, Path] = {}
    clean_ts = directory / "clean.ts"
    _run([
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
        "-t", "3",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g", "25",
        "-c:a", "aac", "-b:a", "64k", "-f", "mpegts", str(clean_ts),
    ])
    fixtures["clean_ts"] = clean_ts

    silence = directory / "silence.aac"
    _run([
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono",
        "-t", "2", "-c:a", "aac", "-f", "adts", str(silence),
    ])
    fixtures["silence_aac"] = silence

    truncated = directory / "truncated.ts"
    truncated.write_bytes(clean_ts.read_bytes()[:90_000])
    fixtures["truncated_ts"] = truncated

    video_gap = directory / "video_gap.ts"
    _run([
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25",
        "-t", "3",
        "-vf", "select='not(between(n,30,50))'", "-fps_mode", "passthrough",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g", "25",
        "-an", "-f", "mpegts", str(video_gap),
    ])
    fixtures["video_gap_ts"] = video_gap

    a1 = directory / "audio_part1.ts"
    a2 = directory / "audio_part2.ts"
    for target, offset_args in ((a1, []), (a2, ["-output_ts_offset", "2"])):
        _run([
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
            "-t", "1", "-c:a", "aac", "-b:a", "64k", "-vn",
            "-f", "mpegts", *offset_args, str(target),
        ])
    audio_gap = directory / "audio_gap.ts"
    audio_gap.write_bytes(a1.read_bytes() + a2.read_bytes())
    fixtures["audio_gap_ts"] = audio_gap
    fixtures["audio_part1_ts"] = a1
    fixtures["audio_part2_ts"] = a2

    part1 = directory / "res_part1.ts"
    part2 = directory / "res_part2.ts"
    _run([
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25", "-t", "1",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-an",
        "-f", "mpegts", str(part1),
    ])
    _run([
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "testsrc=size=640x480:rate=25", "-t", "1",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-an",
        "-f", "mpegts", str(part2),
    ])
    concat_list = directory / "res_concat.txt"
    concat_list.write_text(f"file '{part1}'\nfile '{part2}'\n", encoding="utf-8")
    res_change = directory / "resolution_change.ts"
    _run([
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(res_change),
    ])
    fixtures["resolution_change_ts"] = res_change
    return fixtures
