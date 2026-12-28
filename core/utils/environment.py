from __future__ import annotations

import importlib.util
import platform
import shutil
import sys
from dataclasses import asdict, dataclass, field

from core.utils.subprocess import CommandSpec, run_command

TOOL_VERSION = "0.1.0"


@dataclass
class ToolReport:
    name: str
    found: bool
    path: str | None = None
    version: str | None = None
    protocols: list[str] = field(default_factory=list)
    codecs: list[str] = field(default_factory=list)
    error: str | None = None


@dataclass
class EnvironmentReport:
    python_version: str
    python_ok: bool
    platform: str
    system: str
    application_version: str
    ffmpeg: ToolReport
    ffprobe: ToolReport
    optional_packages: dict[str, bool]
    capabilities: dict[str, bool]
    limitations: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


def _parse_ffmpeg_version(stdout: bytes) -> str | None:
    line = stdout.decode("utf-8", errors="replace").splitlines()
    if not line:
        return None
    parts = line[0].split()
    for p in parts:
        if p and p[0].isdigit():
            return p
    return line[0]


def _probe_tool(name: str, version_args: list[str], extra: tuple[list[str], list[str]] | None = None) -> ToolReport:
    path = shutil.which(name)
    if not path:
        return ToolReport(name=name, found=False, error=f"{name} not found on PATH")
    res = run_command(CommandSpec([path, *version_args], timeout=10))
    if not res.ok:
        return ToolReport(name=name, found=True, path=path, error=res.stderr_text.strip() or "version check failed")
    version = _parse_ffmpeg_version(res.stdout)
    protocols: list[str] = []
    codecs: list[str] = []
    if extra is not None:
        proto_res = run_command(CommandSpec([path, *extra[0]], timeout=15))
        if proto_res.ok:
            text = proto_res.stdout_text
            marker = "Input:"
            if marker in text:
                text = text.split(marker, 1)[1]
            if "Output:" in text:
                text = text.split("Output:", 1)[0]
            protocols = sorted({tok for tok in text.split() if tok.isalpha()})
        codec_res = run_command(CommandSpec([path, *extra[1]], timeout=15))
        if codec_res.ok:
            for line in codec_res.stdout_text.splitlines():
                fields = line.split()
                if len(fields) >= 2 and fields[0].startswith(("D", "E")):
                    codecs.append(fields[1])
    return ToolReport(name=name, found=True, path=path, version=version, protocols=protocols, codecs=sorted(set(codecs)))


def collect_environment_report() -> EnvironmentReport:
    py_ok = sys.version_info >= (3, 12)
    ffmpeg = _probe_tool(
        "ffmpeg",
        ["-hide_banner", "-version"],
        extra=(
            ["-hide_banner", "-protocols"],
            ["-hide_banner", "-codecs"],
        ),
    )
    ffprobe = _probe_tool("ffprobe", ["-hide_banner", "-version"])
    optional = {
        name: importlib.util.find_spec(name) is not None
        for name in ("PySide6", "pyqtgraph", "av", "pytest", "sqlalchemy")
    }
    proto_set = set(ffmpeg.protocols)
    required_input = ["file", "http", "https", "hls", "rtsp", "rtmp", "srt", "udp", "rtp"]
    missing_proto = [p for p in required_input if p not in proto_set] if ffmpeg.found else required_input
    codec_set = set(ffmpeg.codecs)
    capabilities = {
        "mpegts_analysis": True,
        "ffmpeg_available": ffmpeg.found,
        "ffprobe_available": ffprobe.found,
        "hls": "hls" in proto_set,
        "dash": "dash" in proto_set or "http" in proto_set,
        "rtsp_rtp": "rtsp" in proto_set and "rtp" in proto_set,
        "rtmp": "rtmp" in proto_set,
        "srt": "srt" in proto_set,
        "aac_decode": "aac" in codec_set,
        "h264_decode": "h264" in codec_set,
    }
    limitations: list[str] = []
    if not py_ok:
        limitations.append(f"Python 3.12+ required; found {platform.python_version()}")
    if not ffmpeg.found or not ffprobe.found:
        limitations.append("FFmpeg/FFprobe missing: acquisition and media diagnostics are unavailable")
    if missing_proto and ffmpeg.found:
        limitations.append("FFmpeg build is missing input protocols: " + ", ".join(missing_proto))
    if not optional.get("PySide6"):
        limitations.append("PySide6 not installed: desktop UI cannot start in this environment (diagnostic core and CLI still work)")
    if not optional.get("av"):
        limitations.append("PyAV not installed: optional independent decoder path unavailable; FFmpeg subprocess decoding is still used")
    system = platform.system()
    if system == "Linux":
        limitations.append("Windows packaging and clean-machine checks must still be verified on Windows")
        limitations.append("Linux desktop bundle/AppImage builds require PySide6 + PyInstaller and distro-level validation")
    elif system == "Windows":
        limitations.append("Linux desktop bundle/AppImage builds must still be verified on Linux")
    else:
        limitations.append(f"Windows and Linux packaging/clean-machine checks must still be verified (current platform: {system})")
    limitations.append("Learning labs use clearly labeled synthetic data and are offline-only")
    return EnvironmentReport(
        python_version=platform.python_version(),
        python_ok=py_ok,
        platform=platform.platform(),
        system=platform.system(),
        application_version=TOOL_VERSION,
        ffmpeg=ffmpeg,
        ffprobe=ffprobe,
        optional_packages=optional,
        capabilities=capabilities,
        limitations=limitations,
    )


def report_to_markdown(report: EnvironmentReport) -> str:
    c = report.capabilities
    lines = [
        "# Environment Report",
        "",
        f"- Application version: `{report.application_version}`",
        f"- Python: `{report.python_version}` (>=3.12: {'yes' if report.python_ok else 'NO'})",
        f"- Platform: `{report.platform}`",
        f"- FFmpeg: `{report.ffmpeg.version or 'not available'}` at `{report.ffmpeg.path or '-'}`",
        f"- FFprobe: `{report.ffprobe.version or 'not available'}` at `{report.ffprobe.path or '-'}`",
        "",
        "## Capabilities",
        "",
    ]
    for key, value in c.items():
        lines.append(f"- `{key}`: {'yes' if value else 'NO'}")
    lines += ["", "## FFmpeg input protocols", "", ", ".join(report.ffmpeg.protocols) or "(none detected)"]
    lines += ["", "## Optional Python packages", ""]
    for name, present in report.optional_packages.items():
        lines.append(f"- `{name}`: {'installed' if present else 'missing'}")
    lines += ["", "## Platform limitations and notes", ""]
    for limit in report.limitations:
        lines.append(f"- {limit}")
    lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    import json

    rep = collect_environment_report()
    print(json.dumps(rep.to_dict(), indent=2))
