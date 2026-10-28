# TruckDiag Pro

Offline-first, diagnostics-only J1939 truck diagnostic application for Windows (Linux later), aimed at heavy
trucks such as Renault Premium Lander, MAN TGA/TGS and Volvo FH.

**Status:** stages 00 (foundations), 01 (CAN layer, listen-only) and 02 (J1939 core, passive) are validated.
Stage 03 (diagnostic connector) is complete and awaiting owner review. Each stage is first written as a prompt
file, discussed with the owner, and only then built. See [CHANGELOG.md](CHANGELOG.md).

## Run it (development, Windows)

Requires Python 3.12.

```bash
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m app
```

Run the tests with `.venv\Scripts\python -m pytest`.

User data (settings, database, logs) is stored in `%LOCALAPPDATA%\TruckDiagPro`. Set the environment variable
`TRUCKDIAG_DATA_DIR` to use another folder.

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
