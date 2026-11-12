# PDF reports and report search (stage 12)

One click turns a diagnostic session into a professional PDF, stored locally with a database record and a file
hash, and searchable afterwards. Reports are generated in **English or French, chosen per report** and independent
of the app's UI language.

## What a report contains (spec §10)

Workshop identity and technician, vehicle (VIN, make/model/year/engine/gearbox, registration), date, complaint and
conditions; the connection details when available; the **active (DM1)** and **previously active (DM2)** fault
tables (SPN, FMI, OC, ECU, description, severity, with the source/verification note); the before/after scan
comparison; a live-data snapshot; the circuit and air/brake measurements; the technician's checks and notes; the
app's suggested next steps (clearly labelled as suggestions, not conclusions); repairs performed; and signature
fields. Training sessions are stamped **"TRAINING / SIMULATION — NOT A VEHICLE REPORT"**.

Every page carries the fixed disclaimer: *fault codes indicate what the ECU reported; they do not by themselves
prove that a component is defective.* The report keeps **ECU-reported facts, app suggestions and the technician's
own entries** apart (CLAUDE.md). The app-generated text (fault descriptions, suggestions, measurement labels) is
checked against the wording rules — it never claims a part is defective; the technician's own notes and repair
entries are their conclusions and are printed as written.

## Generating and finding reports

- **Reports tab → choose a session → Generate (EN) / Generate (FR).** The PDF is written to
  `%LOCALAPPDATA%\TruckDiagPro\reports\` with a report id like `20261112-42-v1`.
- **Regenerating never overwrites** an earlier file — it creates a new version (v2, v3 …). A report can be marked
  **finalized**.
- **Search** by VIN, technician, date range, **fault code (SPN / FMI)** or a full-text match on the complaint,
  notes and fault descriptions (SQLite FTS5). Open the PDF, open its folder, or open the session.

## Fonts

A TrueType font is embedded (subset) in every PDF so French accents render regardless of the viewer — see
`app/reports/fonts/NOTES.md`. Bitstream Vera (bundled with ReportLab) is used by default; drop a DejaVu/Noto family
into `app/reports/fonts/` for scripts it does not cover (e.g. Arabic, D12).

## Workshop identity

Set the workshop **name, address, phone and optional logo** in **Settings** (owner decision D15). They are blank
until you fill them, and then appear in the header of every report. Paper size is **A4**.
