# Changelog

All notable changes to TruckDiag Pro are listed here, one section per stage
(format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)).

## [0.3.0] — Stage 02 J1939 core (passive) — awaiting owner review

### Decisions (owner, 2026-10-25)
- D9: stay **listen-only**. Stage 02 is built passively: nothing is sent (no requests, no CTS replies, no
  address claim, no "Enable read requests" button). DM2 and ECU identification appear only if overheard.
- D13: tool address 0xF9 recorded; unused until read requests exist.
- D16: DTCs decoded with the version-4 layout; CM = 1 codes flagged "legacy format — requires verification".

### Added
- J1939 decoding in `app/protocols/j1939/`: 29-bit identifier parsing/building (priority, EDP, DP, PF, PS,
  SA, PDU1/PDU2, PGN, destination), `J1939Message`, PGN constants each with its SAE J1939 source.
- Transport protocol receiver (J1939-21): BAM and overheard RTS/CTS reassembly up to 1785 bytes, sequence
  checks, T1–T4 timeouts, connection-abort handling.
- 64-bit NAME parsing/building and passive address-claim tracking (conflicts, "cannot claim").
- DM1/DM2 decoding (J1939-73): four lamps with flash state, SPN/FMI/OC/CM per DTC, "no DTC" pattern,
  OC 127 = not available, CM = 1 flagged (D16); raw bytes and source address kept.
- Identification decoding (Component ID, Software ID, ECU ID, VIN) for overheard messages.
- Request builder limited to a read-only whitelist (not used by the application while listen-only).
- `J1939Parser` service on top of `CanFrameListener` (layer 5) and passive `EcuDiscovery`: ECU list with
  NAME, usual role of the address (small table with source), frames/s, DM1/DM2, identification.
- Database migration `0003`: `ecus` and `dtc_readings`. A DTC reading is stored when an ECU's DM1/DM2 content
  changes; every ECU found, address claim, DM change and the end-of-connection summary are audited (`scan`).
- Simulated ECUs on the private simulator bus: engine 0x00 (DM1 SPN 110/FMI 0/OC 3 and SPN 100/FMI 1/OC 1,
  amber lamp; DM2 SPN 636/FMI 2/OC 5), transmission 0x03 (DM1 SPN 177/FMI 0/OC 2 and SPN 523/FMI 9/OC n/a with
  CM = 1, amber lamp; no DM2), EBS 0x0B (no active code; DM2 SPN 789/FMI 5/OC 1). They claim their address,
  broadcast DM1 every second (BAM when longer than 8 bytes) and answer requests. All data is fictional.
- Connection tab: "J1939 network" panel with the ECU list and a simple fault-code list (numbers only), in
  English and French.
- Tests: 216 in total (101 new), with hand-built byte vectors documented in the tests.

### Changed
- Simulator background frames now all come from the engine address (0x00), so they do not create extra ECUs.

## [0.2.0] — Stage 01 CAN layer — validated 2026-10-25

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

## [0.1.0] — Stage 00 Foundations — validated 2026-10-25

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
