# Real-truck test checklist (stage 07)

Fill one table per truck. Keep the vehicle parked, parking brake applied, wheels chocked. The app only listens
(D9): rows that need **read requests** cannot be done yet and are marked "later".

**Before you start:** driver installed (`docs/hardware-setup.md`), adapter visible in the wizard, cable mapping
checked against your cable's documentation.

---

## Truck: ______________________ (brand, model, year)   Date: ____________   Technician: ____________

| # | Check | How | Result / notes |
|---|---|---|---|
| 1 | **Diagnostic connector found on the truck** | Look for the socket (often under the dash / near the driver's knee / in the fuse box — verify with OEM documentation). Tick one and take a photo. | ☐ 9-pin Deutsch Type 1 (black) ☐ 9-pin Deutsch Type 2 (green) ☐ 16-pin OBD-style ☐ OEM-specific · Location: ______ · Photo: ______ |
| 2 | Adapter cable used | Name of the cable mapping in the app; label on the cable | |
| 3 | Adapter / interface | e.g. PEAK PCAN-USB · PCAN_USBBUS1 | |
| 4 | Wizard result | Run "Connect to Truck…"; checklist ticked; connection tests | ☐ active ☐ silent ☐ error-prone ☐ overloaded |
| 5 | Bitrate | Typed or auto-detected (PCAN: auto-detect allowed) | ☐ 250 k ☐ 500 k ☐ other: ____ |
| 6 | Connector test — CAN presence (10 s) | Connector test → Start | frames: ____ · frames/s: ____ · IDs: ____ · source addresses: ____ |
| 7 | Battery voltage | Multimeter at the batteries (PCAN-USB does not measure it) | ______ V |
| 8 | ECUs found (passive) | Bus & ECUs list | addresses: ______________________ |
| 9 | ECU identification | needs read requests | later (read requests not enabled) |
| 10 | DM1 active faults | Fault codes tab; compare with the truck's display | count: ____ · matches truck: ☐ yes ☐ no |
| 11 | DM2 previously active faults | needs read requests unless the truck broadcasts DM2 | later / shown if broadcast: ____ |
| 12 | Live values vs gauges | Dashboard vs truck instruments: engine speed, coolant, oil pressure, battery, vehicle speed, air pressure | ______________________ |
| 13 | Disconnect / reconnect | Unplug the USB for 5 s, plug it back | ☐ reconnects by itself ☐ needs reconnect |
| 14 | Ignition off / on | Turn the ignition off 10 s, then on | ☐ "no traffic" warning shown, then recovers |
| 15 | 30-minute recording | Live data → Record (all signals) for 30 min, then export CSV | file: ______ · opens in Excel: ☐ |
| 16 | Raw log saved | The raw CAN log is recorded alongside; note its file name | ______ |
| 17 | Capture for developer | Connection & Connector → "Capture for developer…" if anything looked wrong | file: ______ |

**Problems seen / anything that looked wrong:**

______________________________________________________________________________

---

Copy the table above for each further truck (ideally one Renault Premium Lander and one MAN or Volvo).
Do not commit capture bundles or CAN logs that contain a customer's VIN unless it is anonymised.
