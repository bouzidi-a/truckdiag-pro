# Stage 00 — Foundations

Branch: `stage/00-foundations` · Depends on: nothing · Read first: `CLAUDE.md`, `docs/stages/README.md`,
`docs/00-original-spec.md` §1, §11, §13, §14.

## Decisions (owner accepted the defaults on 2026-10-21)
- D2 GUI toolkit — **PySide6**.
- D3 ORM — **SQLAlchemy 2.0 + Alembic**.
- D8 Python — **3.12**.
- D12 Arabic — **not in v1**, but language loading must not assume left-to-right only.
- D14 Licence — **private/proprietary**; only add dependencies with LGPL/MIT/BSD/Apache licences.
- i18n format (chosen during the stage) — **flat JSON files** `app/i18n/en.json`, `fr.json`; see the docstring
  in `app/i18n/__init__.py`. Language switches live, without restart.

## Goal
A runnable, empty but well-structured application: it starts, shows the main window with every tab as a
placeholder, switches dark/light theme and English/French, stores settings, writes an audit log, and has a
migrated SQLite database. Everything later stages need as plumbing exists and is tested.

## Scope in
- Project layout (from spec §1):
  ```
  app/            main.py, gui/, core/, communication/, protocols/, models/, services/, reports/, utils/, i18n/
  databases/      (runtime DB location for dev; real location is the user data dir)
  profiles/  plugins/  tests/  docs/  migrations/ (Alembic)
  pyproject.toml  requirements.txt  requirements-dev.txt  CHANGELOG.md  .gitignore
  ```
- `pyproject.toml` with pinned versions; `requirements.txt` generated from it.
- Configuration with Pydantic v2 settings: data directory (Windows `%LOCALAPPDATA%\TruckDiagPro`, via
  `platformdirs`), language, theme, stale timeout default, log level. Saved as a settings file in the data dir.
- Logging: rotating app log file + console in dev.
- **Audit log service** (`app/services/audit.py`): `audit.record(category, action, details: dict)`, written to
  the `audit_logs` table with UTC timestamp, app version, session id (nullable). Categories at least:
  `app`, `connection`, `scan`, `command`, `user_action`, `safety`. Append-only — no update/delete API.
- Database: SQLAlchemy 2.0 engine/session factory, Alembic set up, first migration creating `app_meta`
  (schema version, created_at) and `audit_logs` (id, ts, category, action, details JSON, session_id) with
  indexes on ts and session_id. SQLite in WAL mode, foreign keys on.
- i18n: language files (`app/i18n/en.json`, `fr.json` or Qt `.ts` — choose one and document it), a `tr()`
  helper, live language switch without restart if practical (restart acceptable, document it).
- GUI shell (PySide6): main window, tabs from spec §13 as placeholders — Dashboard, Connection & Connector, Vehicle profile,
  Fault codes, Live data, Graphs, Circuit assistant, Air/brake assistant, Test plan, Reports, Settings,
  Learning mode. Status bar with connection-state placeholder ("Not connected") and a permanent
  **mode indicator** (later shows SIMULATION / LISTEN-ONLY / READ REQUESTS / WRITE ARMED).
- Settings tab working: language, theme, data folder (read-only display), stale timeout.
- Dark and light themes (Qt stylesheet or palette), large touch-friendly buttons (min height ~44 px).
- About dialog with the safety statement ("diagnostics only, no programming, no security bypass").
- `python -m app` starts the app. `CHANGELOG.md` created.

## Scope out
- Any CAN, J1939, simulator or vehicle code (stages 01+).
- Domain tables (vehicles, sessions, faults …) — added by later stages through their own migrations.

## Files / modules to create
`app/main.py`, `app/__main__.py`, `app/core/config.py`, `app/core/logging_setup.py`, `app/core/paths.py`,
`app/models/base.py`, `app/models/audit.py`, `app/services/audit.py`, `app/services/db.py`,
`app/i18n/__init__.py` + language files, `app/gui/main_window.py`, `app/gui/theme.py`,
`app/gui/tabs/*.py` (placeholders), `app/gui/tabs/settings_tab.py`, `migrations/` (Alembic env + first
revision), `tests/conftest.py` (temp data dir + temp DB fixture), tests listed below.

## Data / DB changes
Migration `0001_initial`: `app_meta`, `audit_logs`.

## Safety constraints
- Audit log is append-only by API; app start/stop and settings changes are audited.
- The About dialog and README state the diagnostics-only scope.
- No network access anywhere in the app (offline-first); no telemetry.

## Tests required
- Config: defaults, load/save round trip, invalid values rejected by Pydantic.
- Migrations: upgrade to head and downgrade to base on a temp DB.
- Audit: records are written with timestamps; no public update/delete method exists.
- i18n: every key in `en` exists in `fr` and vice versa (test fails on a missing key); `tr()` falls back to
  English with a logged warning.
- GUI smoke test with `pytest-qt`: main window opens, all 12 tabs present, theme switch works.

## Definition of done
- `python -m app` opens the window on Windows 11 in both themes and both languages.
- `pytest` all green; migrations up/down tested; CHANGELOG updated; stage status set to
  `awaiting owner review`.

## Owner checks before approving
1. Start the app; see all 12 tabs; switch to French and back; switch dark/light.
2. Buttons are big enough for workshop use (gloves, touchscreen if used).
3. Change a setting, restart, setting is kept.
4. Confirm the About text and the French wording are acceptable.
