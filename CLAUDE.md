# CLAUDE.md — TruckDiag Pro project rules

TruckDiag Pro is an offline-first, **diagnostics-only** J1939 truck diagnostic desktop app (Python + Qt),
Windows first, Linux later. Owner: a truck-parts store/workshop in Algeria. Original brief:
`docs/00-original-spec.md`; connector module request: `docs/01-connector-module-request.md`.
Stage plan: `docs/stages/README.md`.

Data path (keep these layers separate): physical connector → adapter cable → `HardwareInterface` →
CAN frames (`CanFrameListener`) → J1939 (`J1939Parser`) → application.

This project is separate from "TruckParts Manager" (C#/WPF, `Desktop\claude code`). Never touch that project.

## How work is done here

1. **Planning first.** Nothing is built until its stage prompt (`docs/stages/stage-NN-*.md`) has been discussed
   with and approved by the owner. If a stage file has unresolved "Open decisions", ask the owner before coding.
2. **One stage at a time.** Only work on the stage you were asked to run. Do not start the next stage, and do not
   add features that belong to a later stage. Unrelated problems you notice go in your report as follow-ups.
3. **One git branch per stage:** `stage/NN-<slug>` from `main`. `main` always holds the last stage the owner
   validated. Merge to `main` (`--no-ff`) and tag `stage-NN-done` only after the owner approves.
4. **Every stage ends with:** all `pytest` tests passing, `CHANGELOG.md` updated, the stage status updated in
   `docs/stages/README.md`, and a short report to the owner listing what to check.
5. The owner reviews stage by stage. Keep reports short and in plain English.

## Git identity (mandatory)

```
git config user.name bouzidi-a
git config user.email 258600853+bouzidi-a@users.noreply.github.com
```
Never commit with any other e-mail address. Never push or open PRs unless the owner asks.

## Safety rules (spec §11 — never relaxed, in any stage)

- No ECU flashing, programming, coding, calibration writing, security-access (seed/key), password bypass or
  immobilizer bypass. Not as a hidden feature, not as a plugin, not "for later".
- No automatic DTC clearing and no automatic writes to ECUs.
- Every frame sent to a bus goes through the single **transmit guard** (stage 01). Default level is
  **listen-only** — and for now (owner decision 2026-10-21) listen-only is the *only* level: nothing may be
  transmitted until the owner re-discusses D9. Planned later: read requests need one confirmation per connection; each write (DM3, DM11 only in v1)
  needs its own explicit confirmation, a clear warning, a saved scan/backup, a stable-power check and an audit
  log entry.
- If the bus goes error-passive or bus-off, all transmissions stop and the user is notified; nothing re-arms
  automatically. No frame is ever sent automatically to an unknown CAN ID.
- Connection wizard, connector tests and bitrate auto-detect are passive (listen-only) only.
- Deutsch pins A/B are vehicle battery ground/positive: never used to power an interface unless its
  documentation permits 24 V. OEM-defined pins (e.g. H/J), CAN channels and connector locations are
  "verify with OEM wiring diagram" unless a source is recorded. An interface electrical fault shows disconnect
  guidance.
- Fault memory cannot be cleared before the original scan is saved.
- Every connection, scan, command and user action is written to the local audit log with a timestamp.
- Simulation/training mode can never reach a real bus.
- Never state that a fault code proves a component is defective. Show what the ECU reported, the general
  meaning, the conditions, and what to test next.
- Never invent OEM-specific data. Every OEM fact has a `source` field; when there is no verified source it is
  marked **"requires OEM verification"**.
- Do not copy copyrighted SAE J1939 tables into the repository. Use the small hand-written set with sources, or
  the importer for a licence the owner holds.

## Technical conventions

- Windows 11 is the primary target; keep code portable (pathlib, no Windows-only APIs outside adapter modules).
- Python 3.12, PySide6, SQLAlchemy 2.0 + Alembic, Pydantic v2, python-can, cantools, PyQtGraph, ReportLab,
  pytest (defaults — see open decisions in `docs/stages/README.md`).
- Code identifiers, comments and docs in **English**. UI text in **English and French** from stage 00, via
  language files — no hard-coded user-visible strings.
- Bus I/O never runs in the GUI thread.
- Type hints everywhere; small modules behind abstract interfaces (adapters, protocols, profiles) so new
  hardware, brands and protocols plug in without rewrites.
- Tests use the simulated bus; no test may need real hardware. Hardware checks are manual checklists.
