# Changelog

All notable changes to TruckDiag Pro are listed here, one section per stage
(format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)).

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
