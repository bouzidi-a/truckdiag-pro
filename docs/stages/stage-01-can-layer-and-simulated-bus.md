# Stage 01 — CAN layer, simulated bus, transmit guard, raw log

Branch: `stage/01-can-layer` · Depends on: stage 00 · Read first: `CLAUDE.md`, spec §2, §11, §12.

## Decisions
- **D9 Transmit policy — owner decision 2026-10-21: listen-only for now.** Stage 01 builds only level 0
  (LISTEN_ONLY): the transmit guard refuses and audits every frame, and interfaces have no transmit method.
  Levels 1 (read requests) and 2 (write) described below are **not built**; they come back for discussion
  before any stage that needs them (stage 02 needs read requests for DM2, ECU identification and address
  claim — without them stage 02 works passively only).

## Goal
A hardware-independent CAN layer that the rest of the app talks to, a simulated bus to develop and test
against, and a single transmit guard that every outgoing frame must pass. After this stage the Connect tab can
connect to the simulator, show frames arriving, and record them to a raw log.

## Scope in
- `CanFrame` model: arbitration id, is_extended (11/29-bit), dlc, data (0–8 bytes), timestamp (monotonic +
  wall clock), direction (rx/tx), channel, error-frame flag.
- Abstract `HardwareInterface` class (`app/communication/interface.py`) — layer 3 of the six-layer data path
  described in `docs/01-connector-module-request.md` §3: `connect(bitrate, channel)`, `disconnect()`,
  `send(frame)` (only callable by the transmit guard), `frames()` iterator/queue, `bus_state()`
  (active / warning / passive / bus-off / unknown), error counters where available, `supports_listen_only`,
  `capabilities`. Bitrates 125 k, 250 k, 500 k, 1 M; CAN 2.0A and 2.0B. Keep it extensible: stage 03 adds
  channel list, termination and voltage-measurement capabilities.
- Adapter registry/factory so stage 07 can add PCAN, Kvaser, Vector, CANable, SocketCAN without touching
  callers. Detection API `available_adapters()` (simulator always listed).
- `SimulatedInterface` built on python-can `virtual` interface (in-process). Simulation mode is a separate
  channel namespace that **cannot** be bridged to a real adapter.
- `CanFrameListener`: reads frames on a background thread (QThread or plain thread + Qt signal bridge), batches
  updates to the GUI (e.g. every 50–100 ms), tracks frames/s and bus load estimate, raises warnings for
  offline (no frames for N s), overload (load > threshold), error frames / error-passive / bus-off.
- Reconnection: after a temporary loss, retry with back-off; state changes are audited.
- **Transmit guard** (`app/communication/transmit_guard.py`) — the only path to `adapter.send()`:
  - Level 0 `LISTEN_ONLY` (default on every connect): refuse all frames.
  - Level 1 `READ_REQUESTS`: allow only frames matching a whitelist supplied by the protocol layer
    (stage 02 fills it); enabling it requires a user confirmation callback; resets to level 0 on disconnect.
  - Level 2 `WRITE`: per-command arming; each armed write needs its own confirmation token that is
    single-use and expires (e.g. 30 s). No write commands exist yet in this stage — only the mechanism.
  - Every allowed or refused frame is audited (`command` / `safety` category). Refusals raise a clear error.
  - **Bus-health stop**: when the bus state becomes error-passive or bus-off, the guard drops to LISTEN_ONLY,
    refuses all transmissions and notifies the user; it never re-arms by itself after recovery.
  - No frame to a CAN ID outside the whitelist/armed command can ever be sent ("no automatic writes to unknown
    CAN IDs").
  - Adapter `send()` raises if called without a guard token (defence in depth).
- Raw CAN logging: start/stop recording to a file per session (python-can ASC or BLF writer, choose one —
  default **BLF** for size, plus CSV export later), with file path recorded in DB.
- Connect tab: choose adapter (only Simulator for now), bitrate, connect/disconnect, status panel (state,
  frames/s, load, error counters), a raw frame view (scrolling table with pause, filter by ID), record
  button, current transmit level shown in the status-bar mode indicator.
- Minimal frame generator in the simulator (a few periodic frames) so the UI has traffic. Real J1939 ECUs
  come in stage 02.

## Scope out
- J1939 decoding (stage 02). Real hardware adapters (stage 07). Fault injection scenarios (stage 05).

## Files / modules to create
`app/communication/frame.py`, `interface.py`, `registry.py`, `simulated.py`, `can_frame_listener.py`,
`transmit_guard.py`, `raw_logger.py`, `app/gui/tabs/connect_tab.py` (replace placeholder),
`app/models/can_log.py`, migration, tests.

## Data / DB changes
Migration: `can_logs` (id, session_id nullable, adapter, channel, bitrate, started_at, ended_at, file_path,
frame_count) with index on started_at and session_id.

## Safety constraints
- Default transmit level is LISTEN_ONLY on every new connection, including reconnections.
- No code path may call `adapter.send()` except the guard; enforce with a test that greps/inspects callers.
- Simulator adapter is flagged `is_simulation=True`; the guard and UI show SIMULATION clearly.
- All connection events, bitrate changes, channel changes, transmitted frames and user confirmations audited.
- The Connect tab built here is temporary; stage 03 replaces it with the "Connection & Connector" page and the
  "Connect to Truck" wizard. Keep the tab thin (logic in services) so it can be replaced cheaply.

## Tests required
- Frame model: 11/29-bit ids, dlc bounds, data length validation.
- Simulated adapter: connect at each bitrate, send/receive round trip (through guard), disconnect.
- Transmit guard: level 0 refuses everything; level 1 refuses non-whitelisted frames and requires
  confirmation; level 2 token is single-use and expires; level resets on disconnect/reconnect; every
  decision audited; error-passive / bus-off forces LISTEN_ONLY and notifies; no automatic re-arm after
  recovery. 100 % line coverage of `transmit_guard.py`.
- Static test: no module other than the guard calls `.send(` on an adapter.
- Bus worker: offline warning after timeout, bus-off state propagates, reconnection back-off.
- Raw logger: recorded file can be read back with python-can and frame count matches.
- Load test: simulator at 2,000 frames/s for 10 s, GUI thread not blocked (pytest-qt, timer still fires).

## Definition of done
Connect to the simulator from the GUI, see frames, see bus status, record and stop a raw log, disconnect;
transmit level indicator shows LISTEN-ONLY. All tests green; CHANGELOG; status updated.

## Owner checks before approving
1. Connect to the simulator at 250 kbit/s, watch the frame table, pause and filter it.
2. Record 30 s of traffic, stop, find the log file.
3. Confirm the status bar always shows SIMULATION and LISTEN-ONLY after connecting.
4. Agree with the three transmit levels and their wording (D9).
