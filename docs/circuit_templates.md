# Circuit templates — how to write and extend them (stage 10)

A **circuit template** turns one electrical test (a sensor or actuator) into a guided, step-by-step procedure that
records measurements and writes a cautious summary into the session's test plan. Templates are plain YAML files —
data only, no code runs from them.

- Shipped templates: `app/assistants/circuit/templates/*.yaml` (boost-pressure 3-wire sensor, 2-wire NTC
  temperature sensor, inductive wheel-speed sensor, solenoid valve, relay, PWM actuator, CAN node, battery and
  ground circuit). **Do not edit these in place.**
- Your own templates: `%LOCALAPPDATA%\TruckDiagPro\circuit_templates\*.yaml`. A file here with the same `key` as a
  shipped one **overrides** it. To change a shipped template: copy it there, edit the copy, press **Reload
  templates**.

## The golden rules

1. **No invented data.** Every numeric expectation is a `expected:` block with a `source` and a `verification`
   state (`verified` / `workshop_experience` / `requires_oem_verification`). The shipped defaults are typical
   workshop values; where they are sensor-specific they ship as `requires_oem_verification` ("verify with OEM
   wiring diagram"). **Owner check #3:** correct the thresholds where you know better values, and record the
   source.
2. **Safe wording.** A summary never states that a part is defective. It reports what was measured against what
   was expected and proposes the next verification. Every conclusion and summary is checked against the
   banned-phrase list (`app/services/wording.py`) when the file loads — a forbidden phrase stops the template
   loading, with the file named.
3. **Readings only.** The assistant never commands an actuator or writes to an ECU (listen-only, CLAUDE.md §11).

## How the interpretation works

For each measurement the engine decides **pass / fail / inconclusive** against its expected range (a missing
reading is always *inconclusive*, never a pass). It then evaluates the `rules:` — each rule watches one
measurement for a `condition` (`below_min`, `above_max`, `out_of_range`, `within_range`, `missing`) and, when it
matches, contributes its cautious conclusion to the summary. A reading that fails with no matching rule gets a
neutral "outside the expected range — recheck the measurement and the wiring" line. The overall result is:

- **inconclusive** if any reading is missing,
- **fail** if any reading is out of range,
- **pass** otherwise.

## What a template contains

- `key`, `category` (sensor / actuator / network / power), `signal_kind`, `component_en/fr`, `description_en/fr`.
- `related_spn` / `related_spns`: the live parameter(s) shown beside the test and used by the fault detail
  **Test this circuit** action to find a matching template.
- `wires`: each wire's `role` (reference / signal / ground / supply / can_h / can_l / return / other) and label.
- `connector_pinout`: a sourced fact (ships as `requires_oem_verification`).
- `safety_notes`: translation keys (e.g. `safety.secure_vehicle`, `circuit.safety.no_resistance_live`) or free
  text, shown first.
- `steps`: each with `instruction_en/fr`, optional `safety_en/fr`, `ignition` (off / on / cranking / running /
  any), `meter_setup_en/fr`, and an optional `measurement` (`key`, name, `quantity`, `unit`, `expected`).
- `rules`: `measurement`, `condition`, `severity`, `conclusion_en/fr`.
- `summary_ok_en/fr` and `summary_incomplete_en/fr`.

The full schema is `app/assistants/circuit/schema.py`. Validate a file from the command line is not needed — press
**Reload templates** in the app and any error names the file and the problem.

## Running a test

1. Open **Circuit assistant**, pick an open session and the component.
2. Read each step (ignition state, meter setup, safety note) and type the reading into its field; leave a field as
   "not measured" if you did not take that reading.
3. Press **Record to test plan**. The cautious summary and every reading are written into the session's test plan
   (one test step plus one measurement per reading) and a `circuit_tests` row keeps the result.
