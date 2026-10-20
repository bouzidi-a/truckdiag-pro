# TruckDiag Pro — stage plan

Each stage below is a self-contained prompt (`stage-NN-<slug>.md`) that a Claude session can run on its own.
A stage is only started after the owner has discussed and approved its prompt. Background and reasoning for
this order: [../review-notes.md](../review-notes.md). Original brief: [../00-original-spec.md](../00-original-spec.md).

## Status

| # | Stage | Prompt | Status |
|---|---|---|---|
| 00 | Foundations (skeleton, config, DB, audit log, i18n, GUI shell) | [stage-00-foundations.md](stage-00-foundations.md) | not started |
| 01 | CAN layer, simulated bus, transmit guard, raw log | [stage-01-can-layer-and-simulated-bus.md](stage-01-can-layer-and-simulated-bus.md) | not started |
| 02 | J1939 core: IDs, transport protocol, address claim, ECU discovery, DM1/DM2 decoding | [stage-02-j1939-core.md](stage-02-j1939-core.md) | not started |
| 03 | Fault-code engine and SPN/FMI knowledge base, Fault codes tab, DM3 guard | [stage-03-fault-code-engine.md](stage-03-fault-code-engine.md) | not started |
| 04 | Simulator scenarios, fault injection, training mode | [stage-04-simulator-and-training.md](stage-04-simulator-and-training.md) | not started |
| 05 | Live data: decoding, staleness, dashboard, graphs, recording, export, playback | [stage-05-live-data.md](stage-05-live-data.md) | not started |
| 06 | Real CAN adapters on Windows + truck test checklist | [stage-06-real-adapters.md](stage-06-real-adapters.md) | not started |
| 07 | Vehicle sessions, guided workflow, test plans, repairs | [stage-07-sessions-and-workflow.md](stage-07-sessions-and-workflow.md) | not started |
| 08 | Vehicle profiles (YAML), Renault Premium Lander, MAN/Volvo skeletons | [stage-08-vehicle-profiles.md](stage-08-vehicle-profiles.md) | not started |
| 09 | Circuit Test Assistant | [stage-09-circuit-test-assistant.md](stage-09-circuit-test-assistant.md) | not started |
| 10 | Air-system and brake assistant | [stage-10-air-brake-assistant.md](stage-10-air-brake-assistant.md) | not started |
| 11 | PDF reports and report search | [stage-11-pdf-reports.md](stage-11-pdf-reports.md) | not started |
| 12 | Release: integration tests, manuals, safety/legal docs, installer | [stage-12-release.md](stage-12-release.md) | not started |

Status values: `not started` → `in progress` → `awaiting owner review` → `validated` (merged to `main`).

Dependencies: each stage needs all lower-numbered stages validated, except that 09 and 10 only need 07
(they can swap order), and 06 can be moved earlier (right after 02) if the owner wants a real-truck test sooner.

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
| D1 | Stage order and split (13 stages above) | This list | all |
| D2 | GUI toolkit | PySide6 (LGPL) — not PyQt6 | 00 and all GUI work |
| D3 | ORM and migrations | SQLAlchemy 2.0 + Alembic — not SQLModel | 00 and all DB work |
| D4 | Live graphs | PyQtGraph (PNG export reused for PDF) — no Matplotlib | 05, 11 |
| D5 | PDF library | ReportLab — not WeasyPrint | 11 |
| D6 | Profile format | YAML (safe loader) validated by Pydantic | 08 (also scenario files in 04) |
| D7 | Packaging | PyInstaller one-folder + Inno Setup installer | 12 |
| D8 | Python version | 3.12 | 00 |
| D9 | Transmit policy | Three levels: listen-only (default) / read requests after one confirmation per connection / each write (DM3, DM11) confirmed individually | 01, 02, 03, 06 |
| D10 | J1939 SPN/PGN data source | Small hand-written set with source fields + importer for a licensed J1939DA or DBC file | 03, 05 |
| D11 | Which CAN adapter(s) the owner has or will buy; truck vs bench testing | Plan for PCAN-USB and CANable (slcan + gs_usb) as first-class, Kvaser/Vector best-effort | 06 |
| D12 | Arabic UI | Not in v1; i18n built so RTL can be added later | 00 |
| D13 | Tool's own J1939 source address | 0xF9 (249, off-board diagnostic tool), configurable | 02 |
| D14 | App licence / distribution (private use, sold, open source) | Private/proprietary; keep dependencies LGPL/MIT/BSD-compatible | 00, 12 |
| D15 | Workshop identity for reports (name, logo, address) | Entered in Settings, optional logo | 11 |
| D16 | Legacy SPN conversion method (CM = 1) support | Decode version-4 layout; flag CM = 1 DTCs as "legacy format — requires verification" | 02, 03 |
