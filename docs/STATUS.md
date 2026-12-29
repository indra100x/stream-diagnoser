# Project Status

Last updated: 2026-12-28

## Phase summary

| Phase | Scope | Status |
|---|---|---|
| 0 | Environment/repository audit, project skeleton, environment script | Complete |
| 1 | Core contracts, models, module/adapter interfaces, orchestration, cancellation | Complete |
| 2 | Incremental MPEG-TS parser, continuity, PSI, PES, timestamps | Complete |
| 3 | Acquisition/protocol adapters (file, HTTP/TS, HLS, DASH, RTSP/RTP, RTMP, SRT) | Complete |
| 4 | Media diagnostics (FFprobe, decoders, PCM silence, frame/gap analysis, bitrate) | Complete |
| 5 | Comparative capture, alignment strategies, fault isolation, manifest/guidance | Complete |
| 6 | Deterministic correlation and root-cause rules with evidence, contradictions, uncertainty | Complete |
| 7 | Transparent configurable health scoring with coverage and no double counting | Complete |
| 8 | Desktop UI (PySide6) with background workers, comparison, learning center, history, settings | Implemented; runtime validation pending PySide6/display |
| 9 | Learning Mode curriculum, concept graph, evidence-linked explanations, labs, progress | Complete |
| 10 | Redacted JSON/HTML reports, SQLite history, CLI diagnosis/comparison, Windows/Linux packaging assets, docs | Complete |

## Implemented highlights

- **Core/analysis:** evidence/hypothesis separation, deterministic correlation and root-cause rules, transparent health scoring with coverage and no double counting, comparison alignment/fault isolation, bounded/cancellable subprocess helpers, and credential redaction.
- **Phase 4 media diagnostics:** `core/analyzers/media/{ffprobe,decoder,frame_inspector}.py` and
  `core/diagnostics/{media,audio,video,bitrate}.py`. Keeps decoded PCM silence, missing audio/video
  frames or timestamp gaps, decoder error text, and bitrate-window changes separate.
- **Phase 5 comparison:** `core/comparison/{alignment,fault_isolation,manifest,workflow}.py`.
  - Alignment methods: MPEG-TS payload fingerprints (ignores PID/continuity rewrites) with PTS/PCR
    timestamp fallback; HLS/DASH segment hashes and sequence/timeline identity; RTP
    sequence/timestamp/arrival alignment; media-timeline fallback.
  - Restamped/remuxed/transcoded streams are aligned only by timestamp when reliable; otherwise the
    result is `comparison_inconclusive`. Timestamp rate differences >5% are rejected as unrelated or
    heavily restamped timelines rather than claimed as clock drift.
  - Fault isolation distinguishes `source_or_upstream`, `between_capture_points`,
    `decoder_or_player`, and `inconclusive`. Single receiver diagnoses stay inconclusive and explain
    missing capture points/decoder comparisons.
- **Reports/history/CLI:** `reports/export.py` writes redacted JSON and self-contained HTML reports
  (escaped/embedded JSON cannot break out of its script tag); `storage/` provides a schema-versioned
  SQLite history store with session/event/finding/capture-point tables, retention pruning, atomic
  settings, and repo-level redaction checks; `scripts/diagnose.py`, `scripts/compare.py`, and
  `scripts/learning_info.py` provide headless workflows.
- **Phase 8 UI:** `ui/` contains PySide6 pages for dashboard, detailed analysis (metric cards,
  category chart, event table, timeline, findings with explain entry points), comparative
  diagnosis, Learning Center (lesson reader, labs, progress), history with export/delete, and
  settings. Blocking analysis/comparison runs on worker `QThread`s and can be cancelled. Modules
  import safely without PySide6 and report an actionable install hint when instantiated; `app.main`
  exits with a clear message when PySide6 is missing. GUI runtime/browser/worker behavior has not
  been exercised in this environment because PySide6 is unavailable.
- **Phase 9 Learning Mode:** `core/learning/` includes 43 concepts, 8 modules, 16 lessons with
  prerequisite map, 7 deterministic simulated labs, evidence-linked explanations with adjustable
  depth, progress/review persistence, search, lesson navigation, and offline CLI support.
- **Linux desktop support:** `packaging/linux/` contains a freedesktop `.desktop` entry, scalable
  SVG icon, `install-desktop.sh` user installer/uninstaller, and `build_linux.sh` (PyInstaller
  onedir tar.gz plus optional AppImage and FFmpeg/FFprobe bundling). `app.main` accepts a positional
  capture path (used by desktop file associations) and prefills the dashboard. Linux data paths use
  `$XDG_DATA_HOME/stream-diagnoser` or `~/.local/share/stream-diagnoser`, overridable with
  `STREAM_DIAGNOSER_HOME`.
- **Application controller:** `app/application.py` exposes a Qt-independent facade for session
  creation, background-safe analysis execution, report/HTML export, history queries, settings,
  retention pruning, and file comparison; `app/bootstrap.py` validates/classifies sources (local
  network URLs blocked unless explicitly enabled) and builds the engine.

## Tests

Latest run:

```text
python3 -m pytest -q
216 passed
python3 -m ruff check .
All checks passed!
```

Media tests generate pristine and intentionally damaged fixtures with FFmpeg at test time and skip
cleanly when FFmpeg/FFprobe are unavailable. Comparison tests use synthetic MPEG-TS, segment, RTP,
and media-timeline descriptors and do not require network access. New tests cover learning
content/labs/explanations/progress, reports and CLI redaction/error codes, application controller
and settings, SQLite history/redaction/retention, storage error handling, UI import/fallback
behavior, Linux desktop/packaging assets and XDG paths, and transport timestamp diagnostics.

## Known environment limitations

- FFmpeg build here lacks the `rtsp` input protocol; RTSP adapter behavior is covered by fake-tool and
  capability tests only.
- System Python has no PySide6/pyqtgraph/PyAV, but a user-level desktop install was created at
  `~/.local/share/stream-diagnoser/venv` with PySide6-Essentials; offscreen GUI smoke checks
  (main window/pages, labs, background analysis worker, history update) passed. Visual rendering,
  file dialogs, and interactive behavior still need a real display/Wayland/X11 check.
- Windows packaging and Linux tarball/AppImage clean-machine validation are still pending (see
  `docs/PACKAGING.md`).
- The UI comparative page compares two capture points (source/reference vs receiver); multi-point
  comparison beyond that is available in the core model/API but not yet exposed as a UI workflow.

## Pending work

- Validate the desktop UI interactively with PySide6 on Windows and Linux (rendering, worker
  cancellation, file dialogs, DPI, Wayland/X11); offscreen smoke checks already pass.
- Build and clean-machine test the Windows package, Linux tarball, and Linux AppImage; bundle or
  document FFmpeg distribution and licensing.
- Optional PyAV independent decoder integration when the extra is installed.
