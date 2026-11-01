# Stage 05 — Simulator scenarios, fault injection, training mode

Branch: `stage/05-simulator-training` · Depends on: stage 04 · Read first: `CLAUDE.md`, spec §11, §12, §13
(Learning mode).

## Open decisions
- **Resolved 2026-11-01 — D6:** YAML scenario files (safe loader) validated by Pydantic.
- **Resolved 2026-11-01 — signal scaling:** a small hand-written encoding table (about 12 signals), every row with a
  source and marked "requires verification against a licensed J1939DA"; stage 06 decodes with the same table and
  a licensed import can replace it later.

## Goal
Make the simulator a realistic training truck: more ECUs, changing sensor values, injected faults and
electrical/communication failures, all driven by scenario files. The Learning mode tab lets the user practise a
diagnosis with no risk to a real vehicle. Later stages (live data, workflow, assistants) are tested against
these scenarios.

## Scope in
- Additional simulated ECUs: body controller, air-pressure / air-production management ECU (alongside
  engine, transmission, EBS from stage 02). Source addresses from a documented table; OEM-specific addresses
  marked "requires OEM verification".
- Simulated signals: each ECU broadcasts its periodic PGNs with values from a signal model (constant, ramp,
  sine, random walk, step, follow-another-signal). Raw encoding uses the same SPN definitions/scaling that
  stage 06 will decode (define the encoding table here, minimal set; stage 06 extends it).
  Minimum: engine speed, vehicle speed, coolant temp, oil pressure, fuel rate, torque, battery potential,
  ambient temp, intake manifold pressure, exhaust temp, wheel speed, air pressure.
- **Fault injection** (runtime and scripted): add/remove DTCs (active ↔ previously active, OC increments),
  sensor value out of range, open circuit (value → "not available"/error indicator + matching DTC),
  short to ground, short to battery, low supply voltage (battery potential drops, ECUs drop off below a
  threshold), communication failure (ECU stops sending), stale messages (PGN stops while others continue),
  intermittent fault (on/off pattern), bus errors / bus-off.
- **Connection conditions in scenarios**: reuse the stage-03 simulated 9-pin Deutsch connection — connector
  type, vehicle bitrate, ignition state, swapped CAN H/L, open cable, CAN2 present, interface-measured voltage —
  so a scenario can start with a connection problem (e.g. "wrong bitrate", "ignition off") that the trainee must
  find with the Connector Test screen.
- **Scenario files** (`app/simulation/scenarios/*.yaml`): truck description, ECUs, signal models, timeline of
  events, learning objectives, expected findings, hints. Starter scenarios: (1) healthy truck; (2) SPN 102 FMI 3
  boost sensor shorted high; (3) low battery / no-start; (4) EBS wheel-speed sensor open circuit;
  (5) air-pressure build-up too slow; (6) ECU communication loss.
- **Scenario runner** with play/pause/speed, injectable from a "Simulator control" panel (visible only in
  simulation mode).
- **Learning mode tab**: list scenarios, show objectives, start scenario, the user diagnoses using the normal
  tabs, then answers "what did you find / what would you test next"; show expected findings and hints; store
  attempt results locally.
- Big persistent **SIMULATION / TRAINING** banner whenever a simulated adapter is connected.

## Scope out
- Live-data dashboard UI (stage 06) — this stage produces the signals, stage 06 displays them.
- Circuit/air-brake assistant steps (stages 10–11) — scenarios may already carry the data they will need.

## Files / modules to create
`app/simulation/signals.py`, `app/simulation/injection.py`, `app/simulation/scenario.py` (Pydantic model +
loader), `app/simulation/runner.py`, `app/simulation/ecus/{body,air}.py`, `app/simulation/encoding.py`,
`app/simulation/scenarios/*.yaml`, `app/gui/tabs/learning_tab.py`, `app/gui/widgets/sim_control.py`,
migration, tests.

## Data / DB changes
Migration: `training_attempts` (id, scenario_id, started_at, finished_at, answers JSON, score nullable).

## Safety constraints
- Simulator objects can only be attached to the simulated bus; a test proves a scenario cannot be started
  while a real adapter is connected.
- Training banner always visible; reports/sessions created in training are flagged `is_training=True` (field
  added where sessions exist later; for now on attempts and scan snapshots).

## Tests required
- Scenario schema validation for all starter scenarios; invalid scenario rejected with a clear error.
- Each injection type produces the expected bus behaviour (DTC appears, PGN stops, value changes, ECU drops
  below voltage threshold).
- Deterministic replay: same scenario + seed → same frame sequence (for reproducible tests).
- Runner speed control; cannot run with a real adapter.
- Learning tab smoke test.

## Definition of done
The owner can pick a scenario, start it, see faults appear in the Fault codes tab, inject a failure from the
control panel, and complete a training attempt. Tests green; CHANGELOG; status updated.

## Owner checks before approving
1. Run each starter scenario; are they realistic for Renault/MAN/Volvo work?
2. Propose 2–3 more scenarios from real workshop cases (they become YAML files).
3. Confirm the training banner is impossible to miss.
