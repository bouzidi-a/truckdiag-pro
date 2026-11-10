# Stage 08 — Vehicle sessions, guided workflow, test plans, repairs

Branch: `stage/08-sessions-workflow` · Depends on: stage 07 · Read first: `CLAUDE.md`, spec §6, §10 (what a
report needs), §11, §14.

## Open decisions
- **Resolved 2026-11-10:** the workflow is **strict** — steps are done in order, none skipped. The safety rules
  below are strict as well.
- **Resolved 2026-11-10:** technicians are a **simple name list** (no passwords).
- **Resolved 2026-11-10:** each session stores the **customer name and phone** and the vehicle **registration**.

## Goal
Turn the tools from stages 01–07 into a real workshop job: one diagnostic session per vehicle visit, with
vehicle data, complaint, the guided steps from spec §6, a test plan, measurements, repairs and the post-repair
check. This stage was missing from the original phase list.

## Scope in
- **Vehicles**: VIN (validated 17 chars, check digit warning not error — EU VINs often have no check digit),
  make, model, year, engine, gearbox, brake system, registration, notes. VIN read from the bus (PGN 65260) can
  pre-fill with user confirmation. Vehicle list with search.
- **Diagnostic sessions**: vehicle, technician, date/time, customer complaint, warning lamps reported, driving
  conditions, fault frequency (always / intermittent / once), environmental conditions, odometer/engine hours
  (from bus if available), `is_training` flag, status (open / closed).
- **Guided workflow** (stepper panel, each step records who/when/result/notes):
  pre-scan → battery-voltage check → full-system scan → active fault review → historical fault review →
  live-data capture → fault prioritization → test-plan creation → measurement recording → repair confirmation →
  post-repair scan → road-test validation → report (report generation itself in stage 12; this step just
  marks the session ready for report).
- **Strict safety rules**: (1) clearing fault memory (DM3) is impossible until the session's original
  (pre-repair) scan snapshot is saved — link stage 04's snapshot to the session and enforce it; (2) the
  post-repair scan is stored as a separate snapshot and compared with the original (new / cleared / still present).
- **Fault prioritization**: order faults by severity, active vs previous, lamps, OC; user can reorder; reasons stored.
- **Test plans**: per session, list of test steps (from fault guidance checks, or free text, later from the
  circuit/air-brake assistants), each with expected result, actual result, pass/fail/inconclusive, measurement
  links. Test plan tab.
- **Measurements** (generic): name, value, unit, expected range, method (multimeter, pressure gauge, …), linked
  to a test step; stages 10/11 add specialized templates on top.
- **Repairs**: work performed, parts replaced (part number, description, quantity — free text, optional link
  to a future parts catalogue), technician, time.
- Session list with search (VIN, date, technician, complaint, fault code).

## Scope out
- PDF generation (stage 12). Vehicle profile selection logic (stage 09 hooks into the vehicle record).
- Circuit and air/brake templates (stages 10, 11).

## Files / modules to create
`app/models/{vehicle,session,workflow,test_plan,measurement,repair}.py`, `app/services/session_service.py`,
`app/services/workflow.py` (state machine), `app/services/scan_compare.py`, `app/gui/tabs/test_plan_tab.py`,
`app/gui/widgets/workflow_stepper.py`, vehicle/session dialogs, migration, tests.

## Data / DB changes
Migration: `vehicles` (index VIN), `diagnostic_sessions` (index vehicle_id, started_at, technician),
`workflow_steps`, `test_plans`, `test_steps`, `measurements` (index session_id), `repairs`, `technicians`;
add `session_id` foreign keys to `scan_snapshots`, `recordings`, `can_logs`, `ecus`, `dtc_readings` where
nullable before.

## Safety constraints
- DM3 enforcement now checks *this session's* original snapshot.
- All session/workflow actions audited with session_id.
- Training sessions can never be mixed with real ones (flag immutable, shown in lists).

## Tests required
- VIN validation (with and without check digit), pre-fill from bus.
- Workflow state machine: advisory skip requires reason; strict rules cannot be bypassed.
- DM3 blocked until original snapshot saved in this session (integration with simulator).
- Scan comparison: new / cleared / still present.
- Test plan creation from fault guidance; measurement pass/fail by range.
- Migration up/down with existing stage 01–07 data.

## Definition of done
On the simulator (scenario "SPN 102 FMI 3"): create vehicle + session, walk all steps, build a test plan from the
fault guidance, record measurements and a repair, run the post-repair scan, see the comparison. Tests green;
CHANGELOG; status updated.

## Owner checks before approving
1. Walk a full session as you would on a real job — any step missing, in the wrong order, or too slow?
2. Are the vehicle/session fields right for your workshop (registration, customer name, phone?).
3. Strict vs advisory steps — confirm the default.
