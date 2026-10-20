# Stage 09 — Circuit Test Assistant

Branch: `stage/09-circuit-assistant` · Depends on: stage 07 (uses sessions, test plans, measurements) and
stage 08 (optional profile links) · Can swap order with stage 10 · Read first: `CLAUDE.md`, spec §8.

## Open decisions
- Template format — default **YAML templates** (same validation approach as profiles) so the owner can add
  circuits without code.
- Default numeric thresholds (e.g. ground voltage drop limit) — default values are typical workshop values
  marked `requires_oem_verification`; profiles may override them.

## Goal
A step-by-step electrical test guide for a selected sensor or actuator that records measurements, interprets
pass/fail against expected ranges, and writes a cautious automatic summary into the session's test plan.

## Scope in
- **Circuit template schema**: circuit type, number of wires, wire roles (reference / signal / ground / supply /
  CAN-H / CAN-L), expected reference voltage, ground type (ECU ground / chassis), signal type (analog voltage,
  resistance, frequency/AC, PWM, digital, CAN), resistance range, expected live-data behaviour (link to SPN),
  connector pinout field (user/profile filled), wiring-diagram reference, step list (instruction, safety
  note, measurement field: quantity, unit, expected min/max, ignition state, meter setup), pass/fail rules,
  summary text templates, source/verification per numeric value.
- **Shipped templates**: 3-wire analog pressure sensor, 2-wire temperature sensor (NTC), wheel-speed sensor
  (inductive/active), solenoid valve, relay, PWM actuator, CAN node (termination 60 Ω check, CAN-H/L voltages),
  battery and ground circuit (rest voltage, cranking drop, voltage drop on grounds).
- **Example procedure** (spec §8, boost-pressure sensor): confirm ignition state; battery voltage; locate
  connector; identify reference, ground and signal wires; check 5 V reference; ground voltage drop; signal voltage;
  compare with a mechanical gauge; check signal wire for short to supply/ground; record; conclusion.
- **Assistant UI** (Circuit assistant tab): choose component (from fault detail "test this circuit", from
  profile, or manual), walk steps, big numeric entry fields, live value panel showing the related SPN from
  stage 05 next to the measurement, pass/fail/inconclusive per step with reason.
- **Interpretation**: rule evaluation → step results → automatic fault summary (e.g. "5 V reference
  measured 0.2 V at the sensor connector: reference circuit open or ECU output not present — check wiring
  between ECU and connector before any part replacement"). Uses stage 03 wording rules (no "defective").
- Results saved as measurements + test steps in the current session's test plan.

## Scope out
- Air/brake procedures (stage 10). Oscilloscope/automatic meter integration (future roadmap).

## Files / modules to create
`app/assistants/circuit/{schema,engine,summary}.py`, `app/assistants/circuit/templates/*.yaml`,
`app/gui/tabs/circuit_assistant_tab.py`, migration (if needed), tests.

## Data / DB changes
Migration: `circuit_tests` (id, session_id, template_key, component, started_at, finished_at, summary,
result) linked to existing `test_steps` / `measurements`.

## Safety constraints
- Each template starts with relevant safety notes (ignition state, never back-probe with excessive force,
  never measure resistance on a powered circuit, airbag/high-energy circuits excluded).
- Summaries never declare a part defective; always propose the next verification.
- Numeric expectations without a source are visibly marked `requires_oem_verification`.

## Tests required
- All shipped templates validate; each numeric expectation has source/verification.
- Rule engine: pass/fail/inconclusive boundaries; missing measurement → inconclusive.
- Boost-sensor example end-to-end produces the expected summary for 3 cases (reference missing, ground drop high,
  signal shorted to supply).
- Wording rules on all summary templates.
- GUI smoke test from a fault detail "test this circuit".

## Definition of done
From an SPN 102 FMI 3 fault in a simulator session, the owner runs the boost-sensor procedure, enters values, gets a
cautious summary, and finds it in the test plan. Tests green; CHANGELOG; status updated.

## Owner checks before approving
1. Run 3 templates with realistic values from your workshop experience.
2. Are the procedures in the order a technician really works? Missing templates (e.g. NOx sensor, injector)?
3. Correct the default thresholds where you know better values (with source).
