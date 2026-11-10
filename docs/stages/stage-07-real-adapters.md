# Stage 07 — Real CAN adapters on Windows + truck test checklist

Branch: `stage/07-real-adapters` · Depends on: stage 06 (may be moved right after stage 02 if the owner wants
an earlier real-truck test) · Read first: `CLAUDE.md`, spec §2, §11.

## Open decisions
- **Resolved 2026-11-03 — D11:** PEAK **PCAN-USB** first, tested on a real truck in the workshop. Kvaser, Vector,
  CANable (slcan, candleLight/gs_usb) and SocketCAN are implemented best-effort and tested when hardware exists.
- **Resolved 2026-11-03 — D9:** stay **listen-only**: hardware listen-only mode where the adapter has one (PCAN,
  Kvaser, Vector); the transmit guard blocks everything in any case. **No read requests** in this stage: DM2 and
  ECU identification appear only if the truck broadcasts them. The checklist rows that need read requests are
  marked "later (read requests not enabled)".
- **Resolved 2026-11-10 — real-truck test moved to the end:** the owner has no truck and no adapter / cable yet.
  Stage 07 is approved on the simulator and the mocked-driver tests; the real-truck checklist
  (`docs/hardware-test-checklist.md`) becomes the **final acceptance step of stage 13**.
- **Resolved 2026-11-10 — stricter rule:** on a real vehicle only adapters with **hardware listen-only** (PCAN,
  Kvaser, Vector) may be used; CANable (slcan / candleLight) and SocketCAN are refused (two independent
  protections, never one).

## Goal
Connect the app to a real truck through real adapters on Windows 11, safely, and prove that stages 01–06 work on
real J1939 traffic. This stage is mostly integration + a manual test checklist.

## Scope in
- Adapter implementations behind the stage-01 `HardwareInterface` interface, using python-can backends:
  `pcan` (PCAN-Basic), `kvaser` (CANlib), `vector` (XL Driver Library), `slcan` (CANable serial firmware),
  `gs_usb` (candleLight firmware, needs WinUSB via Zadig + libusb), `socketcan` (Linux only).
- **Detection**: list connected devices per backend where the driver allows (`python-can` `detect_available_configs`);
  clear messages when a driver/DLL is missing (with a link to the vendor's download page in docs, not
  automatic download), 32/64-bit mismatch detection.
- Hardware listen-only mode where supported (PCAN, Kvaser, Vector, gs_usb); for adapters without it, the
  transmit guard still blocks, and the UI warns "adapter cannot enforce listen-only in hardware".
- Real bus status: error counters, error-passive / bus-off, reconnection after cable unplug / ignition off.
- Implement the stage-03 interface capabilities for each real backend where the hardware/driver offers them:
  channel selection (CAN1/CAN2 on multi-channel interfaces), termination on/off (default off), voltage
  measurement (`read_voltage()`), electrical-fault reporting → stage-03 disconnect guidance. Capabilities the
  device lacks are reported as "not supported", never faked.
- The stage-03 wizard and Connector Test screen now list real interfaces; passive bitrate auto-detect enabled
  only for interfaces with hardware listen-only mode.
- Driver/setup guide: `docs/hardware-setup.md` (Windows: PCAN-Basic driver, Kvaser drivers, Vector driver,
  CANable firmware choice and Zadig steps; adapter cable and connector notes linking to `docs/connectors.md`;
  24 V safety).
- **Manual test checklist** `docs/hardware-test-checklist.md` with a results table the owner fills per
  truck: **diagnostic connector actually found on the truck (9-pin Deutsch Type 1/Type 2, 16-pin OBD-style,
  OEM-specific — photo + location; this answers D17)**, adapter cable used, wizard result, connector-test
  results (CAN presence, voltage if supported), bitrate, ECUs found (passive), ECUs + identification (read
  requests), DM1, DM2, live values vs dashboard gauges, disconnect/reconnect, ignition off/on, 30-minute
  recording, raw log saved.
- Fix any decoding issue found on real data (with a new unit test built from the recorded frames).
- A "capture for developer" button: saves raw log + app log + ECU list to a zip for offline analysis.

## Scope out
- New protocols (UDS, KWP, J1587). Writes to real ECUs beyond what stage 04 already allows (DM3 path unchanged).
- Packaging drivers into the installer (stage 13 decides; drivers usually must be installed separately).

## Files / modules to create
`app/communication/adapters/{pcan,kvaser,vector,slcan,gs_usb,socketcan}.py`, `app/communication/detect.py`,
`app/services/capture_bundle.py`, `docs/hardware-setup.md`, `docs/hardware-test-checklist.md`, tests.

## Data / DB changes
None required (connection profiles already exist from stage 03). Add real interface identifiers (serial
number, driver version) to `connection_profiles` via migration if needed.

## Safety constraints
- Every real connection starts in LISTEN-ONLY and goes through the stage-03 pre-connection checklist; the first
  connection to a real adapter also shows a one-time safety notice (do not leave cables in walkways, unplug from
  the truck before the USB side on any electrical fault).
- Never power an interface from Deutsch pin B unless the interface documentation permits 24 V (D20).
- No transmit without the guard; recorded real-truck data used in tests must not contain the customer's VIN
  unless anonymised.
- Disconnect cleanly on app exit.

## Tests required
- Unit tests with mocked python-can backends: detection, missing-driver error, bus-off handling, reconnection.
- Regression tests from real captured frames (anonymised) once the owner provides captures.
- Manual checklist completed on at least one real truck (owner) — required for approval.

## Definition of done
App connects to the owner's adapter on a real truck, lists ECUs, reads DM1 (and DM2 with read requests),
shows live values matching the truck's gauges, survives disconnect/reconnect. Checklist filled and committed.
Tests green; CHANGELOG; status updated.

## Owner checks before approving
1. Install the driver following `docs/hardware-setup.md` — were the steps clear?
2. Run the checklist on at least one truck (ideally Renault Premium Lander + one MAN or Volvo); record which
   diagnostic connector each truck really has and which cable you used.
3. Compare 3–5 live values with the truck's dashboard.
4. Send the capture bundle if anything looks wrong.
