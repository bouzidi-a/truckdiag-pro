# Diagnostic Connector and Data-Link Layer — owner's request (2026-10-20)

This is the owner's request as given, added after the first stage plan was written. It is the source for
`docs/stages/stage-03-diagnostic-connector.md` and for connector-related additions in other stages
(see `docs/review-notes.md` §4 for how it was folded into the plan).

---

Add a detailed "Diagnostic Connector and Data-Link Layer" module to TruckDiag Pro.

## Goal

Teach the application how to identify, configure, and communicate through the physical diagnostic connector
between a heavy truck and the diagnostic PC. The first supported connector must be the SAE J1939 9-pin Deutsch
diagnostic connector, commonly called the "9-pin Deutsch" or "J1939 diagnostic port."

The application must clearly explain to the user that this connector is the physical access point to the
truck's CAN/J1939 network. It is not the diagnostic protocol itself; it is the socket through which CAN frames
enter and leave the vehicle.

## 1. Connector model

Create a data model called DiagnosticConnector with: connector_id, connector_name, connector_standard,
manufacturer_style, gender, number_of_pins, connector_color, supported_bus_speeds, supported_protocols,
pin_map, vehicle_profiles, safety_notes, documentation_reference.

Preload these connector definitions:

### SAE J1939 9-pin Deutsch Type 1
- Name: J1939 9-pin Deutsch Type 1
- Color: usually black
- Typical primary J1939 speed: 250 kbit/s
- Standard: SAE J1939-13
- Pins: 9

### SAE J1939 9-pin Deutsch Type 2
- Name: J1939 9-pin Deutsch Type 2
- Color: usually green
- Typical primary J1939 speed: 500 kbit/s
- Standard: SAE J1939-13
- Pins: 9
- Backward compatible with Type 1 where the vehicle and interface support it

## 2. Pin mapping

Use this standard J1939 9-pin Deutsch mapping:

| Pin | Name | Function |
|---|---|---|
| A | Battery negative | Vehicle ground / battery minus |
| B | Battery positive | Unswitched battery positive supply |
| C | CAN High | Primary J1939 CAN High |
| D | CAN Low | Primary J1939 CAN Low |
| E | CAN Shield | CAN shield or drain wire |
| F | J1708+ / protocol high | Legacy SAE J1708 positive or secondary protocol line |
| G | J1708- / protocol low | Legacy SAE J1708 negative or secondary protocol line |
| H | OEM-defined CAN High | OEM-specific secondary CAN High |
| J | OEM-defined CAN Low | OEM-specific secondary CAN Low |

Important implementation rules:
- Treat pins C and D as the primary J1939 CAN bus.
- Treat pins H and J as OEM-defined and potentially used for a second CAN channel.
- Do not assume that H/J are always connected or configured the same way on every truck.
- Do not use pin A or B to power the diagnostic interface unless the interface documentation explicitly permits it.
- Clearly label pins A and B as vehicle battery power/ground, not as generic USB power.
- Show a warning that incorrect wiring, reversed CAN High/CAN Low, or connecting to an unknown OEM-defined pin can
  damage the interface or vehicle module.

## 3. Data-flow architecture

Implement the diagnostic data path as separate layers:

1. Physical connector layer — represents the truck-side 9-pin Deutsch connector; stores pin functions and
   connector type.
2. Adapter-cable layer — maps the 9-pin Deutsch connector to the diagnostic interface connector. Common mapping
   for a DB9 diagnostic interface: DB9 pin 2 → J1939 CAN Low → Deutsch pin D; DB9 pin 3 → J1939 Ground →
   Deutsch pin A; DB9 pin 7 → J1939 CAN High → Deutsch pin C; DB9 pin 9 → J1939 Battery positive → Deutsch pin B.
   Make this mapping configurable because different interfaces use different DB9 pinouts.
3. Hardware-interface layer — represents the USB, Bluetooth, Wi-Fi, PCAN, Kvaser, Vector, CANable, or other
   diagnostic adapter. Converts electrical CAN signals into digital CAN frames for the PC. Must support
   configurable bitrate, CAN channel, termination behavior, error reporting, and bus status.
4. CAN frame layer — receives raw CAN frames; handles 11-bit and 29-bit identifiers; timestamps every frame;
   stores raw frames in a log.
5. J1939 protocol layer — parses CAN frames into J1939 fields (priority, PGN, source address, destination
   address, data payload); handles multi-packet messages using the J1939 Transport Protocol where required;
   decodes DM1 active DTCs, DM2 previously active DTCs, and other supported diagnostic messages.
6. Application layer — converts decoded J1939 data into user-facing values; displays live parameters, graphs,
   fault codes, ECU list, and diagnostic reports.

## 4. Connection wizard

Create a "Connect to Truck" wizard with these steps:
1. Select connector type: J1939 9-pin Deutsch Type 1; J1939 9-pin Deutsch Type 2; OBD-II Type B / J1962 where
   supported later; OEM-specific connector.
2. Select diagnostic interface: Simulation mode; SocketCAN; PCAN; Kvaser; Vector; Generic CANable/USB-CAN;
   Custom adapter.
3. Select CAN channel: CAN1 / primary J1939; CAN2 / OEM-defined channel; Custom channel.
4. Select bitrate: 125 kbit/s; 250 kbit/s; 500 kbit/s; 1 Mbit/s; Auto-detect where safely supported.
5. Show a pre-connection checklist: parking brake applied; vehicle safely secured; ignition state selected;
   battery voltage checked; correct adapter cable selected; correct connector selected; no visible damage,
   corrosion, water, or bent pins.
6. Perform connection tests: check interface presence; check CAN bus status; detect CAN traffic; detect J1939
   address-claimed messages; list discovered ECUs; detect DM1 messages; report whether the bus appears silent,
   active, overloaded, or error-prone.
7. Save the connection profile for reuse.

## 5. Connector diagnostics

Add a "Connector Test" screen that helps the technician verify the physical connection.

Display: selected connector type; selected adapter cable; interface status; CAN bitrate; bus status; frame
counter; error-frame counter; bus-off status; last received CAN frame; detected J1939 source addresses; detected
ECU names where available; active DTC count; battery voltage measured by the interface, if supported.

Include guided tests:

### CAN presence test
1. Connect the adapter.
2. Turn the ignition to the position required by the manufacturer.
3. Start passive listening.
4. Count received CAN frames for 10 seconds.
5. If frames are received, display: total frames; frames per second; number of unique CAN IDs; number of unique
   J1939 source addresses.
6. If no frames are received, guide the user through: wrong connector; wrong CAN channel; wrong bitrate; ignition
   off; damaged cable; bad connector pins; CAN bus fault; interface not compatible.

### CAN High/Low verification
Warn the user: "Do not swap CAN High and CAN Low. Reversed CAN lines can prevent communication or damage
unsupported hardware."

Provide a safe test sequence:
1. Confirm the adapter is disconnected from the truck.
2. Confirm the correct cable pinout.
3. Confirm Deutsch pin C goes to the interface CAN High input.
4. Confirm Deutsch pin D goes to the interface CAN Low input.
5. Confirm shield and ground handling according to the interface documentation.
6. Reconnect and perform passive listening only.

### Battery-voltage check
If the interface supports voltage measurement:
- Read voltage from pin A to pin B.
- Display the value.
- Warn if voltage is below the expected 24 V heavy-truck range.
- Warn if voltage is unstable.
- Do not use this measurement as a substitute for a direct multimeter measurement at the batteries.

## 6. Vehicle-profile integration

Add connector information to every vehicle profile. For Renault Premium Lander, MAN TGA/TGS, and Volvo FH
profiles, include: expected diagnostic connector type; connector location; primary J1939 CAN channel; possible
secondary CAN channels; typical bitrate; ECU list; adapter-cable requirements; ignition requirements; safety
notes; known OEM-specific differences.

Make it clear that the exact connector location, CAN topology, and OEM-specific pins must be verified with the
correct vehicle wiring diagram and official service documentation.

## 7. Safety rules

Implement these non-negotiable rules:
- The application must default to passive listening.
- No CAN transmission unless the user explicitly enables it.
- No DTC clearing without explicit confirmation and a saved original scan.
- No ECU programming, flashing, calibration, security access, or immobilizer functions in the first version.
- No automatic writes to unknown CAN IDs.
- Log every connection, bitrate change, CAN frame transmission, and user confirmation.
- Show a warning before any write operation.
- If the CAN bus enters error-passive or bus-off state, stop transmissions and notify the user.
- If the interface reports an electrical fault, disconnect guidance must be shown.

## 8. UI requirements

Create a "Connection & Connector" page showing:
- A visual diagram of: Truck ECUs → CAN bus → 9-pin Deutsch connector → adapter cable → diagnostic interface →
  PC application.
- Connector type selector; pinout diagram; adapter-cable mapping; CAN channel selector; bitrate selector; live bus
  statistics; detected ECUs; active fault count; connection log; save/load connection profile buttons.

Use simple language for the technician:
- "The 9-pin Deutsch connector is the truck's diagnostic socket."
- "Pins C and D carry the main J1939 CAN data."
- "The diagnostic interface converts the truck's CAN signals into data your PC can read."
- "The application decodes J1939 messages into fault codes and live values."

## 9. Deliverables

1. DiagnosticConnector data model.
2. AdapterCable data model.
3. HardwareInterface abstract class.
4. CAN frame listener service.
5. J1939 parser service.
6. Connection wizard UI.
7. Connector-test UI.
8. Simulation mode with simulated 9-pin Deutsch connection.
9. Unit tests for pin mapping, CAN parsing, J1939 decoding, and connection-state handling.
10. Documentation explaining Type 1 versus Type 2 connectors.
11. A clear warning system for unsafe or incorrect connections.

Do not invent OEM-specific connector behavior. Mark all OEM-specific pins, CAN channels, and connector locations
as "verify with OEM wiring diagram."

---

Short version given by the owner in the same message:

> Add a J1939 diagnostic-connector module. The main physical connector is the SAE J1939 9-pin Deutsch diagnostic
> connector, with Type 1 (black, typically 250 kbit/s) and Type 2 (green, typically 500 kbit/s). Model its
> pinout: A = battery negative, B = battery positive, C = CAN High, D = CAN Low, E = CAN shield, F/G = J1708 or
> secondary protocol, H/J = OEM-defined CAN. The truck ECUs send J1939 messages over CAN; the 9-pin connector
> exposes that bus; the adapter cable connects it to a diagnostic interface; the interface converts CAN
> electrical signals into digital frames for the PC; and TruckDiag Pro decodes the frames into J1939 PGNs, ECU
> data, DM1/DM2 fault codes, live parameters, graphs, and reports. Build a connection wizard, connector-test
> screen, configurable adapter-cable mapping, passive-listening default, CAN bitrate selection, ECU discovery,
> and strong safety warnings. Do not implement ECU flashing, security bypass, immobilizer functions, or
> automatic DTC clearing.
