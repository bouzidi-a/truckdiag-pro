# Stage 03 — Diagnostic connector, adapter cable, connection wizard, connector test

Branch: `stage/03-diagnostic-connector` · Depends on: stage 02 · Read first: `CLAUDE.md`,
`docs/01-connector-module-request.md` (the owner's full request — the source for this stage),
spec §2, §11, §13.

## Resolved decisions

The owner accepted the defaults for D17–D20 on 2026-10-26.

- **D17 Which connectors the first version supports fully.** The owner asked for the SAE J1939 9-pin Deutsch
  (Type 1 / Type 2) first. That connector is mainly a North American standard; European trucks such as Renault
  Premium Lander, MAN TGA/TGS and Volvo FH commonly have a 16-pin OBD-style diagnostic socket instead (some older
  ones have OEM-specific round connectors). Accepted decision: **9-pin Deutsch Type 1 and Type 2 fully
  modelled; "16-pin OBD (J1962 / ISO 15031-3 Type B, 24 V)" and "OEM-specific connector" appear in the selector
  as definitions with every pin marked "verify with OEM wiring diagram"** — no pin is used by the app from such a
  definition until the owner supplies a sourced pinout.
- **D18 Default adapter-cable preset.** Accepted decision: "Deutsch 9-pin → DB9 (common)" = DB9 2 → D (CAN Low),
  DB9 3 → A (ground), DB9 7 → C (CAN High), DB9 9 → B (battery +), labelled "common — check your cable's
  documentation". Users can create their own cable mappings.
- **D19 Battery-voltage thresholds** for the interface-measured voltage (24 V trucks). Defaults (configurable,
  accepted and labelled `requires_oem_verification`): warn below 24.0 V with engine off, critical below 22.0 V, warn above
  30.0 V, "unstable" if the value moves more than 1.0 V within 10 s.
- **D20 Powering the interface from the truck.** Accepted decision: a cable mapping's "supplies interface power from pin B"
  flag is **off**; turning it on requires the interface definition to say it accepts 24 V on that pin.

## Goal
Teach the app — and the technician — how the truck is physically reached: which connector, which pins, which
adapter cable, which interface, which CAN channel and bitrate. Provide a "Connect to Truck" wizard, a
"Connection & Connector" page and a "Connector Test" screen that verify the physical link using **passive
listening only**, with clear warnings for unsafe or incorrect connections. Works fully in simulation; real
interfaces plug in during stage 07.

## The six layers (architecture this stage makes explicit)
1. **Physical connector** — `DiagnosticConnector` (this stage).
2. **Adapter cable** — `AdapterCable` mapping connector pins to interface pins (this stage).
3. **Hardware interface** — `HardwareInterface` abstract class (created in stage 01; this stage adds channel,
   termination and voltage-measurement capabilities to it).
4. **CAN frame** — `CanFrameListener` service (stage 01).
5. **J1939 protocol** — `J1939Parser` service (stage 02).
6. **Application** — UI, fault codes, live data, reports (stages 04+).
Each layer only talks to the one next to it. The Connection page shows this chain as a diagram.

## Scope in
- **`DiagnosticConnector` model** (Pydantic for definitions + DB table): `connector_id`, `connector_name`,
  `connector_standard`, `manufacturer_style`, `gender`, `number_of_pins`, `connector_color`,
  `supported_bus_speeds`, `supported_protocols`, `pin_map` (list of pins: letter/number, name, function, signal
  class — `battery_negative` / `battery_positive` / `can_high` / `can_low` / `shield` / `j1708_pos` /
  `j1708_neg` / `oem_defined` / `unused` — channel (CAN1/CAN2/none), `verification`), `vehicle_profiles`,
  `safety_notes`, `documentation_reference`, `source`, `verification`.
- **Seed definitions** (`databases/seed/connectors.yaml`):
  - *J1939 9-pin Deutsch Type 1* — SAE J1939-13, 9 pins, usually black, typical primary speed 250 kbit/s.
  - *J1939 9-pin Deutsch Type 2* — SAE J1939-13, 9 pins, usually green, typical primary speed 500 kbit/s;
    compatibility with Type 1 described as "where the vehicle and interface support it" (write the exact
    mating rule only with a source; otherwise `requires_oem_verification`).
  - Pin map for both: A battery negative · B battery positive (unswitched) · C CAN High (primary J1939, CAN1) ·
    D CAN Low (primary J1939, CAN1) · E CAN shield/drain · F J1708+ / secondary protocol high · G J1708− /
    secondary protocol low · H OEM-defined CAN High (possible CAN2) · J OEM-defined CAN Low (possible CAN2).
    H/J always `verify with OEM wiring diagram`.
  - *16-pin OBD (J1962 / ISO 15031-3 Type B, 24 V)* and *OEM-specific connector* — placeholder definitions per
    D17, every pin `verify with OEM wiring diagram`, flagged `not_supported_yet` unless the owner decides otherwise.
- **`AdapterCable` model**: `cable_id`, name, vehicle-side connector, interface-side connector (DB9, RJ45,
  OEM plug, bare wires…), list of `{vehicle_pin, interface_pin, signal_class}`, `supplies_interface_power`
  (D20), notes, source, `user_defined`. Seed preset per D18. Cable editor (create/copy/edit user cables).
- **Mapping validation** (pure functions, fully unit-tested): a cable is *valid for J1939 on CAN1* only if
  CAN High ↔ CAN High and CAN Low ↔ CAN Low on the chosen channel's pins and ground is mapped. Detect and report:
  swapped CAN H/L; CAN line mapped to a battery pin; battery positive mapped to anything other than an interface
  power input that accepts it; use of an `oem_defined` / unverified pin; missing ground; shield mapped to a signal
  pin. Each finding has severity (info / warning / danger) and a plain-language message (EN/FR).
- **`HardwareInterface` extensions** (on the stage-01 abstract class): `channels` (CAN1, CAN2, custom),
  `termination` capability + setting (default **off**, with the note "the truck's bus is already terminated; do
  not enable the interface's 120 Ω termination unless you know it is needed"), `can_measure_voltage`,
  `read_voltage()` (optional), `reports_electrical_fault`. Simulation implements all of them.
- **Simulated 9-pin Deutsch connection**: the simulated interface takes a "simulated vehicle connection" state:
  vehicle bitrate (250 k / 500 k), ignition on/off, cable mapping correct / CAN H-L swapped / open circuit,
  battery voltage (value + noise), bus fault (error frames, bus-off), CAN2 present or not. A bitrate mismatch or
  swapped lines produce no valid frames and/or error frames, as on a real bus. Stage 05 later puts these
  conditions into scenario files.
- **"Connect to Truck" wizard** (QWizard): (1) connector type; (2) interface — Simulation, SocketCAN, PCAN, Kvaser,
  Vector, Generic CANable/USB-CAN, Custom (non-simulation entries show "available after stage 07" until then;
  Bluetooth/Wi-Fi interfaces listed as "not supported in v1"); (3) adapter cable — with live mapping validation;
  (4) CAN channel — CAN1 / primary J1939, CAN2 / OEM-defined (warning: verify with OEM wiring diagram), custom;
  (5) bitrate — 125 k / 250 k / 500 k / 1 M, suggested from the connector type, plus *passive auto-detect*
  (listen-only at each bitrate in turn, interface must support listen-only mode, otherwise the option is
  disabled); (6) pre-connection checklist — parking brake applied, vehicle secured, ignition state selected,
  battery voltage checked, correct adapter cable, correct connector, no visible damage / corrosion / water / bent
  pins (all must be ticked; ticks audited); (7) connection tests, all passive — interface present, bus status,
  traffic detected, Address Claimed seen, ECUs listed, DM1 seen, verdict **silent / active / overloaded /
  error-prone**; (8) save as connection profile.
- **Connection profiles**: connector + cable + interface + channel + bitrate + notes; save / load / delete;
  "last used" quick-connect that still shows the checklist.
- **"Connection & Connector" page** (replaces the stage-01 Connect tab layout): data-path diagram (Truck ECUs →
  CAN bus → 9-pin Deutsch connector → adapter cable → diagnostic interface → PC application, the active segment
  highlighted, broken segment shown red when a test fails); connector selector; pinout diagram (schematic, labelled
  "schematic — pin positions not to scale; check the letters moulded on the connector face"); adapter-cable mapping
  table with validation badges; channel and bitrate selectors; live bus statistics; detected ECUs; active fault
  count (DM1 count from stage 02); connection log (from the audit log, filtered); save/load profile buttons;
  the four plain-language sentences from the request, in EN and FR.
- **"Connector Test" screen**: shows connector, cable, interface status, bitrate, bus status, frame counter,
  error-frame counter, bus-off status, last frame, detected source addresses, ECU names, active DTC count,
  interface-measured voltage (if supported). Guided tests:
  - *CAN presence test* — 10 s passive count → total frames, frames/s, unique CAN IDs, unique J1939 source
    addresses; if zero frames → guided checklist: wrong connector, wrong channel, wrong bitrate, ignition off,
    damaged cable, bad pins, CAN bus fault, interface not compatible (each with what to check).
  - *CAN High/Low verification* — the warning text from the request, then the 6-step sequence (adapter
    disconnected → cable pinout confirmed → pin C to interface CAN High → pin D to interface CAN Low → shield and
    ground per interface documentation → reconnect and listen passively only). Step results recorded.
  - *Battery-voltage check* — only when `can_measure_voltage`; value, warnings per D19 (low / high / unstable),
    and the fixed note "this does not replace a multimeter measurement at the batteries".
- **Warning system** (`app/services/connection_safety.py`): one place that turns validation findings, bus states
  and interface faults into UI warnings (banner + dialog for "danger"), all audited. Includes: unsafe cable
  mapping, unverified OEM pin in use, error-passive / bus-off (transmissions stopped — enforced by the stage-01
  transmit guard), interface electrical fault → "disconnect" guidance (unplug from the truck first, then USB;
  check cable and pins before reconnecting).
- **Documentation**: `docs/connectors.md` — what the diagnostic connector is (and is not: it is the socket, not the
  protocol), Type 1 vs Type 2 (colour, typical speed, compatibility as sourced), the pin table, the six layers,
  adapter cables and DB9 pinout differences, the 16-pin situation on European trucks (D17), safety warnings.
  Every statement about SAE content cites SAE J1939-13 as reference without copying its text.

## Scope out
- Real interface drivers, hardware listen-only, real voltage readings (stage 07 implements them behind the
  capabilities added here).
- Vehicle-profile connector fields (stage 09 adds them and links profiles to connector definitions).
- J1708/J1587 communication on pins F/G (not in v1 — pins are documented only).
- Any transmit beyond what stage 02 allows. The wizard never enables read requests by itself; it ends in
  LISTEN-ONLY.

## Files / modules to create
`app/communication/connectors/{model,cable,validation,simulated_connection}.py`,
`app/communication/interface.py` (extend `HardwareInterface`), `app/services/connection_profiles.py`,
`app/services/connection_safety.py`, `app/services/connector_tests.py`,
`databases/seed/connectors.yaml`, `databases/seed/adapter_cables.yaml`,
`app/gui/pages/connection_page.py`, `app/gui/wizards/connect_wizard.py`, `app/gui/pages/connector_test_page.py`,
`app/gui/widgets/{data_path_diagram,pinout_diagram,cable_mapping_table}.py`, `docs/connectors.md`,
migration, tests.

## Data / DB changes
Migration: `diagnostic_connectors` (definitions incl. pin_map JSON, source, verification),
`adapter_cables` (mapping JSON, `supplies_interface_power`, `user_defined`), `connection_profiles` (connector_id,
cable_id, interface_type, channel, bitrate, termination, notes, last_used_at), `connection_tests` (id,
session_id nullable, profile_id, test_type, started_at, result, details JSON; index session_id, started_at).
`can_logs` gains `connection_profile_id`. Seed loader idempotent and versioned.

## Safety constraints
- Default is passive listening; the wizard, the connector tests and auto-detect never transmit.
- Auto-detect bitrate only with interfaces that support hardware listen-only mode.
- Pins A/B are always shown as vehicle battery ground/positive (never "power"), and are never used to power an
  interface unless D20 conditions are met.
- No pin marked `oem_defined` or unverified is used without a "verify with OEM wiring diagram" warning the user
  must acknowledge.
- Error-passive or bus-off → transmissions stopped (guard) and user notified. Interface electrical fault →
  disconnect guidance.
- Every connection, bitrate change, channel change, checklist confirmation, test start/result and warning is
  audited.
- No OEM connector location, pin use or CAN topology is stated without a source; otherwise
  "verify with OEM wiring diagram".

## Tests required
- Connector seed validation: both 9-pin types load; 9 pins A–J (no I); H/J `oem_defined` + unverified; every
  definition has `source`/`verification`.
- Cable validation: the D18 preset is valid for CAN1; swapped H/L, CAN on battery pin, missing ground, unverified
  pin use, power from pin B without permission → the expected findings and severities.
- Simulated connection: correct cable at matching bitrate → traffic, ECUs, DM1, verdict "active"; bitrate mismatch
  → no valid frames / error frames, verdict "silent" or "error-prone" with "wrong bitrate" first in guidance;
  ignition off → "silent"; swapped lines → no communication; bus-off → transmissions blocked and user notified;
  low/unstable voltage → warnings per D19.
- CAN presence test statistics (frames, fps, unique IDs, unique SAs) with a deterministic simulator.
- Auto-detect: finds 250 k and 500 k simulated vehicles; refuses to run on an interface without listen-only.
- Wizard: cannot finish without all checklist items; ends in LISTEN-ONLY; profile save/load round trip.
- Audit entries for connection, bitrate change, checklist, tests.
- GUI smoke tests: connection page, wizard, connector test screen in EN and FR.
- 100 % line coverage of `validation.py` and `connection_safety.py`.

## Definition of done
In simulation the owner runs the wizard (9-pin Type 1, preset cable, CAN1, 250 k), passes the checklist, sees the
tests pass and the ECUs/DM1 count, saves a profile; then deliberately selects 500 k and a swapped cable and gets
the right guidance and warnings. `docs/connectors.md` written. Tests green; CHANGELOG; status updated.

## Owner checks before approving
1. Read `docs/connectors.md` — correct and understandable for your technicians? (EN and FR UI texts.)
2. Run the wizard in simulation, then provoke: wrong bitrate, swapped CAN lines, ignition off, low voltage.
   Is the guidance what you would tell an apprentice?
3. Check the cable preset against the cable you actually use (photo of its pinout label or documentation).
4. Confirm the accepted D17–D20 defaults are implemented as intended: 9-pin support with verified placeholders,
   the documented cable preset, configurable voltage thresholds and 24 V interface power off by default.
