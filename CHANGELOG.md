# Changelog

All notable changes to TruckDiag Pro are listed here, one section per stage
(format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)).

## [1.0.0] — Stage 13 Release: tests, docs, packaging — awaiting owner validation

### Decisions (defaults, owner to confirm)
- Packaging **PyInstaller one-folder + Inno Setup**; version **1.0.0**; **unsigned** v1 (SmartScreen warning
  documented). Distribution licence (D14) is the owner's to finalise — shipped as a proprietary notice for now.

### Added
- **Definition-of-done integration test** (`tests/integration/test_definition_of_done.py`): one end-to-end pass on
  the simulator through connect → discover ECUs → DM1/DM2 → live data → record/export → session test plan →
  circuit and air/brake measurements → PDF (EN/FR) → Renault profile → training isolation. Listen-only throughout.
- **Safety regression gate** (`tests/safety/`, marker `safety`): transmit guard listen-only, safe wording, DM3
  pre-condition, air/brake gate, training isolation, "no invented OEM data". The release is blocked if any fails.
- **Migration upgrade-path** test (base → head stepwise, and fresh up/down) and a lenient **performance** smoke
  (marker `performance`); a **packaged-app** smoke that launches the built exe (skipped until one is built).
- **Documentation**: `docs/user-manual.md` (EN + FR), `docs/developer-guide.md` (the six-layer data path and how
  to extend it), `docs/safety-and-legal.md`, `docs/roadmap.md`, `docs/release-checklist.md`; README refreshed.
- **Packaging**: `packaging/truckdiag.spec` (PyInstaller one-folder with Qt plugins, seeds, profiles, templates,
  limits, migrations, language files, report fonts), `packaging/installer.iss` (Inno Setup: Program Files install,
  Start-menu shortcut, keeps user data unless chosen, licence/notice pages, diagnostics-only wording).
- `LICENSE` (proprietary, owner to finalise) and `THIRD_PARTY_NOTICES.md` (PySide6/Qt LGPL compliance, etc.).

### Fixed
- Nothing functional; release hardening only.

### Pending owner / hardware (cannot be automated)
- Clean-machine install test on a Windows 11 PC without Python; the 30-minute performance run; the real-truck
  acceptance checklist (`docs/hardware-test-checklist.md`); final licence choice; `v1.0.0` tag after approval.

## [0.13.0] — Stage 12 PDF reports and report search — validated 2026-11-12

### Decisions (defaults, owner to confirm)
- PDF library **ReportLab**; paper size **A4**; report language **chosen per report** (EN/FR), independent of the
  UI language. Workshop identity (name, address, phone, optional logo) entered in **Settings** (D15).
- A TrueType font is embedded in every PDF (Bitstream Vera, bundled with ReportLab) so French accents render; a
  fuller DejaVu/Noto family can be dropped into `app/reports/fonts/` for Arabic later (D12).

### Added
- Report data model and collector (`app/reports/`): gather a session into a language-resolved model, keeping
  ECU-reported facts, app suggestions and technician entries apart. PDF builder (ReportLab/Platypus): workshop
  header, vehicle/session, connection, active and previously-active fault tables, before/after comparison,
  live-data snapshot, measurements, notes, app-suggested next steps, repairs, signature fields, per-page
  disclaimer and page numbers, and a training watermark on training sessions.
- `ReportService`: generate → PDF on disk + DB record + file hash; **regenerating creates a new version and never
  overwrites** an earlier file; reports can be finalized; every generation is audited. The app-generated prose is
  checked against the wording rules (never asserts a part is defective).
- `ReportSearch`: find reports by VIN, date range, technician, fault code (SPN/FMI) or a full-text match on the
  complaint, notes and fault descriptions (SQLite **FTS5**).
- Reports tab: generate EN/FR, search, open the PDF / its folder / the session, finalize. Workshop-identity and
  pressure-unit fields added to Settings.
- Migration `0013` (`reports` + the `reports_fts` FTS5 table). EN + FR strings. `docs/reports.md`.

### Safety
- The report separates ECU-reported facts, app suggestions and technician conclusions, carries the disclaimer on
  every page, and watermarks training reports. Finalized reports are immutable (a new version is made instead).

## [0.12.0] — Stage 11 Air-system and brake assistant — validated 2026-11-12

### Decisions (owner, 2026-11-11)
- Units: **bar** (pressure) and **mm** (stroke) by default, with a **kPa/psi selector in Settings**. Pressures are
  kept internally in kPa (the AIR1 signal unit).
- Default limits are **typical workshop values, every one marked `requires_oem_verification`** — not confirmed OEM
  or legal requirements. The owner confirms each with a recorded source (owner check #2).

### Added
- Safety gate: no air/brake procedure opens until the session's checklist is confirmed; the confirmation is tied
  to the session and vehicle and **expires after 30 minutes or on session change**. The spec warning is always
  shown and cannot be disabled. Every confirmation is audited.
- Timers and pass/fail logic (`timers.py`): air build-up time from timed marks (live or manual) vs the limit;
  leak-down drop over a window vs the allowed drop (released / applied). A missing reading is inconclusive, never
  a pass.
- Brake-chamber stroke and slack records (`records.py`) evaluated per wheel against the chamber-type limits.
- Observations (compressor cut-in/out, air-dryer purge, reservoir pressure) recorded with notes.
- `AirBrakeService`: guards every procedure behind the gate, reads live circuit pressures (AIR1) where broadcast,
  evaluates and records each run into the session (test step + measurements) plus an `air_brake_tests` or
  `brake_wheel_records` row; every action audited. Summaries never say a part is defective.
- Sourced, owner-verifiable limits in `app/assistants/air_brake/limits.yaml`.
- Air/brake tab: safety card, live pressures, build-up and leak-down, observations, per-wheel records, and links
  to the wheel-speed circuit test and the EBS-filtered fault view. Pressure unit selector added to Settings.
- Migration `0012` (`air_brake_tests`, `brake_wheel_records`). EN + FR strings. `docs/air_brake.md`.

### Fixed
- SQLite now sets `PRAGMA busy_timeout=5000` so a write from the CAN listener thread waits instead of failing with
  "database is locked" when the GUI thread is also writing.

### Safety
- Readings only — no valve is actuated and nothing is written to any brake/air ECU (CLAUDE.md §11).

## [0.11.0] — Stage 10 Circuit Test Assistant — validated 2026-11-11

### Decisions (defaults, owner to confirm)
- Circuit templates are YAML (safe loader) validated by Pydantic v2 — the owner can add circuits without code.
- Default numeric thresholds are typical workshop values; sensor-specific ones ship as
  `requires_oem_verification`. The owner corrects them with a recorded source (owner check #3).

### Added
- Circuit-template schema (`app/assistants/circuit/schema.py`): wires and roles, steps (instruction, safety note,
  ignition state, meter setup, measurement), interpretation rules and summaries. **Every numeric expectation
  carries a `source` and a `verification` state**; every conclusion and summary is checked against the
  banned-phrase wording rules when the file loads.
- Rule engine (`engine.py`) and cautious summary builder (`summary.py`): each reading is pass / fail /
  inconclusive against its expected range (a missing reading is inconclusive, never a pass); matching rules give
  the summary, and a summary never states that a part is defective — it proposes the next verification.
- Eight shipped templates in `app/assistants/circuit/templates/`: boost-pressure 3-wire sensor (the spec §8
  example), 2-wire NTC temperature sensor, inductive wheel-speed sensor, solenoid valve, relay, PWM actuator, CAN
  node (≈60 Ω termination and CAN-H/L idle voltages) and the battery-and-ground circuit.
- Loader with clear errors (file + location) and a template library (user copies in the data folder override
  shipped ones).
- `CircuitService`: runs a template against the readings, writes one test step plus one measurement per reading
  into the session's test plan and a `circuit_tests` row with the overall result; every run is audited.
- Circuit assistant tab: pick a session and component, read the steps with safety notes and meter setup, enter the
  readings, see the related live SPN value, and record a cautious summary to the test plan. Each expectation shows
  its verification badge.
- "Test this circuit" on a fault detail opens the assistant on a template that matches the fault's SPN.
- Migration `0011` (`circuit_tests`). EN + FR strings for the whole assistant. `docs/circuit_templates.md`.

### Safety
- Readings only — the assistant never commands an actuator and never writes to an ECU (listen-only, CLAUDE.md §11).
- Templates start with the relevant safety notes (ignition state, gentle back-probing, never measure resistance on
  a powered circuit, support a raised wheel, battery handling).

## [0.10.0] — Stage 09 vehicle profiles — validated 2026-11-10

### Decisions (owner, 2026-11-10)
- Profiles are YAML (safe loader) validated by Pydantic v2.
- The owner supplies and verifies OEM facts. Shipped profiles contain **no invented OEM data**: only standard
  facts (SAE J1939 preferred addresses, generic live parameters) are `verified`; every OEM-specific fact ships as
  `requires_oem_verification` for the owner to confirm (this is the project's most important review).

### Added
- Vehicle-profile schema (`app/profiles/schema.py`): brand, model family, selection rules (make / model / VIN
  regex), expected ECUs, a connector section, CAN topology, common live parameters, brand workflows,
  documentation references. **Every OEM fact carries a `source` and a `verification` state** (`verified` /
  `workshop_experience` / `requires_oem_verification`); a profile with unverified facts is flagged.
- Four shipped profiles in `profiles/`: `renault_premium_lander.yaml` (complete example — DXi 11/13, nine ECUs,
  low-power / no-start / air-pressure workflows) and `man_tga` / `man_tgs` / `volvo_fh` skeletons. Everything
  OEM-specific ships as "verify with OEM wiring diagram".
- Loader with clear errors (file + location), a profile library (user copies in the data folder override shipped
  ones), a matcher (suggest from make / model / VIN; the user confirms), and a CLI
  `python -m app.profiles validate <file>`.
- Vehicle profile tab: browse each profile with a verification badge on every fact; reload; open the YAML; shows
  expected-vs-found ECUs when connected. The vehicle dialog suggests a profile from make / model / VIN.
- Database migration `0010`: `vehicle_profiles` cache (stable ids), `vehicles.profile_id`,
  `fault_guidance.profile_key`.
- `docs/profiles.md`: how to write and extend a profile, and how to confirm facts.
- Tests: 381 in total; a test fails if any shipped profile has a fact without a source or verification.

## [0.9.0] — Stage 08 vehicle sessions and guided workflow — validated 2026-11-10

### Decisions (owner, 2026-11-10)
- The guided workflow is **strict**: steps are done in order, none skipped.
- Technicians are a simple local name list (no passwords).
- Each session stores the customer name and phone and the vehicle registration.

### Added
- Vehicles (VIN validated to 17 characters; a wrong North-American check digit is a warning, not an error, since
  European VINs often have none; VIN can be read from the bus with confirmation), technicians, and diagnostic
  sessions (one per vehicle visit: customer, complaint, lamps, driving/fault/ambient conditions, odometer).
- Guided workflow in strict order (13 steps, pre-scan → … → ready for report). Each step records result, notes,
  who and when. Safety gates: the full-system-scan step saves the session's **original** scan and nothing clears
  fault memory before it (CLAUDE.md); the post-repair-scan step saves a second snapshot.
- Scan comparison: new / cleared / still-present DTCs between the original and post-repair scans (DM1 and DM2).
- Test plan per session: steps built from the active faults' guidance or typed in, each with an outcome
  (pass / fail / inconclusive).
- Generic measurements with pass/fail by expected range; repairs with parts and time.
- Test plan tab rebuilt as the full session workspace (session picker, workflow stepper, test plan, measurements,
  repairs, before/after), in English and French.
- Database migration `0009`: vehicles, technicians, diagnostic_sessions, workflow_steps, test_plans, test_steps,
  measurements, repairs. Training and real sessions are kept apart (the flag is set at creation and never changed).
- Tests: 370 in total.

## [0.8.0] — Stage 07 real CAN adapters — validated 2026-11-10 (simulator + mocked drivers; truck test moved to stage 13)

### Decisions (owner, 2026-11-03)
- D11: PEAK PCAN-USB first, tested on a real truck in the workshop; Kvaser, Vector, CANable (slcan,
  candleLight/gs_usb) and SocketCAN implemented best-effort.
- D9: still **listen-only**. Real adapters are opened in hardware listen-only mode where they have one; no read
  requests, so DM2 and ECU identification appear only if the truck broadcasts them.

### Added
- Real adapters behind `HardwareInterface` (python-can): PCAN (listen-only via PCAN_LISTEN_ONLY, bus status
  from PCAN_GetStatus → warning / error-passive / bus-off), Kvaser (silent mode, CAN1/CAN2), Vector
  (`listen_only`, CAN1/CAN2), CANable slcan and candleLight/gs_usb and SocketCAN (no verifiable hardware
  listen-only → shown as "listen-only by the application only", bitrate auto-detect disabled). None has a send
  method; unplugging raises a link loss and the listener reconnects as before.
- Detection (`app/communication/detect.py`): driver present, 32/64-bit mismatch, missing Python package, wrong
  platform, devices plugged in. The wizard lists each device with its listen-only status, or why an adapter
  cannot be used, with a "search again" button. Nothing is downloaded or installed automatically.
- Connection profiles remember the device (migration `0008`: `connection_profiles.device`).
- One-time safety notice before the first connection to a real adapter (audited; cancelling does not connect).
- Warning "this adapter cannot enforce listen-only in hardware" for adapters without it.
- "Capture for developer…" button: zip with the latest raw CAN log, application logs, ECU list (VIN replaced by
  VIN-REDACTED), live values, recent audit entries and version/adapter information.
- `docs/hardware-setup.md` (drivers for PCAN, Kvaser, Vector, CANable, 24 V safety) and
  `docs/hardware-test-checklist.md` (table to fill per truck, incl. which diagnostic connector the truck has).
- New dependency: `pyserial` 3.5 (BSD) for CANable slcan.
- Tests: 356 in total, real adapters tested with a fake python-can bus (no hardware needed).

### Changed (owner, 2026-11-10)
- On real vehicles only adapters with hardware listen-only (PCAN, Kvaser, Vector) are allowed: CANable (slcan /
  candleLight) and SocketCAN are refused and shown as "not allowed on real trucks".
- The real-truck checklist moves to stage 13 (no truck or adapter available yet). `docs/hardware-setup.md` now
  recommends the PCAN-USB opto-decoupled and PEAK's J1939 Type 2 cable.

## [0.7.0] — Stage 06 live data — validated 2026-11-03

### Decisions (owner, 2026-11-03)
- D4: graphs with PyQtGraph. New dependencies: `pyqtgraph` 0.14.0 and `cantools` 45.1.2 (both MIT).
- Pressures (oil, fuel, boost, air) are shown in **bar**; they are decoded and stored in kPa.

### Added
- Signal definitions `databases/seed/signals.yaml`: 14 hand-written signals (engine speed and torque, vehicle
  speed, coolant, fuel delivery and oil pressure, fuel rate, ambient and exhaust temperature, boost, battery
  potential, front axle speed, air circuits 1 and 2), each with a source and "requires OEM verification". The
  training simulator now encodes with the same table. EGR and DPF status are not decoded (no verified source):
  the dashboard says "requires OEM verification".
- Decoder: J1939 conventions for "not available" / "error" / reserved values, out-of-range flag, per source
  address. A DBC file can be loaded (cantools) to add or override signals; it stays on the PC.
- Staleness: timeout = max(Settings stale timeout, 3 × expected period); a stale value is greyed with its age,
  never shown as current; never-received values show "—" with the reason. Quality: update rate vs expected,
  share of invalid values, longest gap.
- Dashboard tab: large tiles for connection, interface, bitrate, battery, engine speed, vehicle speed, coolant,
  oil / fuel / boost / air pressure, EGR, DPF, active fault count and warning lamps, with a LIVE / SIMULATION /
  PLAYBACK label.
- Live data tab: searchable table (ECU, value, unit, expected range, status, age, quality, source), graph
  selection, recording with markers (raw CAN log recorded alongside), CSV / JSON export (CSV in the UI language's
  Excel format), playback of a recording or of a raw CAN log at ×0.5–×4.
- Graphs tab: one plot per selected signal, linked time axes, time window, pause, cursor read-out, PNG export.
  Gaps stay gaps (no interpolation).
- Migration `0007`: `live_parameters`, `recordings`, `live_samples`, `recording_markers`.
- Tests: 337 in total (recorder fed at 2,000 values/s without holding up the listener).

### Changed
- Training scenarios (version 2): fuel delivery pressure and air circuit 2 added; EEC1 sent every 20 ms.

## [0.6.0] — Stage 05 simulator scenarios and training — validated 2026-11-03

### Decisions (owner, 2026-11-01)
- D6: scenario files are YAML (safe loader) validated by Pydantic.
- Signal scaling: a small hand-written encoding table (12 signals), each row with a source and marked "requires
  verification against a licensed J1939DA"; stage 06 will decode with the same table.

### Added
- Training simulator: `ScenarioEngine` (deterministic: same scenario + seed + time steps → same frames) and
  `ScenarioRunner` (play / pause / speed ×0.5–×10), running only on the simulator's private bus.
- Signal models (constant, ramp, sine, random walk, step, follow) and the encoding table for engine speed, torque,
  vehicle speed, coolant temperature, oil pressure, fuel rate, ambient temperature, boost pressure, exhaust
  temperature, battery potential, wheel speed and air pressure.
- New simulated ECUs: body controller 0x21 (J1939 preferred address) and an air-production ECU at 0x30
  (simulator choice, marked "requires OEM verification").
- Fault injection, scripted or at runtime: add DTC, make previously active, increment OC, value out of range, open
  circuit, short to ground, short to battery (with DTC; moved to DM2 when the condition ends), low supply voltage
  (ECUs drop off below their minimum), ECU communication failure, stale PGN, bus errors, bus-off, intermittent.
- Six starter scenarios in `app/simulation/scenarios/`: healthy truck; boost sensor SPN 102 FMI 3; low battery /
  no start; EBS wheel-speed open circuit on a 500 kbit/s Type 2 socket; slow air-pressure build-up; ECU
  communication loss. Each has objectives, expected findings and hints in EN/FR; scenarios can begin with a
  connection condition (bitrate, ignition, wiring, voltage) that the trainee must find.
- Learning mode tab: pick a scenario, start it, connect with the normal wizard, diagnose, reveal hints, answer
  "what did you find / what would you test next", compare with the expected findings; attempts stored locally.
- Simulator control panel (only while the simulator runs a scenario): play/pause, speed, inject and remove faults.
- Big SIMULATION / TRAINING banner whenever the simulator is connected.
- Database migration `0006`: `training_attempts`; scan snapshots gain `is_training` (set for simulator scans).
- Safety: a scenario cannot start while a real adapter is connected (refused and audited), and the runner is only
  ever handed to the simulator interface. All training actions and injections are audited.
- Tests: 315 in total.

## [0.5.0] — Stage 04 fault-code engine — validated 2026-11-01

### Decisions (owner, 2026-10-30)
- D9: real interfaces stay **listen-only**. Clearing previously active faults (DM3) exists only on the simulator,
  behind the full safety path. DM11 ("clear active faults") is not in v1.
- D10: small hand-written SPN set with a source on every row, plus an importer for a licensed J1939DA CSV/XLSX
  export or a DBC file; imported data stays in the local database, never in the repository.

### Added
- Knowledge base (migration `0005`): FMI 0–31, 32 starter SPNs and 6 guidance rows (SPN 102/3 from the spec
  example, plus the simulator's codes 110/0, 100/1, 177/0, 523/9, 636/2), all hand-written, each with a source and
  marked "requires OEM verification". Seed loading is versioned and never overwrites verified or user rows.
- Importer for J1939DA CSV/XLSX and DBC files with dry-run preview and conflict handling (no screen yet).
- Fault engine: each DTC becomes a record with the reported facts, general meaning, severity, system, checks,
  tools, safety warnings, related SPNs, references, source and verification status; unknown SPNs fall back to the
  generic FMI meaning; legacy CM = 1 codes are flagged. ECUs that stop sending are listed under "communication";
  rule-based hints (e.g. update-rate codes → check the shared CAN wiring first) are labelled app suggestions.
- Wording rules: one place for fault texts, banned phrases ("is defective", "replace the", "est défectueux" …)
  checked by tests on all seed data and templates.
- Fault codes tab (EN/FR): active / previously active / communication / app suggestions, most serious first,
  filter, copy to clipboard, detail panel, notes per fault.
- Immutable scan snapshots ("Save scan"): canonical JSON with a SHA-256 fingerprint per connection; rows cannot
  be changed or deleted.
- Simulator-only DM3: needs a saved scan of this connection, a stable bus, a safe battery voltage, a chosen ECU
  and the typed confirmation word; single-use token; before/after codes and an after scan in the audit log.
  Real and global clears are refused. Simulated ECUs can clear their DM2 list.
- Tests: 295 in total; 100 % line coverage of `dm3_clear.py`, `wording.py`, the transmit guard, cable validation
  and connection safety.

### Notes
- Listen-only means DM2 (previously active codes) only appears if an ECU broadcasts it; the simulator does not,
  so that group is normally empty and the DM3 dialog says the codes are "not known".

## UI update — Liquid Glass style on top of stage 03 — validated 2026-11-01

### Added
- Liquid Glass look (branch `ui/liquid-glass-trial`, merged here on top of the validated stage 03): design tokens
  for light and dark, blurred colour backdrop, frosted cards, capsule controls, sidebar navigation with a sliding
  selection pill, page fade-in, coloured mode pill. Pure Qt, no platform-specific APIs.

### Changed
- Stage 03 screens use the new style: the Connection & Connector page's right side is a segmented control
  (Bus & ECUs / Raw frames / Connector test / Connection log), status names and the bus-warning banner follow the
  theme, "Connect to Truck…" and the wizard's Next/Finish buttons are accent buttons.
- Setup panel of the Connection & Connector page keeps a usable width: long connector/cable names no longer widen
  it (the pinout drawing was scrolled out of view), checkbox rows span the panel, cable buttons sit on two rows.
- Simulated-truck option shortened to "Second CAN bus (CAN2)" / "Second bus CAN (CAN2)".

## [0.4.0] — Stage 03 diagnostic connector — validated 2026-10-28

### Decisions
- D17: fully support SAE J1939 9-pin Deutsch Type 1/2 definitions; keep 16-pin OBD-style and OEM-specific
  truck connectors as clearly marked placeholders requiring OEM wiring-diagram verification.
- D18: ship the owner-selected Deutsch-to-DB9 example mapping and require interface-documentation checks.
- D19: use configurable 24 V warning thresholds: below 24.0 V, critical below 22.0 V, above 30.0 V, and more
  than 1.0 V variation in 10 seconds.
- D20: vehicle-supplied interface power stays off unless the interface explicitly permits 24 V.

### Added
- Versioned YAML connector and adapter-cable catalogs, Pydantic validation and idempotent database seeding.
- Diagnostic connector, adapter cable, connection profile and connection-test database models and migration
  `0004`; raw CAN logs can reference the connection profile used.
- Cable editor and validation for crossed/missing CAN lines, battery-pin hazards, missing ground, shield errors,
  OEM-defined pins and interface-power safety.
- Extended hardware capabilities for channels, switchable termination, voltage measurement, electrical-fault
  reporting and 24 V supply acceptance; full simulated implementations.
- Simulated wrong bitrate, ignition off, crossed/open cable, error-frame, bus-off, voltage and CAN2 conditions.
- Seven-step Connect to Truck wizard with passive bitrate detection, mandatory pre-connection checklist,
  connection checks and profile saving.
- Connection & Connector page with schematic pinout, cable map, six-layer path diagram, live bus/ECU status,
  safety banners, connection log and profile management.
- Connector Test screen with passive CAN presence statistics, ordered troubleshooting guidance, recorded CAN
  High/Low verification and interface voltage checks.
- Central connection-safety service; danger warnings are audited and error-passive/bus-off states force the
  existing transmit guard to remain listen-only.
- Service-boundary enforcement rejects unsafe cable mappings and OEM-defined pin use without an explicit,
  audited wiring-diagram acknowledgement, including passive bitrate auto-detection.
- English and French UI text, `docs/connectors.md`, and dedicated catalog, validation, simulation, safety,
  profile, migration, wizard and GUI tests.

### Verification
- 250 automated tests pass on Python 3.12.
- `app.communication.connectors.validation` and `app.services.connection_safety` both have 100% line coverage.

## [0.3.0] — Stage 02 J1939 core (passive) — validated 2026-10-26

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
