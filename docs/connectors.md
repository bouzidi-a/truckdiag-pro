# Diagnostic connectors and adapter cables

TruckDiag Pro treats the physical connection as six separate layers:

1. truck diagnostic connector;
2. adapter cable;
3. diagnostic interface;
4. raw CAN frames;
5. J1939 messages;
6. application features such as ECU discovery and fault display.

The connector is the socket on the vehicle. It is not J1939 itself, and the same physical connector can carry
more than one network or protocol. An adapter cable is also not universal: two interfaces with DB9 sockets may
use different DB9 pin assignments. Always check the cable and interface documentation before connecting.

## Supported connector definitions

### SAE J1939 9-pin Deutsch Type 1

The Type 1 definition is shown as a black 9-pin Deutsch-style connector with a typical primary J1939 bitrate of
250 kbit/s. The actual connector colour, vehicle wiring and supported bitrate must still be checked on the truck.

### SAE J1939 9-pin Deutsch Type 2

The Type 2 definition is shown as green and commonly supports a 500 kbit/s primary network. Whether a Type 1
cable or interface can mate with and operate on a Type 2 vehicle depends on the actual keyed parts, vehicle and
interface. TruckDiag Pro therefore does not promise compatibility merely from colour or appearance.

Both definitions use SAE J1939-13 as a reference. This project records only a small, independently written
summary and does not reproduce the standard.

| Pin | Recorded function | Channel | Safety/verification |
|---|---|---|---|
| A | Battery negative / ground | — | Confirm with the interface documentation |
| B | Battery positive, normally unswitched | — | May be 24 V; powering the interface is disabled by default |
| C | Primary J1939 CAN High | CAN1 | Check the moulded connector letter |
| D | Primary J1939 CAN Low | CAN1 | Check the moulded connector letter |
| E | CAN shield/drain | CAN1 | Follow the interface documentation |
| F | J1708 positive / secondary protocol | — | Not used by the J1939 connection test |
| G | J1708 negative / secondary protocol | — | Not used by the J1939 connection test |
| H | OEM-defined; possible secondary CAN High | CAN2 | Verify with the OEM wiring diagram |
| J | OEM-defined; possible secondary CAN Low | CAN2 | Verify with the OEM wiring diagram |

There is no pin I in the nine-position lettering sequence.

## 16-pin and OEM-specific truck connectors

European Renault, MAN and Volvo trucks may use a 16-pin OBD-style socket or another OEM-specific connector.
The physical resemblance to a passenger-car OBD socket does not establish its voltage, protocol or CAN pinout.
Stage 03 includes these connector choices only as **not supported yet** placeholders. Their pins, channel,
bitrate and location must be verified with the correct OEM wiring diagram. The real-truck survey in Stage 07
records what is actually found on each vehicle.

## Default adapter-cable preset

The shipped preset records the owner-approved example mapping below. It describes DB9 pin numbers on the
interface side to letters on the vehicle connector side:

| DB9 interface pin | Deutsch vehicle pin | Signal |
|---|---|---|
| 2 | D | CAN Low |
| 3 | A | Ground |
| 7 | C | CAN High |
| 9 | B | Possible interface power input |

This is a starting preset, not a claim that every DB9 interface uses this layout. Check the interface manual.
TruckDiag Pro keeps `supplies_interface_power` off by default. Do not power an interface from pin B unless its
manufacturer explicitly permits the truck's voltage, including 24 V systems.

## Safe connection procedure

1. Secure the vehicle, apply the parking brake and follow workshop safety procedures.
2. Inspect the socket and cable for corrosion, moisture, damage and bent pins.
3. Identify pins by the letters moulded on the connector face; the app diagram is schematic and not to scale.
4. Confirm the cable's CAN High, CAN Low and ground mapping against its documentation.
5. Leave interface termination off unless the interface and vehicle procedure specifically require it; the
   vehicle network is normally already terminated.
6. Connect in listen-only mode and run the passive connection tests.
7. If the interface reports an electrical fault, unplug it from the truck first, then disconnect USB. Check the
   cable and pins before reconnecting.

The voltage displayed by a capable interface is only a convenience measurement between the connector supply
pins. It does not replace a multimeter measurement at the batteries.

## What the passive tests mean

- **Active:** valid traffic was received without an excessive error rate.
- **Silent:** no valid frames or error frames were received. Check ignition, connector, channel, cable, pins and
  bitrate.
- **Error-prone:** the interface saw error frames or an error-passive/bus-off state. A wrong bitrate or crossed
  CAN High/Low pair is possible; disconnect if an electrical fault is reported.
- **Overloaded:** traffic was valid but the estimated bus load exceeded the configured warning threshold.

Bitrate auto-detection only runs when the interface can enforce hardware listen-only mode. It listens at each
candidate bitrate and never transmits a request or any other CAN frame.
