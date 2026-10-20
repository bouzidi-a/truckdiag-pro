# Stage 06 — Real CAN adapters on Windows + truck test checklist

Branch: `stage/06-real-adapters` · Depends on: stage 05 (may be moved right after stage 02 if the owner wants
an earlier real-truck test) · Read first: `CLAUDE.md`, spec §2, §11.

## Open decisions
- D11 Which adapter(s) the owner has or will buy, and whether testing happens on trucks, a 24 V bench, or both.
  Default: **PCAN-USB** and **CANable** (slcan and gs_usb/candleLight) first-class; Kvaser and Vector
  best-effort (implemented, tested only if hardware is available); SocketCAN implemented for later Linux.
- D9 Listen-only on real hardware — default: use the adapter's hardware listen-only mode when it has one.

## Goal
Connect the app to a real truck through real adapters on Windows 11, safely, and prove that stages 01–05 work on
real J1939 traffic. This stage is mostly integration + a manual test checklist.

## Scope in
- Adapter implementations behind the stage-01 `CanAdapter` interface, using python-can backends:
  `pcan` (PCAN-Basic), `kvaser` (CANlib), `vector` (XL Driver Library), `slcan` (CANable serial firmware),
  `gs_usb` (candleLight firmware, needs WinUSB via Zadig + libusb), `socketcan` (Linux only).
- **Detection**: list connected devices per backend where the driver allows (`python-can` `detect_available_configs`);
  clear messages when a driver/DLL is missing (with a link to the vendor's download page in docs, not
  automatic download), 32/64-bit mismatch detection.
- Hardware listen-only mode where supported (PCAN, Kvaser, Vector, gs_usb); for adapters without it, the
  transmit guard still blocks, and the UI warns "adapter cannot enforce listen-only in hardware".
- Real bus status: error counters, error-passive / bus-off, reconnection after cable unplug / ignition off.
- Bitrate check: if no valid frames at the chosen bitrate within N s, suggest trying 250 k / 500 k (J1939 is
  usually 250 k; some newer trucks 500 k). Optional passive auto-baud **only** in listen-only mode.
- Driver/setup guide: `docs/hardware-setup.md` (Windows: PCAN-Basic driver, Kvaser drivers, Vector driver,
  CANable firmware choice and Zadig steps; cable/connector notes; 24 V safety).
- **Manual test checklist** `docs/hardware-test-checklist.md` with a results table the owner fills per
  truck: connect, bitrate, ECUs found (passive), ECUs + identification (read requests), DM1, DM2, live values
  vs dashboard gauges, disconnect/reconnect, ignition off/on, 30-minute recording, raw log saved.
- Fix any decoding issue found on real data (with a new unit test built from the recorded frames).
- A "capture for developer" button: saves raw log + app log + ECU list to a zip for offline analysis.

## Scope out
- New protocols (UDS, KWP, J1587). Writes to real ECUs beyond what stage 03 already allows (DM3 path unchanged).
- Packaging drivers into the installer (stage 12 decides; drivers usually must be installed separately).

## Files / modules to create
`app/communication/adapters/{pcan,kvaser,vector,slcan,gs_usb,socketcan}.py`, `app/communication/detect.py`,
`app/services/capture_bundle.py`, `docs/hardware-setup.md`, `docs/hardware-test-checklist.md`, tests.

## Data / DB changes
None required; optionally `adapter_profiles` (saved adapter + bitrate presets) via migration.

## Safety constraints
- Every real connection starts in LISTEN-ONLY; the first connection to a real adapter shows a one-time safety
  notice (parking brake applied, wheels chocked, ignition procedure, do not leave cables in walkways).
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
2. Run the checklist on at least one truck (ideally Renault Premium Lander + one MAN or Volvo).
3. Compare 3–5 live values with the truck's dashboard.
4. Send the capture bundle if anything looks wrong.
