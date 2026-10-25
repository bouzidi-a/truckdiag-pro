# Changelog

All notable changes to TruckDiag Pro are listed here, one section per stage
(format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)).

## [0.2.0] — Stage 01 CAN layer — awaiting owner review

### Added
- CAN frame model (11-bit and 29-bit identifiers, CAN 2.0, up to 8 bytes, timestamps).
- `HardwareInterface` base class and interface registry (real adapters plug in at stage 07).
- Simulator interface with a minimal simulated truck network on a private in-process bus: periodic 29-bit
  frames, wrong-bitrate behaviour (error frames only), ignition off, link loss, bus-state changes.
- `CanFrameListener`: background reading, frames/s, bus-load estimate, unique IDs, error frames, warnings for
  no traffic, overload, error frames, error-warning / error-passive / bus-off; automatic reconnection with
  back-off after a link loss.
- Transmit guard, **listen-only** (owner decision D9): every transmit attempt is refused and audited; tests
  prove no application code sends frames or opens a real bus.
- Raw CAN recording to BLF files in `%LOCALAPPDATA%\TruckDiagPro\can_logs`, with a `can_logs` database
  record (migration `0002`).
- Connection tab: interface, bitrate (125/250/500/1000 kbit/s), channel, connect/disconnect, bus status panel,
  red warning banner, raw frame table with pause and ID filter, record button; status bar shows the connection
  and SIMULATION · LISTEN-ONLY. Every connection, bitrate change, bus event and recording is audited.
- Tests: 115 in total, including a 5-second load test at about 2,000 frames/s proving the window stays responsive.

### Fixed
- Bus-load calculation reworked to constant time per frame (it froze the window under heavy traffic).

## [0.1.0] — Stage 00 Foundations — awaiting owner review

### Added
- Project layout from the spec (`app/` with `core`, `gui`, `models`, `services`, `i18n`, and empty
  `communication`, `protocols`, `reports`, `utils` packages for later stages; `databases/`, `profiles/`,
  `plugins/`, `migrations/`, `tests/`), `pyproject.toml` and pinned `requirements*.txt` (Python 3.12).
- Settings validated with Pydantic (language, theme, stale-value timeout, log level), stored in
  `%LOCALAPPDATA%\TruckDiagPro\settings.json`; a broken settings file is kept as `settings.json.bad`.
- Rotating log file in `%LOCALAPPDATA%\TruckDiagPro\logs\`.
- SQLite database with SQLAlchemy 2.0 and Alembic migrations (WAL mode, foreign keys on); first migration
  `0001` creates `app_meta` and `audit_logs`.
- Append-only audit log service (categories: app, connection, scan, command, user_action, safety); updates and
  deletes are refused. App start/stop and every settings change are audited.
- English and French language files (JSON) with live language switching; right-to-left ready for a later
  Arabic file.
- Main window with the 12 tabs from the spec (placeholders naming the stage that builds each screen), working
  Settings tab, dark and light themes, 44 px minimum control height, status bar with connection state and mode
  indicator, About dialog with the diagnostics-only safety statement.
- 57 automated tests (config, migrations up/down, models vs migrations, audit immutability, translations
  complete in both languages, no hard-coded GUI text, no network imports, GUI smoke tests).
