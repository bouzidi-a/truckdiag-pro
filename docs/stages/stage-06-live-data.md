# Stage 06 — Live data: decoding, staleness, dashboard, graphs, recording, export, playback

Branch: `stage/06-live-data` · Depends on: stage 05 · Read first: `CLAUDE.md`, spec §3 (live parameters), §5.

## Open decisions
- **Resolved 2026-11-03 — D4:** PyQtGraph.
- **Resolved 2026-10-30 — D10:** hand-written signal definitions with sources + DBC import (cantools); imported
  data stays local.
- **Resolved 2026-11-03 — pressure display:** pressures are shown in **bar** (stored and decoded in kPa).

## Goal
Show live truck parameters honestly: with units, valid ranges, missing and stale values clearly marked, a
signal-quality indicator, real-time graphs, and the ability to record a session, export it, and play it back.

## Scope in
- **Signal definitions** (`databases/seed/signals.yaml`): PGN, SPN, name EN/FR, start bit/byte, length,
  scale, offset, unit, valid range, "not available"/"error" encodings (J1939 0xFE/0xFF patterns), expected
  period, source. Starter set (verify each against a source before marking `verified`):
  engine speed SPN 190 (EEC1 PGN 61444), actual torque SPN 513 (EEC1), vehicle speed SPN 84 (CCVS1 65265),
  coolant temp SPN 110 (ET1 65262), oil pressure SPN 100 and fuel delivery pressure SPN 94 (EFL/P1 65263),
  fuel rate SPN 183 (LFE1 65266), battery potential SPN 168 (VEP1 65271), ambient air temp SPN 171 (AMB 65269),
  intake manifold (boost) pressure SPN 102 and exhaust gas temp SPN 173 (IC1 65270), wheel speeds (EBC2 65215),
  service-brake air pressure circuits SPN 1087/1088 (AIR1 65198). EGR / DPF status signals where a public source
  exists; else "requires OEM verification".
- DBC support: load a DBC with cantools (J1939 DBC) as an additional/overriding signal source.
- **Decoder service**: subscribes to J1939 messages, decodes all defined SPNs per source address, emits
  `SignalValue(spn, sa, value, unit, raw, timestamp, status)` where status ∈ ok / not_available / error /
  out_of_range / stale.
- **Staleness**: per-signal timeout = max(configurable global timeout, k × expected period); stale values are
  shown greyed with age, never as current. Missing (never received) shown as "—" with reason.
- **Signal quality** per signal: update rate vs expected, % of error/not-available values, gaps.
- **Dashboard tab**: connection status, interface, bitrate, battery voltage, engine speed, vehicle speed,
  coolant, oil pressure, fuel pressure, boost pressure, EGR status, DPF/aftertreatment status (if available),
  active fault count (from stage 04), warning-lamp status (DM1 lamps). Large readable tiles.
- **Live data tab**: searchable table of all decoded signals with SA, value, unit, range, status, age, quality;
  select signals for graphing.
- **Graphs tab**: PyQtGraph, multiple synchronized plots, time window selector, pause, cursor read-out,
  export current graph as PNG (reused by PDF in stage 12).
- **Recording**: record selected or all signals to the DB (`live_samples`, batched writes) linked to the raw CAN
  log; markers/annotations during recording.
- **Export**: CSV and JSON for a recording (with units and status columns).
- **Playback**: replay a recording (from samples, or from the raw CAN log through the decoder) at 0.5×–4×
  speed into the same dashboard/graphs, clearly labelled PLAYBACK.

## Scope out
- Profile-specific parameter lists (stage 09 adds per-brand lists on top of this).
- Report graphs layout (stage 12).

## Files / modules to create
`app/protocols/j1939/signals.py`, `app/services/live_decoder.py`, `app/services/staleness.py`,
`app/services/recorder.py`, `app/services/playback.py`, `app/services/export.py`,
`databases/seed/signals.yaml`, `app/gui/tabs/{dashboard_tab,live_data_tab,graphs_tab}.py`,
`app/gui/widgets/value_tile.py`, migration, tests.

## Data / DB changes
Migration: `live_parameters` (definitions cache: spn, pgn, name, unit, range, source), `recordings` (id,
session_id, started_at, ended_at, can_log_id, notes), `live_samples` (recording_id, ts, sa, spn, value,
status; index (recording_id, ts), index spn), `recording_markers`.

## Safety constraints
- Read-only stage: no transmits beyond what stage 02 allows (on-request PGNs that are not broadcast need level 1).
- Never show a stale value as current; never fill missing values by interpolation in the live view.
- Playback and simulation are always labelled.

## Tests required
- Decoding of every starter signal from hand-built payloads (normal, not-available, error, out-of-range).
- Staleness timing with a fake clock; missing vs stale distinction.
- Quality metrics on a simulated signal with gaps.
- Recorder batching under 2,000 frames/s without GUI blocking; export CSV/JSON round trip; playback produces the
  same values as live at 1×.
- DBC loading with a tiny hand-made DBC.
- GUI smoke tests for the three tabs with a running scenario.

## Definition of done
With a scenario running: dashboard and live table update, a stale-message injection greys the value with its age,
graphs work, a recording can be made, exported to CSV/JSON and played back. Tests green; CHANGELOG; status updated.

## Owner checks before approving
1. Dashboard readable from 1–2 m away? Units correct (°C, kPa/bar, km/h, V)? Bar vs kPa preference?
2. Inject a stale message — is the "stale" display clear?
3. Record 2 minutes, export CSV, open in Excel.
4. Play back the recording.
