# Packaging and Distribution (Windows and Linux)

Stream Diagnoser is a Python 3.12+ desktop application. The core is standard-library only; the
desktop UI uses optional PySide6, and media analysis invokes FFmpeg/FFprobe. This document describes
reproducible Windows and Linux packaging workflows and the checks to run before distribution.

The application code and data paths are cross-platform:

- Windows data directory: `%LOCALAPPDATA%\stream-diagnoser\`
- Linux data directory: `$XDG_DATA_HOME/stream-diagnoser/` or `~/.local/share/stream-diagnoser/`
- Override for both: `STREAM_DIAGNOSER_HOME`

## 1. Build environment

Use a clean VM/runner for each target. The package must not contain credentials, captures, or test
fixtures. Do not commit media files.

### Windows (10/11 x64)

- Python 3.12 or newer (64-bit)
- FFmpeg and FFprobe available on `PATH` during development/tests

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[gui,dev]"
pip install pyinstaller
python scripts\env_check.py --markdown
pytest
```

### Linux (x86_64 or aarch64)

- Python 3.12 or newer with `venv`/`pip`
- FFmpeg and FFprobe on `PATH`
- Qt 6 runtime system libraries. Exact package names vary by distribution; typical requirements are
  `libxcb-cursor0`, `libxkbcommon-x11-0`, `libegl1`, `libgl1`, `libfontconfig1`, `libdbus-1-3`, and
  X11/Wayland client libraries (for Debian/Ubuntu, the PySide6 wheel also needs the xcb platform
  plugins from the wheel plus these system libraries). Use `ldd` on the PyInstaller output to catch
  missing libraries.
- For AppImage builds: `appimagetool` (or set `APPIMAGETOOL=/path/to/appimagetool`) and FUSE for
  direct execution (otherwise use `--appimage-extract-and-run`)

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e ".[gui,dev]"
pip install pyinstaller
python scripts/env_check.py --markdown
pytest
```

## 2. Application entry points

- GUI console script: `stream-diagnoser` (`app.main:main`)
- Module invocation: `python -m app.main [capture]`
- Headless scripts: `python scripts/diagnose.py`, `python scripts/compare.py`,
  `python scripts/learning_info.py`

A positional capture path (used by Linux desktop file associations) is prefilled in the dashboard;
analysis starts only when the user clicks **Start diagnosis**. A single-instance file lock is not
implemented; opening two captures starts two independent windows.

When PySide6 is not installed, `app.main` exits with code 1 and prints the installation hint instead
of throwing an unstructured traceback. Headless scripts remain usable without PySide6.

## 3. Windows build (PyInstaller, onedir recommended)

Use a one-directory build first; it starts faster and makes FFmpeg bundling explicit. Confirm the
PySide6 hooks are discovered automatically by PyInstaller.

```powershell
pyinstaller `
  --name "StreamDiagnoser" `
  --windowed `
  --onedir `
  --collect-all PySide6 `
  --hidden-import app.main `
  app\main.py
```

Notes:

- `--windowed` suppresses the console; keep a console build variant for support logs.
- The current UI uses Qt-native painting; if you add `pyqtgraph` charts, add
  `--collect-all pyqtgraph`.
- Learning content, lessons, and labs are Python data/modules (no external data files to copy).
- SQLite is part of Python's standard library; no extra DLL beyond the interpreter should be needed.
- Review the generated `dist\StreamDiagnoser\` directory for test captures or local data before
  zipping. Build on a clean machine so local `STREAM_DIAGNOSER_HOME` data is not picked up.

## 4. Linux build

The Linux build helper creates a PyInstaller onedir bundle, a `.tar.gz`, and optionally an AppImage.
It checks for PySide6 and PyInstaller first and fails with actionable messages when missing.

```bash
# tarball only: dist/linux/StreamDiagnoser/ and dist/stream-diagnoser-linux-<arch>.tar.gz
./packaging/linux/build_linux.sh

# also build dist/stream-diagnoser-linux-<arch>.AppImage (requires appimagetool)
./packaging/linux/build_linux.sh --appimage

# bundle ffmpeg/ffprobe from PATH; AppRun prepends the bundled bin directory to PATH
./packaging/linux/build_linux.sh --appimage --bundle-ffmpeg
```

Output layout:

- `dist/linux/StreamDiagnoser/StreamDiagnoser` — main executable
- `dist/linux/StreamDiagnoser/stream-diagnoser.desktop` — menu entry with `Exec=StreamDiagnoser`
- `dist/linux/StreamDiagnoser/stream-diagnoser.svg` — application icon
- `dist/stream-diagnoser-linux-<arch>.tar.gz` — compressed onedir bundle
- `dist/stream-diagnoser-linux-<arch>.AppImage` — optional single-file bundle

The tarball desktop entry assumes `StreamDiagnoser` is on `PATH` or can be adjusted by the user.
The AppImage creates an `AppDir` with an `AppRun` that launches the bundled binary and sets the
bundled `usr/bin` first on `PATH` (for bundled FFmpeg/FFprobe).

### Installing the desktop entry (source/venv install)

For a pip-installed copy, install the menu entry and icon for the current user:

```bash
./packaging/linux/install-desktop.sh
# uses .venv/bin/stream-diagnoser if present, or 'stream-diagnoser' on PATH
# override with STREAM_DIAGNOSER_EXEC=/path/to/stream-diagnoser
./packaging/linux/install-desktop.sh --uninstall
```

Installed files go under `$XDG_DATA_HOME` (default `~/.local/share`):

- `applications/stream-diagnoser.desktop`
- `icons/hicolor/scalable/apps/stream-diagnoser.svg`

The script runs `update-desktop-database` when available. Log out/in or restart the desktop panel if
the menu entry does not appear immediately. The entry advertises common media MIME types; opening a
file prefills the dashboard source field.

## 5. FFmpeg/FFprobe strategy

Choose one documented strategy for release builds:

1. **Bundle binaries** next to the executable or in the bundle's `ffmpeg/` directory (Linux helper:
   `--bundle-ffmpeg`) and document how they are found; or
2. **Require system FFmpeg/FFprobe** on `PATH` and document the supported version.

At runtime, users can override tool paths in Settings. For the Linux AppImage with
`--bundle-ffmpeg`, the helper copies binaries into `AppDir/usr/bin` and `AppRun` prepends that
directory to `PATH`. For tarballs built with `--bundle-ffmpeg`, binaries are placed in
`StreamDiagnoser/ffmpeg/`; set the paths in Settings or add that directory to `PATH`.

If bundling, verify the FFmpeg build's license/redistribution terms (LGPL/GPL depending on
configuration), include required notices/source offer as applicable, and confirm the `rtsp` input
demuxer is present if live RTSP acquisition is advertised. The Linux build used for development
lacks `rtsp`; validate on the build you ship.

Do not execute downloaded media or scripts.

## 6. Local data, privacy, and retention

Redacted history and settings are stored in the platform data directory listed at the top:

- `history.sqlite3` — redacted session reports, events, findings, capture metadata
- `settings.json` — user preferences (permissions restricted to the user on POSIX)
- Learning progress is stored separately by the Learning Mode progress store (under the same
  data-directory convention, `learning_progress.json`)

Media/capture files are not copied into the data directory by default. History retention can be set
in Settings (`Keep all` or a number of days); expiry is applied on startup and when settings are
saved. Capture artifacts referenced by manifest paths remain wherever the user saved them and are
not deleted by history pruning.

## 7. Release validation checklist

### Windows (clean VM without development environment)

- [ ] App starts from Start Menu/shortcut; no missing DLL/Qt plugin errors.
- [ ] Analyze a local `.ts` capture with media checks enabled; status completes and health/coverage
      are shown; missing checks are visibly not treated as passed.
- [ ] Stop/cancel a longer analysis; UI remains responsive and session ends as cancelled.
- [ ] Compare two local captures; alignment quality, fault domain, limitations, and next-test
      guidance render; exported JSON is redacted.
- [ ] Paste a URL with `user:password` and `?token=...`; confirm credentials do not appear in the
      UI summary, logs, history database, or exported JSON/HTML.
- [ ] Attempt a localhost/private URL with local access disabled; confirm rejection. Repeat with
      explicit opt-in and confirm behavior.
- [ ] Export JSON and HTML from history; open HTML offline and confirm it is self-contained and
      properly escaped.
- [ ] Set retention to a short interval; confirm old sessions are pruned and warning text is clear.
- [ ] Learning Center opens lessons, labs show the simulated-data label, progress persists across
      restarts, and "Explain this" opens evidence-linked explanations.
- [ ] Restart app and confirm history/settings persist; confirm no media files were copied into
      app data unless explicitly requested.
- [ ] Uninstall/remove profile data; confirm no stale scheduled tasks/services were installed.

### Linux (clean VM/container with desktop session)

- [ ] Install the distro Qt/xcb runtime dependencies on a minimal system and launch the AppImage or
      tarball under both X11 and Wayland (or document the supported session). Test
      `QT_QPA_PLATFORM=wayland` / `xcb` where applicable.
- [ ] On a system without FUSE, confirm `./stream-diagnoser-linux-<arch>.AppImage
      --appimage-extract-and-run` works (and document it).
- [ ] Run `packaging/linux/install-desktop.sh`; confirm the menu entry and icon appear, opening a
      `.ts` file prefills the dashboard, and `--uninstall` removes both files.
- [ ] Repeat the analysis/cancellation, comparison, credential-redaction, local-network gate,
      report export/escape, retention, learning, and persistence checks from the Windows list.
- [ ] Verify data is stored under `$XDG_DATA_HOME/stream-diagnoser` (or `~/.local/share`) and check
      file permissions for `settings.json` and history.
- [ ] Run `ldd`/`ldd` on the bundled executable on a minimal distro to find missing shared libraries.
- [ ] If `--bundle-ffmpeg` was used, confirm `ffmpeg -version` and `ffprobe -version` run from the
      bundle, including the `rtsp` demuxer if advertised, and include license notices.

## 8. Known status

Interactive GUI validation (visual rendering/file dialogs/Wayland/X11), Windows packaging, and
Linux AppImage/tarball clean-machine validation are pending. A user-level Linux install with
PySide6-Essentials has been smoke-tested offscreen (window construction, pages, labs, background
analysis worker, history update); launch/import-fallback/desktop-entry/packaging-script checks are
covered by unit tests. The checklists above are the required acceptance gate before calling a build
release-ready.
