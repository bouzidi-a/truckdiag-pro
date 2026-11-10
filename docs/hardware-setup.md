# Hardware setup — CAN adapters on Windows 11 (stage 07)

TruckDiag Pro only **listens** to the truck (owner decision D9): it never sends anything. With the adapters that
support it (PEAK PCAN, Kvaser, Vector) the adapter itself is opened in its **hardware listen-only mode**, so it
cannot send even by mistake. Other adapters are marked "listen-only by the application only": the app still sends
nothing, but bitrate auto-detect is switched off for them.

The app never downloads or installs drivers. Install them yourself from the vendor's website, then restart
TruckDiag Pro. If an adapter is missing from the "Connect to Truck" wizard, the wizard says why (driver not
installed, 32/64-bit mismatch, no device plugged in).

## 1. PEAK PCAN-USB (first-class, owner decision D11)

1. Download the **PCAN-Basic** package / "Device driver setup for Windows" from PEAK-System's website
   (peak-system.com → Support → Downloads). Install the **64-bit** driver (TruckDiag Pro is 64-bit).
2. Plug the PCAN-USB into the PC. Windows Device Manager should list it under "CAN-Hardware".
3. Start TruckDiag Pro → Connection & Connector → **Connect to Truck…**. Step 2 lists
   "PEAK PCAN · PCAN_USBBUS1 — hardware listen-only".
4. If it says "driver not installed": install PCAN-Basic again and restart the app. If it says "32-bit / 64-bit
   mismatch": remove the 32-bit PCANBasic.dll from the app folder / PATH and install the 64-bit driver.

## 2. Kvaser (best-effort)

Install "Kvaser Drivers for Windows" (kvaser.com → Downloads). The app uses CANlib in **silent mode**
(hardware listen-only). CAN1 = channel 0, CAN2 = channel 1.

## 3. Vector (best-effort)

Install the Vector driver setup and the **XL Driver Library** (vector.com → Downloads). Assign the channels to the
application name **TruckDiagPro** in the "Vector Hardware Config" tool. The app opens them with `listen_only`.

## 4. CANable (best-effort)

A CANable can run two different firmwares:

| Firmware | How the app reaches it | Hardware listen-only |
|---|---|---|
| **slcan** (serial) | a COM port (e.g. COM5); Windows installs the driver itself | Requested, but cannot be checked → shown as "by the application only" |
| **candleLight / gs_usb** | USB; needs the **WinUSB** driver installed with **Zadig** (zadig.akeo.ie) and the Python packages `gs_usb` + `pyusb` with a libusb DLL | Not available through python-can → shown as "by the application only" |

For candleLight: open Zadig, select the "candleLight" device, choose **WinUSB**, click "Install Driver".

## 5. SocketCAN

Linux only (later). Listen-only is set with `ip link set can0 type can bitrate 250000 listen-only on`.

## Adapter cable and connector

* Use the cable mapping that matches **your** cable; check its pinout label or documentation. The preset
  "Deutsch 9-pin → DB9 (common)" (D18) is a common layout, not a guarantee. See `docs/connectors.md`.
* Pins C/D are the main J1939 CAN bus. Pins H/J and any CAN2 are **OEM-defined: verify with the OEM wiring diagram**.
* European trucks (Renault, MAN, Volvo) often have a 16-pin OBD-style socket instead of the 9-pin Deutsch: note
  what you find in the checklist (`docs/hardware-test-checklist.md`) — that answers D17.

## 24 V safety

* Never power the adapter from Deutsch pin B (battery +) unless the adapter's documentation explicitly allows 24 V
  (D20). PCAN-USB takes its power from USB.
* Keep cables out of walkways and away from moving parts.
* On any electrical fault, smoke or smell: **unplug the adapter from the truck first, then from the USB port**;
  check the cable and the pins before reconnecting.
