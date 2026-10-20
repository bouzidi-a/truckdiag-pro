# TruckDiag Pro — original specification (as given by the owner, 2026-10-20)

This is the owner's original brief. It is the source for the stage prompts in `docs/stages/`.
Nothing gets built until each stage prompt has been discussed and approved.

## Role and goal
Senior automotive embedded-systems and desktop-application developer. Build a modular, professional,
offline-first truck diagnostic application called "TruckDiag Pro".

It helps a heavy-truck technician connect a diagnostic interface to a truck, read CAN/J1939 data, detect ECUs,
read and organize fault codes, view live parameters, record diagnostic sessions, and follow structured
troubleshooting.

Windows first, with an architecture that can later support Linux. The user works on Renault Premium Lander,
MAN TGA/TGS, Volvo FH and other heavy-duty vehicles.

Version 1 must be safe, useful and focused on diagnostics: no ECU programming, flashing, security bypass,
immobilizer coding or any unauthorized modification.

## 1. Technology stack
- Python 3.11+ core; PyQt6 or PySide6 GUI; SQLite local storage.
- python-can (CAN), python-can-isotp (ISO-TP where needed), cantools (DBC/J1939 parsing).
- Matplotlib or PyQtGraph (live graphs); ReportLab or WeasyPrint (PDF).
- pytest; SQLAlchemy or SQLModel (models); Pydantic (config and validation).

Project structure:
```
truckdiag/
├── app/
│   ├── main.py
│   ├── gui/ core/ communication/ protocols/ models/ services/ reports/ utils/
├── databases/  profiles/  plugins/  tests/  docs/
├── requirements.txt
└── README.md
```
Use interfaces/abstract classes so new hardware interfaces, vehicle brands and protocols can be added later
without rewriting the application.

## 2. Hardware communication
Pluggable diagnostic-interface layer with adapters for: SocketCAN (Linux), PCAN, Kvaser, Vector (where available),
generic CANable/USB-CAN adapters with a compatible interface, and a simulation mode.

The layer provides: connect/disconnect; automatic interface detection where possible; bitrate 125/250/500 kbit/s
and 1 Mbit/s; CAN 2.0A and 2.0B; 11-bit and 29-bit IDs; error counters and bus status; read/write frames;
timestamping; raw CAN logging; reconnection after temporary loss; clear warnings when the bus is offline,
overloaded or has errors.

**Never send write commands by default. Every write operation needs explicit user confirmation.**

## 3. J1939 support
- Detect the vehicle network; identify ECUs by source address.
- Request and parse Address Claimed; request ECU identification where supported.
- Parse PGN, priority, source address, destination address and payload; decode standard messages using a database.
- Read DM1 (active DTCs) and DM2 (previously active DTCs).
- Parse DTC fields: SPN, FMI, occurrence count, SPN conversion method; show the reporting ECU/source address.
- DM3 (clears diagnostic data) only with explicit confirmation.
- Live parameters: engine speed, vehicle speed, coolant temperature, oil pressure, fuel rate, engine torque,
  battery potential, ambient air temperature, intake manifold pressure, exhaust gas temperature, wheel speed and
  air pressure (the last three where available).
- SAE J1939 is the reference.

## 4. Fault-code engine
For each DTC store: SPN, FMI, conversion method, occurrence count, reporting ECU/MID or source address,
parameter name, failure description, severity (informational / warning / critical / safety-critical),
affected system (engine, brakes, transmission, aftertreatment, electrical, air system, body, suspension),
diagnostic category (sensor, actuator, wiring, communication, mechanical, configuration, software, calibration),
suggested initial checks, required tools, safety warnings, related SPNs, wiring-diagram reference,
service-manual reference, user notes.

Clearly distinguish: active faults, previously active faults, communication faults, ECU-reported faults, and
application-generated diagnostic suggestions.

Never claim that a code proves a component is defective. Show what the ECU reported, what the fault means in
general, the conditions when it occurred, and what to test next.

Example: SPN 102 FMI 3, Engine intake manifold pressure, voltage above normal or shorted high, Active, Engine ECU.
Likely categories: sensor circuit, wiring, reference voltage, ECU input. Initial checks: connector corrosion/bent
pins; 5 V reference; sensor ground; signal wire short to supply; compare with a mechanical boost gauge; inspect
charge-air hoses and turbo actuator. Safety: do not replace the sensor before electrical and mechanical verification.

## 5. Live-data dashboard
Connection status, selected interface, bitrate, battery voltage, engine speed, vehicle speed, coolant temp,
oil pressure, fuel pressure, boost pressure, EGR status, DPF/aftertreatment status (where available), active fault
count, warning-lamp status, timestamped data table, real-time graphs for selected parameters, CSV/JSON export,
session recording and playback.

Show units, valid ranges, missing values, stale values and signal quality. A value not received within a
configurable period is marked "stale" instead of being shown as current.

## 6. Diagnostic workflow
Per vehicle session, enter: VIN, make, model, year, engine, gearbox, brake system, customer complaint, warning lamps,
driving conditions, fault frequency, environmental conditions.

Guided steps: pre-scan → battery-voltage check → full-system scan → active fault review → historical fault review →
live-data capture → fault prioritization → test-plan creation → measurement recording → repair confirmation →
post-repair scan → road-test validation → PDF report.

Prevent clearing fault memory before the original scan is saved.

## 7. Vehicle profiles
JSON/YAML profiles, editable without changing code. Start with Renault Premium Lander, MAN TGA, MAN TGS, Volvo FH.
Each has: brand, model family, supported years, engine families, gearbox families, ECU list, diagnostic connector
location, CAN topology, known communication modules, common live parameters, common fault-code references,
safety notes, links/references to official documentation.

Renault Premium Lander detailed example: DXi 11 or DXi 13 (selectable by VIN/configuration); engine ECU, gearbox ECU,
EBS/ABS ECU, vehicle electronic control unit, air-production management, suspension ECU, instrument cluster,
retarder ECU, aftertreatment ECU where applicable; connector location; CAN details; typical low-power,
no-start and air-pressure diagnostic workflows.

## 8. Circuit Test Assistant
For a selected sensor/actuator: circuit type, number of wires, expected reference voltage, ground type, signal type,
resistance range, expected live-data behavior, connector pinout field, wiring-diagram reference, step-by-step
procedure, measurement fields, pass/fail interpretation, automatic fault summary.

Templates: 3-wire analog pressure sensor, 2-wire temperature sensor, wheel-speed sensor, solenoid valve, relay,
PWM actuator, CAN node, battery and ground circuit.

Example (boost-pressure sensor): confirm ignition state; battery voltage; locate connector; identify reference,
ground and signal wires; 5 V reference; ground voltage drop; signal voltage; compare with mechanical gauge;
check signal wire for short to supply/ground; record measurements; generate a conclusion.

## 9. Air-system and brake assistant
Air-pressure buildup timer, compressor loading/unloading observation, air-dryer purge observation, reservoir pressure
tracking, leak-down test timer, brake-chamber stroke record, slack-adjuster measurement record, wheel-speed sensor
test, EBS fault review, safety checklist before working under the vehicle.

Warning shown: "Air suspension and spring brakes can move or apply unexpectedly. Never work under a vehicle supported
only by air suspension. Follow the manufacturer's safety procedure."

## 10. Reports
PDF: workshop and technician name, VIN, make/model/year/engine/gearbox, date/time, interface type, connection status,
battery voltage, full fault table with active/inactive separation, live-data snapshot, graphs, measurements,
notes, recommended next steps, parts replaced, repairs performed, post-repair verification, signature fields.
Stored locally, searchable by VIN, date, technician, fault code and complaint.

## 11. Security and safety
No ECU flashing by default; no password bypass; no immobilizer bypass; no unauthorized security-access
implementation; no automatic DTC clearing; no automatic writing to ECUs.
Every write action needs explicit confirmation, a clear warning, a saved backup/log, and a stable-power check where
applicable. Log every connection, scan, command and user action locally with timestamps.
Training/Simulation mode uses simulated ECUs and cannot affect a real vehicle.

## 12. Simulation mode
Simulates: engine ECU, gearbox ECU, EBS/ABS ECU, body controller, air-pressure ECU, CAN traffic, DM1/DM2,
fault injection, sensor-value changes, communication failures, low voltage, open circuits, short to ground,
short to battery, stale CAN messages. Lets the user practise without a real truck.

## 13. User interface
Tabs: Dashboard, Connect, Vehicle profile, Fault codes, Live data, Graphs, Circuit assistant, Air/brake assistant,
Test plan, Reports, Settings, Learning mode. Dark and light themes; large buttons for workshop use;
English and French language files from the beginning.

## 14. Database schema
Tables: vehicles, diagnostic sessions, ECUs, fault codes, SPN definitions, FMI definitions, live parameters,
live-data samples, CAN logs, measurements, test plans, repairs, reports, vehicle profiles, user notes, audit logs.
Indexes on VIN, timestamp, SPN, FMI, ECU, session ID.

## 15. Deliverables
Project structure, all source files, requirements.txt, migration scripts, example vehicle profiles,
example DBC/J1939 configuration, simulation mode, unit tests, integration tests with simulated CAN, README with
installation, developer docs, user manual, safety and legal-use docs, roadmap for future OEM-specific functions.

## 16. Development order (owner's proposal, to be discussed)
1. Project skeleton, database, configuration, GUI shell
2. CAN interface abstraction and simulation mode
3. J1939 parser, ECU discovery, DM1/DM2 decoding
4. Fault-code database and interpretation engine
5. Live-data dashboard and recording
6. Renault Premium Lander profile
7. Circuit Test Assistant
8. Air/brake assistant
9. PDF reports
10. MAN TGA/TGS and Volvo FH profile structure
11. Testing, documentation, packaging

## 17. Definition of done (version 1)
The user can: start the app; choose simulation or a real CAN interface; connect at the selected bitrate; discover
J1939 ECUs; read active and historical DTCs; see SPN, FMI, occurrence count, reporting ECU and description; view live
parameters and graphs; record and export a session; create a test plan; enter electrical and pneumatic measurements;
generate a PDF report; use Renault Premium Lander as a working example profile; practise safely in simulation mode.

Priorities: correctness, safety, clear diagnostics, clean architecture, offline use. Do not invent OEM-specific fault
meanings without a clear source-reference field. Mark uncertain interpretations "requires OEM verification".
