# Stream Diagnoser

A desktop instrument for Windows and Linux that inspects live streams and recorded media, detects
technical faults, correlates evidence, and explains likely causes — with an integrated,
offline-capable learning system that teaches streaming diagnostics from zero.

Design goals and full architecture live in [`architecture.md`](architecture.md); the mandatory
build rules and phase plan live in [`agent.md`](agent.md).

## What it does (and does not) claim

- Reports **observations** separately from **hypotheses**, each with stable codes, severity,
  evidence, time ranges, detector version, and confidence.
- Never invents metrics. Checks that were not performed are shown as **not analyzed**, not as
  passed.
- From a single receiver-side capture, refuses to claim source-vs-network certainty and
  explains what additional capture point would resolve the ambiguity.
- Redacts credentials and sensitive URL parameters in logs and reports.
- Uses subprocess argument arrays (never shell interpolation) for FFmpeg/FFprobe.

## Requirements

- Python **3.12+** (tested on 3.14).
- FFmpeg and FFprobe on `PATH` for acquisition and media diagnostics.
- Optional: `PySide6` (installed via the lighter `PySide6-Essentials` package) for the desktop UI;
  `av` for an independent decoder path. Headless diagnosis, comparison, reports, and Learning Mode
  work without PySide6.

## Quick setup

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"          # core has no runtime dependencies
pip install -e ".[gui]"          # optional desktop UI
python scripts/env_check.py --markdown
pytest
```

### Windows notes

- Install FFmpeg (e.g. winget or a gyan.dev build) and make sure `ffmpeg` and `ffprobe` resolve
  from `cmd.exe` (`where ffmpeg`).
- `pip install -e ".[gui,dev]"` installs PySide6. The UI entry point is the `stream-diagnoser`
  console script or `python -m app.main` after installation (`python app/main.py` also works).
  Without PySide6, `app.main` prints a clear install hint and exits with status 1.
- Packaging with PyInstaller is documented in [`docs/PACKAGING.md`](docs/PACKAGING.md).

### Linux notes

- Install FFmpeg (`ffmpeg`/`ffprobe`) and Qt 6 runtime libraries for PySide6 (commonly
  `libxcb-cursor0`, `libxkbcommon-x11-0`, `libegl1`, `libgl1`, plus X11/Wayland client libraries;
  package names vary by distribution).
- `pip install -e ".[gui,dev]"` installs the UI. Launch with `stream-diagnoser [capture]` or
  `python -m app.main [capture]`; a positional capture is prefilled in the dashboard.
  `./packaging/linux/install-desktop.sh` installs a menu entry and icon under
  `$XDG_DATA_HOME` (default `~/.local/share`).
- Build a Linux tarball or AppImage with `./packaging/linux/build_linux.sh` (add `--appimage`
  and/or `--bundle-ffmpeg`). See [`docs/PACKAGING.md`](docs/PACKAGING.md) for Qt runtime
  prerequisites, output paths, and clean-machine checks.
- App data lives in `$XDG_DATA_HOME/stream-diagnoser` or `~/.local/share/stream-diagnoser`
  (override with `STREAM_DIAGNOSER_HOME`).

## Command-line usage

Analyze a capture offline without the GUI:

```bash
# MPEG-TS focused harness
python scripts/analyze_ts.py path/to/capture.ts --json

# Full offline diagnosis (transport + timestamps + media + hypotheses + score)
python scripts/diagnose.py path/to/capture.ts --output report.json --html report.html

# Compare two captures (comparative fault isolation)
python scripts/compare.py source.ts receiver.ts --session-id demo
```

Learning content and labs work offline from the Learning Center in the UI, or via:

```bash
python scripts/learning_info.py --list                 # modules, lessons, concepts
python scripts/learning_info.py --lesson lesson.playback.buffer-behavior --html
python scripts/learning_info.py --labs --lab lab.ts_packet_fields
python scripts/learning_info.py --explain TS_CONTINUITY_GAP --depth technical
python scripts/learning_info.py --progress
```

### Desktop UI

With PySide6 installed, `stream-diagnoser` (or `python -m app.main`) opens the desktop UI:

- **Dashboard** — source input, local-network opt-in, media-check toggle, live health/coverage
  cards, latest hypotheses. Opening the app with a capture path or a Linux file association
  prefills this input.
- **Detailed analysis** — category chart, event table with filtering, timeline, event/finding
  details, and "Explain this" entry points into Learning Mode.
- **Comparative diagnosis** — two-capture source/reference vs receiver comparison with alignment
  quality, fault domain, evidence, limitations, next observation points, and JSON export.
- **Learning Center** — lesson path, lesson reader, simulated labs, and progress/review.
- **History** — searchable redacted SQLite session history with open, JSON/HTML export, delete, and
  retention pruning.
- **Settings** — local-network policy, media checks, retention, FFmpeg/FFprobe paths.

Blocking analysis and comparison run on worker threads with cancellation so the window stays
responsive. Reports/history are stored locally in redacted form; media is not copied into app data
by default.

## Repository layout

The layout follows `architecture.md`:

- `core/models` — frozen-ish contracts: streams, capture points, diagnostic events,
  findings/hypotheses, health reports.
- `core/analyzers/mpegts` — incremental 188-byte MPEG-TS parser, continuity, PSI, PES,
  timestamps. Keep raw offsets so findings are reproducible.
- `core/protocols` — capability-declaring adapters (`file`, `http`, HLS, DASH, RTSP/RTP, RTMP,
  SRT) built on raw byte streaming or FFmpeg subprocesses.
- `core/diagnostics` — modules turning raw parse observations into diagnostic events
  (transport, timestamps, network, audio, video, buffering, bitrate).
- `core/comparison` — capture roles, alignment strategies, fault isolation.
- `core/analysis` — deterministic correlation/root-cause rules, scoring, recommendations.
- `core/learning` — curriculum, concept graph, lessons, evidence-linked explanations,
  interactive labs, progress persistence.
- `core/engine` — session manager, event bus, orchestrator.
- `app` — entry point and Qt-independent application controller/bootstrap.
- `ui` — PySide6 screens/widgets, worker threads for blocking work, and import fallback when
  PySide6 is absent.
- `storage`, `reports` — SQLite history/settings persistence and reproducible redacted JSON/HTML
  reports.
- `tests` — unit, integration, comparison, fixtures, performance.

## Current phase status

See [`docs/STATUS.md`](docs/STATUS.md) for the latest phase report, known limitations, tests run,
and acceptance status. Phases 0–10 are implemented with Windows and Linux packaging assets, and
covered by the test suite plus a clean `ruff` check. Runtime validation of the PySide6 UI and
Windows/Linux package builds remains pending an environment with PySide6 and a display; see
[`docs/PACKAGING.md`](docs/PACKAGING.md).

## Environment report

The most recent generated audit is in [`docs/environment-report.md`](docs/environment-report.md).
