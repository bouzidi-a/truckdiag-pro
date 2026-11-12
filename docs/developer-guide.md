# TruckDiag Pro — Developer guide

Python 3.12 · PySide6 (LGPL) · SQLAlchemy 2 + Alembic · Pydantic v2 · python-can · cantools · PyQtGraph ·
ReportLab · pytest. Windows first, portable (pathlib; Windows-only code stays in adapter modules).

## The six-layer data path

Keep these layers separate — each plugs in behind an interface so new hardware, brands and protocols are added
without rewrites:

```
physical connector → adapter cable → HardwareInterface → CAN frames (CanFrameListener)
      → J1939 (J1939Parser) → application (services, assistants, GUI)
```

- **Connector / cable** (`app/communication/connectors/`): the physical 9-pin Deutsch etc. and the adapter
  cables, as sourced data.
- **HardwareInterface** (`app/communication/adapters/`, `interface.py`): PCAN / Kvaser / Vector (hardware
  listen-only), plus SocketCAN / SLCAN / gs_usb and the **SimulatedInterface**. The **transmit guard**
  (`transmit_guard.py`) is the single choke point — default and only level is listen-only.
- **CanFrameListener** (`can_frame_listener.py`): the bus I/O thread (never the GUI thread).
- **J1939Parser** (`app/protocols/j1939/`): 29-bit ids, PGN/SPN/FMI, DM1/DM2/DM3, transport protocol, address
  claim/NAME.
- **Application**: services (`app/services/`), assistants (`app/assistants/`), reports (`app/reports/`), GUI
  (`app/gui/`). `AppContext` (`app/core/context.py`) wires everything once at start-up; `app/main.py` builds it.

## Where things live

- **Data, never code** — vehicle profiles (`profiles/*.yaml`), circuit templates
  (`app/assistants/circuit/templates/*.yaml`), air/brake limits (`app/assistants/air_brake/limits.yaml`), signal
  table (`databases/seed/signals.yaml`), fault seeds (`databases/seed/`). All validated with Pydantic, every OEM
  fact carrying `source` + `verification`.
- **Migrations**: `migrations/versions/` (Alembic). Add the next `00NN_*.py`; keep the model (`app/models/`) and
  the migration in step (there is a test for it).
- **i18n**: `app/i18n/{en,fr}.json`, flat keys. No hard-coded visible strings in `app/gui` (enforced by a test).

## Adding things

- **An interface** (new adapter): implement `HardwareInterface` in `app/communication/adapters/`, register it in
  `registry.py`. Mark whether it supports hardware listen-only — adapters without it are refused on real trucks.
- **A connector or cable**: add a row to the stage-03 seed with its source; it appears in the wizard.
- **A vehicle profile**: copy a `profiles/*.yaml`, edit, set real `source`/`verification`. See
  [profiles.md](profiles.md).
- **A circuit template**: add a YAML in `app/assistants/circuit/templates/`. See
  [circuit_templates.md](circuit_templates.md).
- **A protocol / signal**: add SPNs to the signal seed (or load a licensed DBC at runtime — it stays on the PC,
  never in the repo). Do **not** copy copyrighted SAE tables into the repository.

## Tests

`pytest` (all), `pytest -m safety` (the release safety gate), `pytest tests/integration` (definition-of-done,
migration path, performance). Tests use the **simulated bus** — no test needs real hardware; hardware checks are
manual checklists (`docs/hardware-test-checklist.md`). The safety modules keep full line coverage.

## Safety rules that constrain design (CLAUDE.md §11)

No ECU flashing/programming/coding/calibration, no security-access or immobilizer bypass, no automatic DTC
clearing, no automatic writes. Every frame goes through the transmit guard. Simulation/training can never reach a
real bus. Never state that a fault proves a component defective. Never invent OEM data.
