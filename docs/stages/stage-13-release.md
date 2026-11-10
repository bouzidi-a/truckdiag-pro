# Stage 13 — Release: integration tests, documentation, safety/legal docs, Windows installer

Branch: `stage/13-release` · Depends on: stages 00–12 · Read first: `CLAUDE.md`, spec §15, §17.

## Open decisions
- D7 Packaging — default **PyInstaller one-folder + Inno Setup** installer.
- D14 Licence/distribution — affects the licence file, third-party notices and installer text.
- Code signing — default **unsigned** for v1 (Windows SmartScreen warning documented); signing certificate is a
  later purchase.
- Version number — default **1.0.0**.

## Goal
Version 1.0: verified against the definition of done (spec §17), documented for users and developers, installable
on a clean Windows 11 PC.

## Scope in
- **Definition-of-done test suite**: one end-to-end integration test per §17 item on the simulated bus (start app →
  choose simulation → connect at bitrate → discover ECUs → DM1/DM2 → SPN/FMI/OC/ECU/description → live data and
  graphs → record/export → test plan → electrical and pneumatic measurements → PDF → Renault profile → training
  mode). Plus the safety regression suite (guard, DM3 path, wording, training isolation) run as a separate marker.
- Performance check: 2,000 frames/s for 30 minutes on the simulator, memory stable, UI responsive.
- **Documentation** (EN, FR where user-facing):
  - `README.md` — installation, quick start.
  - `docs/user-manual.md` (EN + FR) — every tab, connecting to a truck (wizard, connector test, adapter
    cables — built on `docs/connectors.md`), a full session walkthrough, training mode.
  - `docs/developer-guide.md` — architecture (the six-layer data path: connector → cable → interface → CAN frame →
    J1939 → application), adding an interface / connector / cable / protocol / profile / circuit template.
  - `docs/safety-and-legal.md` — diagnostics-only scope, what the app never does, write-command policy,
    data-source and licensing statement (SAE data, OEM data), user responsibilities, disclaimer.
  - `docs/roadmap.md` — future OEM-specific functions (UDS/KWP read-only, J1587, OEM fault tables with licences,
    Linux build, parts-catalogue link with TruckParts Manager, Arabic UI if D12 …), each with its safety notes.
  - Example DBC/J1939 configuration and example profiles referenced from the docs.
- **Packaging**: PyInstaller spec (one-folder, includes Qt plugins, fonts, seeds, profiles, migrations,
  language files); Inno Setup script (Program Files install, Start-menu shortcut, uninstaller keeps user data
  unless chosen, licence/notice pages); first-run migration of the user DB; `THIRD_PARTY_NOTICES` (PySide6/Qt
  LGPL compliance, other licences).
- Release checklist `docs/release-checklist.md` and a clean-machine install test (Windows 11 VM or spare PC).
- Tag `v1.0.0` after owner approval.

- **Real-truck acceptance test (moved here from stage 07, owner decision 2026-11-10)**: once the owner has the
  adapter and cable, fill `docs/hardware-test-checklist.md` on at least one truck (ideally a Renault Premium
  Lander and one MAN or Volvo): which diagnostic connector the truck really has (answers D17), cable used,
  wizard and connector-test results, ECUs, DM1, live values vs gauges, disconnect/reconnect, 30-minute recording.
  Fix any decoding issue found, with a regression test from the (anonymised) capture. Listen-only throughout.

## Scope out
- New features. Any change to safety behaviour. Auto-update (roadmap).

## Files / modules to create
`tests/integration/test_definition_of_done.py`, `tests/safety/*`, `packaging/truckdiag.spec`,
`packaging/installer.iss`, `THIRD_PARTY_NOTICES.md`, `LICENSE` (per D14), docs listed above.

## Data / DB changes
None new; verify upgrade path from an empty DB and from a DB created at every earlier stage tag.

## Safety constraints
- Release blocked if any safety test fails or is skipped.
- Installer text repeats the diagnostics-only scope.

## Tests required
- Definition-of-done suite, safety suite, performance check, migration upgrade path test, packaged-app smoke test
  (launch the built exe, open main window, connect to simulator, close).

## Definition of done
Installer installs and runs on a clean Windows 11 machine; all §17 items demonstrated; documentation complete in
EN (user manual also FR); owner approves; `v1.0.0` tagged.

## Owner checks before approving
1. Install on a PC that never had Python; run a full simulator session and a real truck session.
2. Read `docs/safety-and-legal.md` and the user manual (FR).
3. Review the roadmap and pick the next priorities.
