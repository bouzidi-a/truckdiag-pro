# Review notes — critique of the original 11-phase order

Source: `docs/00-original-spec.md` §16. Written 2026-10-20 as input for the owner discussion.
The stage list in `docs/stages/README.md` applies these recommendations; every point here is still open for
discussion. Stage numbers below are those of the current 14-stage plan (after the
connector stage 03 was inserted, see §4).

## 1. What is wrong or missing in the original order

1. **The guided workflow (§6) and test plans have no phase.** Vehicle/session entry (VIN, complaint, conditions),
   the 13 guided steps, the rule "no clearing before the original scan is saved", test plans and repair records
   are part of the version-1 definition of done (§17), but none of the 11 phases builds them.
   → New stage 08 "Vehicle sessions and guided workflow".
2. **Real hardware comes last.** Real adapters are hidden inside phase 2 next to the simulator, but in practice
   they would only be tested on a truck in phase 11. If J1939 decoding is only tested against our own simulator,
   it will agree with our own mistakes.
   → Simulator first (stage 01), real Windows adapters as their own stage (07) right after live data, so the
   owner reads real DM1 and live values on a real truck in the middle of the project.
3. **The simulator is one phase but has two very different parts.** A basic simulated bus is needed
   immediately (to test the CAN layer and J1939). Fault injection, low voltage, stale messages and training
   scenarios are needed later (to test live-data staleness and fault handling).
   → Basic simulated bus in stage 01, simulated ECUs in stage 02, scenarios/training in stage 05.
4. **Fault-code work is split in the wrong place.** DM1/DM2 decoding (SPN/FMI/OC/CM bit fields) is protocol
   work and belongs with the J1939 parser. The knowledge part (descriptions, severity, checks, sources,
   DM3 guard) belongs right after it.
   → Stage 02 decodes DTCs; stage 04 interprets them.
5. **Phases 6 and 10 duplicate work.** "Renault Premium Lander profile" and later "MAN/Volvo profile structure"
   would build the profile system twice.
   → One stage (09): schema + loader + validator + full Renault Premium Lander + MAN TGA/TGS and Volvo FH skeletons.
6. **Phase 1 should not create the whole database.** Designing all 16 tables (§14) before the features exist
   produces a schema that will be wrong. → Stage 00 creates the DB, migrations and audit log only; every later
   stage adds its own tables through a migration.
7. **Phase 11 mixes three things.** Tests must be written in every stage (not at the end); documentation grows
   per stage; only packaging, the user manual and the final integration run stay in the last stage (13).

## 2. Risks

- **"Reading" still means transmitting.** Address Claimed, DM2, ECU identification and VIN all need a Request
  (PGN 59904), and the tool must claim its own source address (usually 0xF9). A literal "never transmit" rule
  means listen-only: broadcast DM1 and live data only, no DM2 and no ECU list. Proposed policy (open decision):
  - Level 0 *Listen-only* — default at every connection; the transmit guard refuses everything.
  - Level 1 *Read requests* — Address Claim + a fixed whitelist of read-only Request PGNs, after one
    confirmation per connection.
  - Level 2 *Write* — DM3, DM11 (and nothing else in v1): each one needs its own confirmation, warning, saved
    scan, battery-voltage check and audit entry.
- **Windows hardware.** Each adapter needs a vendor driver/DLL (PCAN-Basic, Kvaser CANlib, Vector XL Driver
  Library); CANable with candleLight firmware needs a WinUSB driver (Zadig) for gs_usb, or slcan firmware
  over a COM port. 32/64-bit DLL mismatches are common. None of this runs in automated tests, so stage 06 is
  mostly a manual checklist on a truck or a 24 V bench.
- **J1939 data licensing.** The full SPN/PGN tables (SAE J1939DA, J1939-71/73) are copyrighted and sold by
  SAE. They must not be copied into the app. Plan: ship a small hand-written set of common SPNs with a source
  field + an importer for a licensed J1939DA (CSV/XLSX export) or DBC file. Generic FMI 0–31 meanings are short
  and widely published; ship them with a source field.
- **OEM limits.** Many Renault/Volvo/MAN faults are only reachable through proprietary protocols (Volvo/Renault
  Tech Tool, MAN-cats, UDS/KWP over CAN). J1939 DM1/DM2 shows only what ECUs broadcast. Older ECUs may use
  J1587/J1708 (not CAN, out of scope for v1). The 16-pin diagnostic connector may be behind a gateway or expose
  a different bus than the J1939 powertrain bus. Every OEM fact (connector location, ECU address, fault meaning)
  carries a source reference or "requires OEM verification".
- **Performance.** A loaded 250 kbit/s J1939 bus carries ~1,000–2,000 frames/s. Bus reading must run outside the
  GUI thread from stage 01, with batched UI updates; otherwise the window freezes.
- **Safety wording.** The app must never claim a component is defective (§4). This must be enforced in text
  templates and covered by tests, not left to good intentions.

## 3. Technology choices (recommended defaults)

| Choice | Default | Alternative | Why the default |
|---|---|---|---|
| GUI | PySide6 | PyQt6 | LGPL (official Qt for Python); PyQt6 is GPL or paid commercial licence |
| ORM / migrations | SQLAlchemy 2.0 + Alembic | SQLModel | Spec requires migration scripts; Alembic is the standard; SQLModel adds little |
| Live graphs | PyQtGraph | Matplotlib | Fast enough for live data; exports PNG for the PDF, so Matplotlib is not needed |
| PDF | ReportLab | WeasyPrint | WeasyPrint needs GTK/Pango on Windows — hard to install and package |
| Profiles | YAML + Pydantic validation | JSON | Comments allowed, easier for the owner to edit by hand |
| Packaging | PyInstaller one-folder + Inno Setup | Nuitka, Briefcase | Most proven with Qt on Windows |
| Python | 3.12 | 3.11 / 3.13 | Stable; all libraries above support it |

## 4. Connector module request (added 2026-10-20)

Source: `docs/01-connector-module-request.md`. How it was folded into the plan:

- **New stage 03** "Diagnostic connector, adapter cable, connection wizard, connector test", placed right after the
  J1939 core because its connection tests need Address Claimed, ECU discovery and DM1 detection. All later stages
  were renumbered (+1); the plan now has 14 stages.
- The request's six-layer data path is made explicit: `HardwareInterface` and `CanFrameListener` (stage 01),
  `J1939Parser` (stage 02), connector and cable models (stage 03). Stage 01's Connect tab is kept thin and is
  replaced by the "Connection & Connector" page in stage 03.
- The request's safety rules were added to the transmit guard (stage 01: error-passive/bus-off stops all
  transmissions, no automatic re-arm, no writes to unknown CAN IDs, bitrate/channel changes audited) and to
  `CLAUDE.md`.
- Real interface capabilities (channel, termination, voltage measurement, electrical-fault reporting) are
  implemented in stage 07; profile connector sections in stage 09; connector/cable in the PDF in stage 12;
  user manual and developer guide in stage 13.

**Important risk — which connector the owner's trucks actually have (open decision D17).** The SAE J1939
9-pin Deutsch connector is mainly a North American standard. European heavy trucks such as Renault Premium
Lander, MAN TGA/TGS and Volvo FH commonly have a 16-pin OBD-style diagnostic socket (and some older vehicles
OEM-specific connectors). The plan therefore models the 9-pin Deutsch fully as requested, adds the 16-pin and
OEM-specific connectors as placeholder definitions with every pin marked "verify with OEM wiring diagram", and
makes "which connector is on this truck" the first line of the real-truck checklist in stage 07. No pinout is
written for those connectors until the owner provides a sourced one. The owner may decide to give the 16-pin
connector full support in stage 03.

Other points to confirm: the DB9 cable preset (D18) against the owner's real cable; the voltage thresholds (D19);
never powering an interface from pin B unless its documentation permits 24 V (D20). The exact Type 1 / Type 2
mating rule is written into `docs/connectors.md` only with a source (SAE J1939-13); otherwise it is marked
"requires verification".
