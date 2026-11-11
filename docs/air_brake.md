# Air-system and brake assistant (stage 11)

Guided pneumatic and brake checks with timers, live air-pressure tracking and structured records saved into the
session — always behind a strong safety gate. **Readings only:** no valve is actuated and nothing is written to
any brake or air ECU (CLAUDE.md §11, spec §9).

## The safety gate (always first)

No procedure opens until the session's safety checklist is confirmed. The confirmation is tied to the session and
its vehicle and **expires after 30 minutes or when the session changes** — then it must be re-confirmed. The spec
warning is always shown and **cannot be disabled**:

> Air suspension and spring brakes can move or apply unexpectedly. Never work under a vehicle supported only by
> air suspension. Follow the manufacturer's safety procedure.

Every confirmation is written to the audit log.

## Procedures

- **Air build-up** — start the timer and add marks (live circuit-1 pressure, or typed) as the pressure rises; the
  time from the start pressure to the target is compared with the limit.
- **Leak-down** — engine off, brakes released or applied; the pressure drop over the window is compared with the
  allowed drop (scaled to the measured time).
- **Compressor cut-in/out, air-dryer purge, reservoir pressure** — recorded with their pressures and notes
  (observations, not pass/fail).
- **Brake-chamber stroke and slack** — per wheel (axle, side, chamber type, stroke, slack type, free stroke); the
  stroke is compared with the chamber-type limit and the free stroke with the slack limit.
- **Wheel-speed sensor test** — opens the stage 10 inductive wheel-speed template.
- **Review brake (EBS) faults** — opens the Fault codes view filtered to the brake system.

All results are stored as test steps and measurements in the session's test plan, plus an `air_brake_tests` or
`brake_wheel_records` row. Summaries never state that a part is defective — they propose the next step (a leak
check, a compressor/governor check, a brake adjustment and re-measure).

## Units

Pressure uses the unit chosen in **Settings → Pressure unit** (bar / kPa / psi; bar by default). Internally all
pressures are kept in kPa (the unit the AIR1 signals decode to). Stroke is always in millimetres.

## Limits — verify before relying on them

The limits (build-up time, leak-down rates, governor window, brake-chamber stroke limits, slack free stroke) ship
in `app/assistants/air_brake/limits.yaml` as **typical workshop values, every one marked
`requires_oem_verification`**. They are **not** confirmed OEM or legal requirements. **Owner check #2:** confirm
each against the manufacturer's service data and any local legal inspection standard, and record the source. The
brake-chamber stroke limits in particular are safety-critical — confirm them with the chamber manufacturer.
