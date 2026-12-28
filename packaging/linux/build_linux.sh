#!/usr/bin/env bash
# Build a self-contained Linux desktop bundle (tar.gz) and optionally an AppImage.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
OUT_DIR="${ROOT}/dist/linux"
WORK_DIR="${ROOT}/build/linux"
APPDIR="${ROOT}/build/appdir/StreamDiagnoser.AppDir"
APPIMAGETOOL="${APPIMAGETOOL:-appimagetool}"
BUILD_APPIMAGE=0
BUNDLE_FFMPEG=0

usage() {
  cat <<'USAGE'
Usage: packaging/linux/build_linux.sh [--appimage] [--bundle-ffmpeg] [--help]

Builds dist/linux/StreamDiagnoser (PyInstaller onedir) and a compressed tar.gz.
Requires Python 3.12+, PySide6, and PyInstaller (`pip install pyinstaller`).

Options:
  --appimage       Also build an AppDir and invoke appimagetool (or $APPIMAGETOOL).
  --bundle-ffmpeg  Copy ffmpeg and ffprobe found on PATH into the bundle. For AppImage,
                   AppRun prepends its bin directory to PATH. Check FFmpeg licensing before
                   redistributing binaries.
  --help           Show this help.
USAGE
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --appimage) BUILD_APPIMAGE=1 ;;
    --bundle-ffmpeg) BUNDLE_FFMPEG=1 ;;
    --help|-h) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

command -v python3 >/dev/null 2>&1 || { echo "python3 is required" >&2; exit 1; }
if ! python3 -c "import PySide6" >/dev/null 2>&1; then
  echo "PySide6 is required. Install with: pip install -e '.[gui]'" >&2
  exit 1
fi
if ! python3 -m PyInstaller --version >/dev/null 2>&1; then
  echo "PyInstaller is required. Install with: pip install pyinstaller" >&2
  exit 1
fi
if [ "$BUNDLE_FFMPEG" -eq 1 ]; then
  command -v ffmpeg >/dev/null 2>&1 || { echo "ffmpeg not found on PATH" >&2; exit 1; }
  command -v ffprobe >/dev/null 2>&1 || { echo "ffprobe not found on PATH" >&2; exit 1; }
fi

mkdir -p "${OUT_DIR}" "${WORK_DIR}"
echo "Building StreamDiagnoser onedir with PyInstaller..."
python3 -m PyInstaller \
  --noconfirm --clean \
  --name StreamDiagnoser \
  --windowed \
  --onedir \
  --collect-all PySide6 \
  --hidden-import app.main \
  --distpath "${OUT_DIR}" \
  --workpath "${WORK_DIR}" \
  --specpath "${WORK_DIR}" \
  "${ROOT}/app/main.py"

BUNDLE_DIR="${OUT_DIR}/StreamDiagnoser"
if [ "$BUNDLE_FFMPEG" -eq 1 ]; then
  mkdir -p "${BUNDLE_DIR}/ffmpeg"
  cp "$(command -v ffmpeg)" "${BUNDLE_DIR}/ffmpeg/ffmpeg"
  cp "$(command -v ffprobe)" "${BUNDLE_DIR}/ffmpeg/ffprobe"
  echo "Copied FFmpeg/FFprobe into ${BUNDLE_DIR}/ffmpeg"
fi
cp "${ROOT}/packaging/linux/stream-diagnoser.svg" "${BUNDLE_DIR}/stream-diagnoser.svg"
sed -e 's/^Exec=stream-diagnoser/Exec=StreamDiagnoser/' \
  -e 's/^TryExec=stream-diagnoser/TryExec=StreamDiagnoser/' \
  "${ROOT}/packaging/linux/stream-diagnoser.desktop" > "${BUNDLE_DIR}/stream-diagnoser.desktop"

ARCH="$(uname -m)"
TARBALL="${ROOT}/dist/stream-diagnoser-linux-${ARCH}.tar.gz"
tar -C "${OUT_DIR}" -czf "${TARBALL}" StreamDiagnoser
echo "Created ${TARBALL}"

if [ "$BUILD_APPIMAGE" -eq 1 ]; then
  if ! command -v "${APPIMAGETOOL}" >/dev/null 2>&1 && [ ! -x "${APPIMAGETOOL}" ]; then
    echo "appimagetool not found. Set APPIMAGETOOL=/path/to/appimagetool or install it." >&2
    exit 1
  fi
  rm -rf "${APPDIR}"
  mkdir -p "${APPDIR}/usr/bin" \
    "${APPDIR}/usr/share/icons/hicolor/scalable/apps" \
    "${APPDIR}/usr/share/applications"
  cp -a "${BUNDLE_DIR}" "${APPDIR}/usr/bin/StreamDiagnoser"
  cp "${ROOT}/packaging/linux/stream-diagnoser.svg" \
    "${APPDIR}/usr/share/icons/hicolor/scalable/apps/stream-diagnoser.svg"
  cp "${APPDIR}/usr/share/icons/hicolor/scalable/apps/stream-diagnoser.svg" \
    "${APPDIR}/stream-diagnoser.svg"
  sed -e 's/^Exec=stream-diagnoser/Exec=StreamDiagnoser/' \
    -e 's/^TryExec=stream-diagnoser/TryExec=StreamDiagnoser/' \
    "${ROOT}/packaging/linux/stream-diagnoser.desktop" > "${APPDIR}/stream-diagnoser.desktop"
  cp "${APPDIR}/stream-diagnoser.desktop" "${APPDIR}/usr/share/applications/stream-diagnoser.desktop"
  if [ "$BUNDLE_FFMPEG" -eq 1 ]; then
    cp "$(command -v ffmpeg)" "${APPDIR}/usr/bin/ffmpeg"
    cp "$(command -v ffprobe)" "${APPDIR}/usr/bin/ffprobe"
  fi
  cat > "${APPDIR}/AppRun" <<'APPRUN'
#!/usr/bin/env bash
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
export PATH="${HERE}/usr/bin:${PATH}"
exec "${HERE}/usr/bin/StreamDiagnoser/StreamDiagnoser" "$@"
APPRUN
  chmod +x "${APPDIR}/AppRun"
  case "${ARCH}" in
    x86_64|amd64) APPIMAGE_ARCH="x86_64" ;;
    aarch64|arm64) APPIMAGE_ARCH="aarch64" ;;
    *) APPIMAGE_ARCH="${ARCH}" ;;
  esac
  APPIMAGE_PATH="${ROOT}/dist/stream-diagnoser-linux-${APPIMAGE_ARCH}.AppImage"
  ARCH="${APPIMAGE_ARCH}" "${APPIMAGETOOL}" "${APPDIR}" "${APPIMAGE_PATH}"
  chmod +x "${APPIMAGE_PATH}"
  echo "Created ${APPIMAGE_PATH}"
fi
