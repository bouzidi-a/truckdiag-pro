# TruckDiag Pro — Safety and legal

## Scope: diagnostics only

TruckDiag Pro **reads** a heavy truck's J1939 network and helps a technician interpret and record what it finds. On
a real vehicle it is **listen-only**: it transmits nothing. It is an aid to a qualified technician, not a
replacement for the manufacturer's service documentation or for the technician's judgement.

## What the app never does

- No ECU flashing, programming, coding or calibration writing.
- No security access (seed/key), no password or immobilizer bypass.
- No automatic clearing of fault codes and no automatic writes to any ECU.
- Nothing is ever sent to a real truck. Every frame would pass the single **transmit guard**, whose only level is
  listen-only; it refuses and audits any transmit request. Simulation and training can never reach a real bus.

These are hard rules; they are not relaxed by any setting, plugin or "for later" option.

## Write-command policy (for the future)

If, after an explicit owner decision, a limited write capability is ever added (planned v-next: only DM3 "clear
previously active faults" and DM11), it would require, every time: one confirmation per connection to enable read
requests; a separate explicit confirmation and clear warning per write; a saved scan/backup first; a stable-power
check; and an audit-log entry. A saved original scan is already required before any fault memory could be cleared.
None of this is enabled today.

## Fault codes are not a verdict

A fault code shows **what the ECU reported** — the parameter, the failure mode, the conditions and what to test
next. It does not by itself prove that a component is defective. The app's wording rules forbid any text that
declares a part defective; reports repeat this disclaimer on every page and keep ECU-reported facts, app
suggestions and the technician's own conclusions apart.

## Data sources and licensing

- The app ships a **small, hand-written** set of SPN/FMI definitions and guidance, each with its `source`, and
  **does not** copy copyrighted SAE J1939 tables into the product. A licensed J1939 Digital Annex or DBC file can
  be loaded at runtime; it stays on the user's PC and is never redistributed.
- **OEM-specific data is never invented.** Connector locations, pin-outs, ECU addresses, thresholds and limits
  ship as typical values marked *"requires OEM verification"*; the workshop confirms them against the
  manufacturer's documentation and records the source.
- Air/brake limits (build-up, leak-down, brake-chamber stroke) ship as **typical workshop values to be verified**,
  not as legal or OEM requirements. The workshop is responsible for using the correct values and for compliance
  with any local inspection standard.
- Third-party components and their licences are listed in [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)
  (PySide6/Qt under LGPL, etc.). TruckDiag Pro itself is distributed under [LICENSE](../LICENSE).

## User responsibilities

Follow the manufacturer's safety procedures. Never work under a vehicle supported only by air suspension. Use an
adapter with hardware listen-only on a real truck. Verify OEM-specific facts before relying on them. The software
is provided without warranty; see [LICENSE](../LICENSE).
