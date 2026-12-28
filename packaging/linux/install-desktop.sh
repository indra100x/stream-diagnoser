#!/usr/bin/env bash
# Install or remove the Linux desktop entry and icon for the current user.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
APP_DIR="${DATA_HOME}/applications"
ICON_DIR="${DATA_HOME}/icons/hicolor/scalable/apps"
DESKTOP_FILE="${APP_DIR}/stream-diagnoser.desktop"
ICON_FILE="${ICON_DIR}/stream-diagnoser.svg"
UNINSTALL=0

usage() {
  cat <<'USAGE'
Usage: packaging/linux/install-desktop.sh [--uninstall]

Installs the application menu entry and icon for the current user.
The desktop entry points at the installed `stream-diagnoser` command (or .venv/bin/stream-diagnoser).
Override the command with STREAM_DIAGNOSER_EXEC=/path/to/stream-diagnoser.
USAGE
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --uninstall) UNINSTALL=1 ;;
    --help|-h) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

if [ "$UNINSTALL" -eq 1 ]; then
  rm -f "${DESKTOP_FILE}" "${ICON_FILE}"
  if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "${APP_DIR}" >/dev/null 2>&1 || true
  fi
  echo "Removed Stream Diagnoser desktop entry and icon."
  exit 0
fi

EXEC_BIN="${STREAM_DIAGNOSER_EXEC:-}"
if [ -z "${EXEC_BIN}" ]; then
  if [ -x "${ROOT}/.venv/bin/stream-diagnoser" ]; then
    EXEC_BIN="${ROOT}/.venv/bin/stream-diagnoser"
  elif command -v stream-diagnoser >/dev/null 2>&1; then
    EXEC_BIN="$(command -v stream-diagnoser)"
  else
    echo "Could not find 'stream-diagnoser'. Install the package first:" >&2
    echo "  pip install -e '.[gui]'   (or set STREAM_DIAGNOSER_EXEC=...)" >&2
    exit 1
  fi
fi
if [ ! -x "${EXEC_BIN}" ]; then
  echo "Executable not found or not executable: ${EXEC_BIN}" >&2
  exit 1
fi

mkdir -p "${APP_DIR}" "${ICON_DIR}"
cp "${ROOT}/packaging/linux/stream-diagnoser.svg" "${ICON_FILE}"
if [[ "${EXEC_BIN}" == *" "* ]]; then
  EXEC_LINE="Exec=\"${EXEC_BIN}\" %F"
else
  EXEC_LINE="Exec=${EXEC_BIN} %F"
fi
sed "s|^Exec=.*|${EXEC_LINE}|; s|^TryExec=.*|TryExec=${EXEC_BIN}|" \
  "${ROOT}/packaging/linux/stream-diagnoser.desktop" > "${DESKTOP_FILE}"
chmod 644 "${DESKTOP_FILE}" "${ICON_FILE}"
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "${APP_DIR}" >/dev/null 2>&1 || true
fi
echo "Installed ${DESKTOP_FILE}"
echo "Installed ${ICON_FILE}"
echo "If your desktop menu does not refresh immediately, log out/in or restart the panel."
