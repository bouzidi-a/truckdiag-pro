# Stage 04 — Fault-code engine, SPN/FMI knowledge base, Fault codes tab, DM3 guard

Branch: `stage/04-fault-code-engine` · Depends on: stage 02 · Read first: `CLAUDE.md`, spec §4, §6 (clear
rule), §11, §17.

## Open decisions
- **Resolved 2026-10-30 — D10:** use a small hand-written SPN set with source fields plus an importer for a
  licensed J1939DA CSV/XLSX export or DBC file. No copyrighted SAE tables in the repository; imports stay local.
- **Resolved 2026-10-30 — D9:** real interfaces remain listen-only. Build and test the complete DM3 safety
  workflow against the isolated simulator only. DM11 is excluded from v1.
- **Resolved 2026-10-25 — D16:** decode the version-4 layout and flag CM = 1 as legacy format requiring
  verification.

## Goal
Every DTC read in stage 02 becomes an understandable, honest fault record: what the ECU reported, what it
means in general, how serious it may be, what to check first — without ever claiming a part is defective.
The Fault codes tab shows active/previous/communication/ECU-reported/app-suggested items clearly separated.
DM3 is possible only through the full write safety path.

## Scope in
- **Knowledge base tables** with versioned seed data:
  - `fmi_definitions`: FMI 0–31 generic meaning (EN/FR), source.
  - `spn_definitions`: spn, name (EN/FR), unit, system, source, `source_reference`, `verification_status`
    (`verified` / `requires_oem_verification` / `user_entered`), licence note.
  - `fault_guidance`: per (spn, fmi or fmi=any, optional brand/profile): severity (informational / warning /
    critical / safety-critical), affected system (engine, brakes, transmission, aftertreatment, electrical,
    air system, body, suspension), diagnostic categories (sensor, actuator, wiring, communication, mechanical,
    configuration, software, calibration), suggested initial checks (ordered list), required tools, safety
    warnings, related SPNs, wiring-diagram reference, service-manual reference, source, verification status.
  - `user_notes` on a fault (per vehicle/session).
- **Seed content**: FMI 0–31; a starter set (~30–60) of common SPNs (e.g. 84, 91, 94, 100, 102, 105, 108, 110,
  157, 168, 171, 173, 190, 513, 3216, 3226, 3251, 4364, 5246 …) written by hand with a source per row.
  Include the spec's example SPN 102 FMI 3 guidance word for word in meaning (§4).
  Anything not sourced → `requires_oem_verification`.
- **Importer**: J1939DA CSV/XLSX export or DBC → `spn_definitions` with `source = "imported: <file>"`,
  dry-run preview, no overwrite of verified/user rows without confirmation. Imported data stays in the user's DB,
  never in the repo.
- **Interpretation engine** (`app/services/fault_engine.py`): DTC + context (ECU, lamps, OC, profile when
  available) → `FaultRecord` with: reported facts, general meaning, guidance, classification:
  `active` (DM1), `previously_active` (DM2), `communication` (missing ECU / lost messages / timeouts),
  `ecu_reported`, `app_suggestion` (rule-based hints, always labelled as suggestions).
- **Wording rules**: a single text builder; banned phrases list ("is defective", "is faulty", "replace the",
  "est défectueux", "remplacer le" …) checked by tests on all seed data and templates. Uncertain items show
  "requires OEM verification".
- **Fault codes tab**: table grouped by class (active / previously active / communication / app suggestions),
  columns SPN, FMI, OC, ECU (SA + name), parameter name, failure description, severity, system; detail panel
  with checks, tools, safety warnings, related SPNs, references, source and verification status, user notes.
  Filter/sort; copy to clipboard.
- **Scan snapshot**: "Save scan" stores the full DM1/DM2 result set + ECU list as an immutable snapshot
  (`scan_snapshots`). Stage 08 builds the session workflow on top of it.
- **DM3 (clear previously active DTCs)** through a simulator-only safety path; no real-interface transmit API
  is added and the production transmit guard remains listen-only:
  1. Button disabled unless: a scan snapshot of this connection is saved, connection is real or simulated and
     stable and the simulated interface voltage is known and above threshold.
  2. Warning dialog (EN/FR) naming target ECU(s) and consequences; user types a confirmation word.
  3. The safety service issues a single-use simulator token; the isolated simulated ECU clears its DM2 list;
     the result is captured in an after snapshot and everything is audited. Real and global clears are refused.
- Simulated ECUs support DM3 (clear their DM2 list) so the full path is testable.

## Scope out
- DM11 in the UI (unless owner decides). Live-data decoding (stage 06). Profile-specific OEM guidance
  content (stage 09 adds brand rows). PDF (stage 12).

## Files / modules to create
`app/models/knowledge.py`, `app/models/scan_snapshot.py`, `app/services/fault_engine.py`,
`app/services/wording.py`, `app/services/kb_importer.py`, `app/services/dm3_clear.py`,
`databases/seed/fmi.yaml`, `databases/seed/spn_starter.yaml`, `databases/seed/guidance_starter.yaml`
(each row with `source`), `app/gui/tabs/fault_codes_tab.py`, dialogs, migration, tests.

## Data / DB changes
Migration: `fmi_definitions`, `spn_definitions` (index spn), `fault_guidance` (index spn, fmi),
`user_notes`, `scan_snapshots` (id, session_id, created_at, payload JSON, hash; index session_id, created_at).
Seed loader idempotent, versioned.

## Safety constraints
- DM3 impossible without saved snapshot, confirmation, voltage check, single-use token; all audited.
- No automatic clearing anywhere, including after "repair confirmed".
- Wording rules enforced by tests. Every guidance row has a source or "requires OEM verification".
- No SAE copyrighted tables in the repo; importer output stays local.

## Tests required
- Seed data schema validation; every row has `source`; banned-phrase scan over all seed text and templates.
- Engine: classification of DM1/DM2/communication cases; SPN 102 FMI 3 example produces the expected guidance;
  unknown SPN → generic FMI meaning + "requires OEM verification".
- Importer: sample CSV and sample DBC (hand-made, tiny), dry run, conflict handling.
- DM3 path: blocked without snapshot; blocked with low voltage; blocked without confirmation; token single use;
  success on simulator clears DM2 and is audited with before/after. 100 % line coverage of `dm3_clear.py`.
- GUI: Fault codes tab shows the four groups with simulator data.

## Definition of done
On the simulator, faults appear grouped and explained with sources; the owner can save a scan and then clear
DM2 on a simulated ECU only through the full confirmation path. Tests green; CHANGELOG; status updated.

## Owner checks before approving
1. Read 5–10 fault explanations in EN and FR — are they correct, careful, useful in the workshop?
2. Check the starter SPN list: anything important missing for Renault/MAN/Volvo work?
3. Try to clear faults without saving the scan — must be refused.
4. Do the full DM3 path on the simulator; read the audit entries.
5. Decide D10 (J1939DA licence?) and whether DM11 should exist in v1.
