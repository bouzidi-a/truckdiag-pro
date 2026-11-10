# TruckDiag Pro — stage plan

Each stage below is a self-contained prompt (`stage-NN-<slug>.md`) that a Claude session can run on its own.
A stage is only started after the owner has discussed and approved its prompt. Background and reasoning for
this order: [../review-notes.md](../review-notes.md). Original brief: [../00-original-spec.md](../00-original-spec.md).
Connector module request (added later): [../01-connector-module-request.md](../01-connector-module-request.md).

## Status

| # | Stage | Prompt | Status |
|---|---|---|---|
| 00 | Foundations (skeleton, config, DB, audit log, i18n, GUI shell) | [stage-00-foundations.md](stage-00-foundations.md) | validated |
| 01 | CAN layer, `HardwareInterface`, simulated bus, transmit guard, raw log | [stage-01-can-layer-and-simulated-bus.md](stage-01-can-layer-and-simulated-bus.md) | validated |
| 02 | J1939 core: IDs, transport protocol, address claim, ECU discovery, DM1/DM2 decoding | [stage-02-j1939-core.md](stage-02-j1939-core.md) | validated |
| 03 | Diagnostic connector (9-pin Deutsch), adapter cables, connection wizard, connector test | [stage-03-diagnostic-connector.md](stage-03-diagnostic-connector.md) | validated |
| 04 | Fault-code engine and SPN/FMI knowledge base, Fault codes tab, DM3 guard | [stage-04-fault-code-engine.md](stage-04-fault-code-engine.md) | validated |
| 05 | Simulator scenarios, fault injection, training mode | [stage-05-simulator-and-training.md](stage-05-simulator-and-training.md) | validated |
| 06 | Live data: decoding, staleness, dashboard, graphs, recording, export, playback | [stage-06-live-data.md](stage-06-live-data.md) | validated |
| 07 | Real CAN interfaces on Windows + truck test checklist | [stage-07-real-adapters.md](stage-07-real-adapters.md) | validated (truck test → stage 13) |
| 08 | Vehicle sessions, guided workflow, test plans, repairs | [stage-08-sessions-and-workflow.md](stage-08-sessions-and-workflow.md) | awaiting owner review |
| 09 | Vehicle profiles (YAML, incl. connector section), Renault Premium Lander, MAN/Volvo skeletons | [stage-09-vehicle-profiles.md](stage-09-vehicle-profiles.md) | not started |
| 10 | Circuit Test Assistant | [stage-10-circuit-test-assistant.md](stage-10-circuit-test-assistant.md) | not started |
| 11 | Air-system and brake assistant | [stage-11-air-brake-assistant.md](stage-11-air-brake-assistant.md) | not started |
| 12 | PDF reports and report search | [stage-12-pdf-reports.md](stage-12-pdf-reports.md) | not started |
| 13 | Release: integration tests, manuals, safety/legal docs, installer | [stage-13-release.md](stage-13-release.md) | not started |

Status values: `not started` → `in progress` → `awaiting owner review` → `validated` (merged to `main`).

Dependencies: each stage needs all lower-numbered stages validated, except that 10 and 11 only need 08
(they can swap order), and 07 can be moved earlier (right after 03) if the owner wants a real-truck test sooner.

### Where the connector module lives
The owner's connector request is spread over the stages so each part is built when its layer exists:
six-layer architecture and `HardwareInterface` / `CanFrameListener` (01) · `J1939Parser` (02) · connector and
cable models, wizard, Connection & Connector page, Connector Test, simulated 9-pin connection, warnings,
`docs/connectors.md` (03) · connection faults in training scenarios (05) · real interfaces with channel,
termination and voltage capabilities, real-truck connector survey (07) · profile connector section (09) ·
connector/cable in the PDF (12) · user manual and developer guide (13).

## Rules every stage follows

1. **Approved prompt first.** Do not start a stage whose prompt still has unresolved open decisions without
   asking the owner; if the owner says "use the defaults", record that in the stage file.
2. **Own branch.** Work on `stage/NN-<slug>` created from `main`. `main` = last validated stage. After owner
   approval: merge with `--no-ff`, tag `stage-NN-done`.
3. **Scope discipline.** Build only what the stage's "Scope in" lists. Anything else goes in the report as a
   follow-up. Never pull work forward from a later stage.
4. **Tests.** `pytest` passes completely (no skipped safety tests). Every stage adds unit tests for its own
   code; bus-level tests use the simulated bus only. Coverage of safety-relevant modules (transmit guard,
   DM3/DM11 path, wording rules) must be 100 % of lines.
5. **Changelog.** `CHANGELOG.md` gets a section for the stage (Keep a Changelog format).
6. **Database changes only through Alembic migrations**, one or more per stage, upgrade and downgrade tested.
7. **i18n.** Every new user-visible string exists in English and French language files.
8. **Safety rules from spec §11 are never relaxed** (see `CLAUDE.md` → Safety rules). If a stage seems to need an
   exception, stop and ask the owner.
9. **Git identity:** `bouzidi-a` / `258600853+bouzidi-a@users.noreply.github.com`.
10. **Report at the end** of the stage: what was built, test results, what the owner should check (the
    "Owner checks" list of the stage), known limitations, follow-ups. Set status to `awaiting owner review`.

## Open decisions (combined list)

Defaults are used in the stage prompts until the owner decides otherwise.

| ID | Decision | Default used in the prompts | Affects stages |
|---|---|---|---|
| D1 | Stage order and split (14 stages above) | This list | all |
| D2 | GUI toolkit | **Decided 2026-10-21:** PySide6 (LGPL) — not PyQt6 | 00 and all GUI work |
| D3 | ORM and migrations | **Decided 2026-10-21:** SQLAlchemy 2.0 + Alembic — not SQLModel | 00 and all DB work |
| D4 | Live graphs | **Decided 2026-11-03:** PyQtGraph (PNG export reused for PDF) — no Matplotlib | 06, 12 |
| D5 | PDF library | ReportLab — not WeasyPrint | 12 |
| D6 | Profile format | **Decided 2026-11-01:** YAML (safe loader) validated by Pydantic, for scenario files (05) and profiles (09) | 09 (also scenario files in 05) |
| D7 | Packaging | PyInstaller one-folder + Inno Setup installer | 13 |
| D8 | Python version | **Decided 2026-10-21:** 3.12 | 00 |
| D9 | Transmit policy | **Partly decided 2026-10-21: listen-only only, for now** (stages 01+). **Confirmed 2026-10-25 for stage 02:** passive only. **Confirmed 2026-11-10:** on real vehicles only adapters with hardware listen-only (PCAN, Kvaser, Vector) are allowed; the real-truck test moves to stage 13. **Confirmed 2026-11-03 for stage 07:** real adapters listen only (hardware listen-only mode where the adapter has one); no read requests — DM2 and identification appear only if broadcast. **Confirmed 2026-10-30 for stage 04:** real interfaces remain listen-only; the full DM3 safety workflow is simulator-only; DM11 is excluded from v1. Proposed later: Three levels: listen-only (default) / read requests after one confirmation per connection / each write confirmed individually | 01, 02, 03, 04, 07 |
| D10 | J1939 SPN/PGN data source | **Decided 2026-10-30:** small hand-written set with source fields + importer for a licensed J1939DA CSV/XLSX export or DBC file; imported data remains local | 04, 06 |
| D11 | Which CAN adapter(s) the owner has or will buy; truck vs bench testing | **Decided 2026-11-03:** PEAK PCAN-USB first (tested on a real truck in the workshop); Kvaser, Vector, CANable (slcan / candleLight) and SocketCAN implemented best-effort, tested when hardware is available | 07 |
| D12 | Arabic UI | **Decided 2026-10-21:** Not in v1; i18n built so RTL can be added later | 00 |
| D13 | Tool's own J1939 source address | **Decided 2026-10-25:** 0xF9 (249, off-board diagnostic tool), configurable once read requests exist | 02 |
| D14 | App licence / distribution (private use, sold, open source) | **Decided 2026-10-21:** Private/proprietary; keep dependencies LGPL/MIT/BSD-compatible | 00, 13 |
| D15 | Workshop identity for reports (name, logo, address) | Entered in Settings, optional logo | 12 |
| D16 | Legacy SPN conversion method (CM = 1) support | **Decided 2026-10-25:** Decode version-4 layout; flag CM = 1 DTCs as "legacy format — requires verification" | 02, 04 |
| D17 | Which diagnostic connectors v1 supports fully. The 9-pin Deutsch is mainly North American; European Renault/MAN/Volvo trucks commonly have a 16-pin OBD-style socket | 9-pin Deutsch Type 1/2 fully; 16-pin OBD and OEM-specific as placeholder definitions, all pins "verify with OEM wiring diagram"; real-truck survey in stage 07 | 03, 07, 09 |
| D18 | Default adapter-cable preset | Deutsch 9-pin → DB9: 2 → D (CAN L), 3 → A (GND), 7 → C (CAN H), 9 → B (bat +), labelled "check your cable's documentation"; user cables editable | 03 |
| D19 | Interface-measured battery-voltage thresholds (24 V) | Warn < 24.0 V engine off, critical < 22.0 V, warn > 30.0 V, unstable if > 1.0 V change in 10 s; configurable, marked requires verification | 03, 07 |
| D20 | Powering the interface from Deutsch pin B | Off by default; only if the interface documentation permits 24 V | 03, 07 |
