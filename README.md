# TruckDiag Pro

Offline-first, diagnostics-only J1939 truck diagnostic application for Windows (Linux later), aimed at heavy
trucks such as Renault Premium Lander, MAN TGA/TGS and Volvo FH.

**Status:** version 1.0 — all stages (00–13) built. The app reads faults, live data and graphs, runs guided
circuit and air/brake checks, keeps vehicle sessions with a test plan, matches vehicle profiles, has a training
mode, and prints a searchable PDF report. It is **listen-only** on a real truck. See [CHANGELOG.md](CHANGELOG.md).

## Install (Windows 11)

Run the installer from a release build (`packaging/installer.iss`, built with Inno Setup over the PyInstaller
one-folder build). It installs to Program Files, adds a Start-menu shortcut, and keeps your data on uninstall
unless you choose otherwise. The v1 build is **unsigned**, so Windows SmartScreen may warn on first run — choose
*More info → Run anyway*.

## Run it (development, Windows)

Requires Python 3.12.

```bash
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m app
```

Run the tests with `.venv\Scripts\python -m pytest` (the safety gate alone: `-m safety`).

Build the app: `pyinstaller packaging/truckdiag.spec` → `dist/TruckDiagPro/`.

User data (settings, database, logs, reports) is stored in `%LOCALAPPDATA%\TruckDiagPro`. Set the environment
variable `TRUCKDIAG_DATA_DIR` to use another folder.

## Documentation

| File | What it is |
|---|---|
| [docs/user-manual.md](docs/user-manual.md) | User manual (EN + FR): every screen, connecting to a truck, a full session |
| [docs/developer-guide.md](docs/developer-guide.md) | Architecture and how to add an interface / connector / profile / template |
| [docs/safety-and-legal.md](docs/safety-and-legal.md) | Diagnostics-only scope, what the app never does, data sources and licensing |
| [docs/roadmap.md](docs/roadmap.md) | Possible future functions, each with its safety notes |
| [docs/hardware-test-checklist.md](docs/hardware-test-checklist.md) | Real-truck acceptance checklist (listen-only) |
| [docs/release-checklist.md](docs/release-checklist.md) | Steps to cut a release |

## Where to start

| File | What it is |
|---|---|
| [docs/00-original-spec.md](docs/00-original-spec.md) | The owner's original brief |
| [docs/01-connector-module-request.md](docs/01-connector-module-request.md) | The owner's request for the diagnostic-connector and data-link module (9-pin Deutsch) |
| [docs/review-notes.md](docs/review-notes.md) | Critique of the original 11-phase order, risks, technology options |
| [docs/stages/README.md](docs/stages/README.md) | Stage list, status table, rules for every stage, all open decisions |
| `docs/stages/stage-NN-*.md` | One self-contained prompt per stage |
| [CLAUDE.md](CLAUDE.md) | Project rules for Claude sessions (git identity, safety, workflow) |

## What this app will never do

No ECU flashing or programming, no security-access or immobilizer bypass, no automatic fault clearing, no
automatic writes to a vehicle. Any write (such as DM3 "clear previously active faults") needs explicit
confirmation every time. See `CLAUDE.md` → Safety rules.
