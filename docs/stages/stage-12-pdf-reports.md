# Stage 12 — PDF reports and report search

Branch: `stage/12-pdf-reports` · Depends on: stages 08–11 · Read first: `CLAUDE.md`, spec §10.

## Open decisions
- D5 PDF library — default **ReportLab**.
- D15 Workshop identity — default: name, address, phone, optional logo, entered in Settings.
- Report language — default: chosen per report (EN or FR), independent of the UI language.
- Paper size — default **A4**.

## Goal
One-click professional PDF report for a diagnostic session, stored locally and searchable.

## Scope in
- **Report content** (spec §10): workshop and technician name, VIN, make/model/year/engine/gearbox, date/time,
  interface type, connector type, adapter cable, CAN channel and bitrate (from the stage-03 connection
  profile), connection status and connector-test results, battery voltage, complaint, full fault table with active / previously
  active separation (SPN, FMI, OC, ECU, description, severity; source/verification note where relevant),
  original vs post-repair scan comparison, live-data snapshot (selected values with units/status), graphs (PNG
  from stage 06 widgets), measurements (circuit and air/brake), technician notes, recommended next steps,
  parts replaced, repairs performed, post-repair verification and road test, signature fields (technician,
  customer), training watermark for training sessions, page numbers, report id.
- Fixed disclaimer: fault codes indicate what the ECU reported; they do not by themselves prove a component is
  defective.
- **Report builder** (`app/reports/`): data collection from the session → report model → ReportLab layout;
  section toggles (include graphs, include raw DTC bytes, etc.).
- Unicode fonts embedded (DejaVu or Noto) so French accents (and later Arabic, if D12) render.
- Reports saved in the data dir with a DB record and file hash; regenerating creates a new version, never
  overwrites a finalized report.
- **Reports tab**: list + search by VIN, date range, technician, fault code (SPN/FMI), complaint text; open PDF,
  open session, export folder.

## Scope out
- Emailing or uploading reports (offline-first; maybe roadmap). Digital signatures (roadmap).

## Files / modules to create
`app/reports/{model,collector,pdf_builder,styles,fonts}.py`, `app/reports/fonts/` (licence files included),
`app/services/report_search.py`, `app/gui/tabs/reports_tab.py`, migration, tests.

## Data / DB changes
Migration: `reports` (id, session_id, version, language, created_at, file_path, file_hash, finalized,
technician; indexes VIN via session/vehicle join, created_at, technician), full-text search table (SQLite FTS5)
over complaint, notes and fault descriptions.

## Safety constraints
- Report clearly separates ECU-reported facts, app suggestions and technician conclusions.
- Training reports watermarked "TRAINING / SIMULATION — NOT A VEHICLE REPORT".
- Finalized reports immutable (new version instead).

## Tests required
- Report model from a full simulator session; PDF generated; text extraction (pypdf) contains the key fields,
  French accents correct.
- Wording rules applied to all report text.
- Training watermark present for training sessions.
- Search by each criterion; FTS search on complaint text.
- Versioning: regenerate creates v2, v1 untouched.

## Definition of done
From a completed simulator session the owner generates EN and FR PDFs, prints one, and finds it again through
search. Tests green; CHANGELOG; status updated.

## Owner checks before approving
1. Print the report. Would you give it to a customer? Layout, logo, wording.
2. Check French text.
3. Search for reports by VIN and by fault code.
