# TruckDiag Pro — Roadmap

Possible future work, after v1.0. Each item keeps the project's safety line: **diagnostics-first, listen-only by
default, no invented OEM data, every write explicitly confirmed.** Nothing here is committed; the owner picks
priorities (owner check #3 of stage 13).

## Near term

- **Verify the shipped defaults.** Confirm vehicle-profile facts (connector, pin-outs, ECU addresses), circuit
  thresholds and air/brake limits against OEM documentation; change the verification badges with real sources.
  This is the single most valuable next task and needs no code.
- **Real-truck captures → regression tests.** From anonymised captures (see the hardware checklist), add decoding
  regression tests and fix any issue found. Listen-only.
- **DBC / J1939 Digital Annex import polish.** Larger signal sets loaded at runtime (already supported); better
  mapping UI. Licensed data stays on the PC.

## Diagnostics breadth (read-only)

- **Read requests** (behind one confirmation per connection): request DM2, component identification, hours — still
  no writes. This is the first step that transmits, and needs the owner's explicit D9 re-decision.
- **UDS / KWP2000 read-only** and **J1587/J1708** for older trucks: read DTCs and data, no routines, no writes.
- **OEM fault tables** under a held licence (never copied into the repo).

## Guarded write capability (only after an explicit owner decision)

- **DM3 / DM11 fault clearing** with the full guard rail already designed (saved scan, stable power, per-write
  confirmation, warning, audit). This is the only write category ever considered, and it stays off until the owner
  decides. ECU flashing, coding, security-access and emissions-system changes remain **out of scope** permanently.

## Platform and workflow

- **Linux build** (python-can SocketCAN already present).
- **Arabic UI** (RTL is already supported in the i18n layer; needs a fuller embedded font for reports — D12).
- **Parts-catalogue link** with the separate *TruckParts Manager* app.
- **PDF polish**: embedded logo sizing, graph snapshots in the report, report templates per workshop.
- **Signed installer** (removes the SmartScreen warning) once a certificate is purchased; auto-update.
