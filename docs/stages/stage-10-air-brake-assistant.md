# Stage 10 — Air-system and brake assistant

Branch: `stage/10-air-brake-assistant` · Depends on: stage 07 (stage 09 optional) · Read first: `CLAUDE.md`,
spec §9, §11.

## Open decisions
- Units — default **bar** for pressure, **mm** for stroke, with kPa/psi selectable in Settings.
- Default limits (build-up time, leak-down rate, stroke limits per chamber size) — default typical values marked
  `requires_oem_verification`; profiles may override; owner to supply local/legal requirements if any.

## Goal
Guided pneumatic and brake checks with timers, live air-pressure tracking where the truck broadcasts it, and
structured records saved into the session — always behind a strong safety checklist.

## Scope in
- **Safety gate**: before any air/brake procedure, a checklist must be confirmed (vehicle on level ground,
  wheels chocked, parking brake rule for the test, ignition state, no one under the vehicle, vehicle not
  supported only by air suspension, stands in place if working under). The spec warning is always displayed:
  "Air suspension and spring brakes can move or apply unexpectedly. Never work under a vehicle supported only by
  air suspension. Follow the manufacturer's safety procedure." (EN + FR). Confirmation is audited.
- **Air-pressure build-up timer**: start/stop, live circuit pressures from AIR1 (SPN 1087/1088 if present) or
  manual entries at time marks; time from X to Y bar; compare with expected limit.
- **Compressor loading/unloading observation**: record cut-in/cut-out pressures (live or manual) and the
  governor behaviour; notes.
- **Air-dryer purge observation**: record purge event at cut-out, duration, notes.
- **Reservoir pressure tracking**: per circuit/reservoir, manual or live, plotted (reuse PyQtGraph widget).
- **Leak-down test timer**: engine off, brakes released / applied variants; pressure drop over a set time; pass/fail
  vs limit.
- **Brake-chamber stroke record**: per wheel position, chamber type/size, measured stroke, limit, result.
- **Slack-adjuster measurement record**: per wheel, type (automatic/manual), free stroke, notes.
- **Wheel-speed sensor test**: links to the stage 09 wheel-speed template + live wheel speeds (EBC2) while
  rotating the wheel.
- **EBS fault review**: filter the Fault codes view to the brake system (SA 0x0B etc. + profile EBS ECUs).
- All results stored as measurements/test steps in the session; summary with the stage 03 wording rules.

## Scope out
- Any actuation of valves or ECU-controlled tests (would be writes/routines — not in v1).

## Files / modules to create
`app/assistants/air_brake/{safety_gate,timers,procedures,records,summary}.py`,
`app/assistants/air_brake/limits.yaml` (with sources), `app/gui/tabs/air_brake_tab.py`, migration, tests.

## Data / DB changes
Migration: `air_brake_tests` (id, session_id, type, started_at, finished_at, data JSON, result),
`brake_wheel_records` (session_id, axle, side, chamber_type, stroke_mm, slack_type, free_stroke_mm, result).

## Safety constraints
- No procedure screen opens without the confirmed safety checklist in this session (re-confirm after 30 minutes
  or vehicle change).
- Warning text cannot be hidden or disabled in settings.
- No commands sent to any brake/air ECU.

## Tests required
- Safety gate blocks every procedure until confirmed; confirmation audited; expiry works (fake clock).
- Timers with fake clock: build-up and leak-down calculations and pass/fail.
- Live pressure tracking from a simulator scenario (air-pressure build-up slow scenario from stage 04).
- Records: stroke/slack per wheel, limits by chamber type.
- Warning text present in EN and FR.

## Definition of done
On the "slow air build-up" scenario, the owner passes the safety gate, runs the build-up and leak-down tests,
records strokes for one axle, and sees results in the session test plan. Tests green; CHANGELOG; status updated.

## Owner checks before approving
1. Is the safety checklist complete for your workshop? Anything to add?
2. Are the procedures and default limits realistic? Provide the limits you use (and their source).
3. Run each procedure once with the simulator.
