# TruckDiag Pro — Release checklist (v1.0.0)

Work top to bottom. The release is **blocked** if any safety test fails or is skipped.

## 1. Code and tests

- [ ] `pytest` — all green.
- [ ] `pytest -m safety` — the safety gate passes (none skipped).
- [ ] `pytest tests/integration` — definition-of-done, migration upgrade path, performance smoke.
- [ ] Version bumped in `app/__init__.py` and `pyproject.toml` (1.0.0).
- [ ] `CHANGELOG.md` updated; `docs/stages/README.md` status table current.

## 2. Performance (manual, on the simulator)

- [ ] Run the simulator at ~2,000 frames/s for 30 minutes. Memory stays stable; the UI stays responsive; no
      dropped-sample errors in the log. Record the result here: __________.

## 3. Build

- [ ] `pyinstaller packaging/truckdiag.spec` → `dist/TruckDiagPro/` (one folder with Qt plugins, fonts, seeds,
      profiles, migrations, language files).
- [ ] `pytest tests/integration/test_packaged_app.py` — the built exe launches, opens the window, and stays up.
- [ ] Build the installer with Inno Setup from `packaging/installer.iss`.

## 4. Clean-machine install test (Windows 11, no Python)

- [ ] Install from the installer on a PC that never had Python (VM or spare machine).
- [ ] First run migrates a fresh user DB under `%LOCALAPPDATA%\TruckDiagPro`.
- [ ] Choose **simulation**, connect, see ECUs, faults, live data and graphs.
- [ ] Run a full simulator session (test plan, a circuit test, an air/brake test) and generate an EN and a FR PDF;
      print one.
- [ ] Search finds the report by VIN and by fault code.
- [ ] Uninstall keeps user data unless "remove data" is chosen.
- [ ] Note the SmartScreen behaviour (unsigned v1): warning appears, *More info → Run anyway* works.

## 5. Real-truck acceptance (listen-only, when hardware is available)

- [ ] Fill `docs/hardware-test-checklist.md` on at least one truck (ideally a Renault Premium Lander and one MAN or
      Volvo). Confirm the real diagnostic connector (answers D17), cable, wizard and connector-test results, ECUs,
      DM1, live values vs gauges, disconnect/reconnect, a 30-minute recording. Add a regression test for any
      decoding issue found.

## 6. Documents and licensing

- [ ] `docs/user-manual.md` (EN + FR), `docs/developer-guide.md`, `docs/safety-and-legal.md`, `docs/roadmap.md`
      reviewed.
- [ ] `LICENSE` and `THIRD_PARTY_NOTICES.md` final (owner confirms the distribution licence, D14).
- [ ] Installer licence/notice pages show the diagnostics-only scope.

## 7. Tag

- [ ] Owner approves. Merge to `main`, then `git tag v1.0.0` and push.
