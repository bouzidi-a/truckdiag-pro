# Stage 02 — J1939 core: IDs, transport protocol, address claim, ECU discovery, DM1/DM2 decoding

Branch: `stage/02-j1939-core` · Depends on: stage 01 · Read first: `CLAUDE.md`, spec §3, §11, §12.

## Decisions
- **D9 Transmit policy — owner decision 2026-10-25: stay listen-only.** Stage 02 is built **passively only**:
  ECUs are found from overheard traffic and overheard Address Claimed messages, broadcast DM1 is decoded,
  BAM and overheard RTS/CTS transfers are reassembled. Nothing is sent: no Request PGN 59904, no CTS /
  EndOfMsgAck replies, no address claim by the tool, no "Enable read requests" button. DM2 and ECU
  identification are decoded only if they are overheard (e.g. answers to another tool's request). The request
  builder and its read-only whitelist exist (tested, used by the simulator tests only) but no application code
  hands a request to the transmit guard, which still refuses everything. Read requests (level 1) come back for
  discussion before a later stage needs them.
- **D13 Tool source address — owner decision 2026-10-25: 0xF9 (249).** Recorded as a constant; not used and not
  shown in Settings until read requests exist (the tool does not claim an address in listen-only).
- **D16 Legacy SPN conversion method — owner decision 2026-10-25: default.** DTCs are decoded with the
  version-4 layout; DTCs with CM = 1 are flagged "legacy format — requires verification".

The scope below is the original plan; items needing transmission (marked "level 1" / "level ≥ 1") are not built.

## Goal
Turn raw 29-bit CAN traffic into J1939 messages, find the ECUs on the network, and decode active (DM1) and
previously active (DM2) DTCs into structured objects. Simulated engine, gearbox and EBS ECUs answer correctly.
The spec's reference is SAE J1939; every PGN/SPN constant used here gets a comment with its source.

## Scope in
- Entry point: a **`J1939Parser` service** (`app/protocols/j1939/parser.py`) — layer 5 of the six-layer data
  path (`docs/01-connector-module-request.md` §3). It subscribes to the `CanFrameListener` (layer 4) and
  publishes `J1939Message` objects to the application layer; it never touches the hardware interface directly.
- **Identifier parsing** (`app/protocols/j1939/identifier.py`): priority (bits 26–28), EDP, DP, PF, PS, SA;
  PDU1 (PF < 240 → PS is destination address, PGN low byte = 0) vs PDU2 (PF ≥ 240 → PS is group extension);
  build IDs back from fields. Global address 0xFF, null address 0xFE.
- **Message model**: `J1939Message(pgn, priority, sa, da, data: bytes, timestamp)`.
- **Transport protocol** (J1939-21): TP.CM (PGN 60416) and TP.DT (PGN 60160); receive BAM and RTS/CTS
  sessions (reassembly, sequence checks, timeouts T1–T4, abort handling); RTS/CTS *responses* (CTS,
  EndOfMsgAck) are transmits and go through the transmit guard at level ≥ 1 — in listen-only, only BAM and
  overheard transfers are reassembled. Max 1785 bytes.
- **Address claim** (J1939-81): parse Address Claimed (PGN 60928) and the 64-bit NAME (identity number,
  manufacturer code, ECU instance, function instance, function, vehicle system, industry group,
  arbitrary-address-capable). The tool claims its own address (D13) only at level ≥ 1, with a NAME marking
  it as an off-board diagnostic tool; handle address-claim conflicts (lose → cannot-claim, stop sending).
- **Request** (PGN 59904): build requests for whitelisted PGNs only. Whitelist (read-only):
  Address Claimed 60928, DM1 65226, DM2 65227, Component ID 65259, Software ID 65242, ECU ID 64965,
  Vehicle ID / VIN 65260. This whitelist is registered with the transmit guard as the level-1 allow list.
- **ECU discovery service**: passive (collect SAs seen + Address Claimed overheard) and active (level 1:
  global request for Address Claimed, then per-SA requests for Component/Software/ECU ID). Result: ECU list
  with SA, NAME fields, preferred-address name (e.g. 0x00 Engine #1, 0x03 Transmission #1, 0x0B Brakes – System
  Controller — from a small table with source), last seen, frames/s, identification strings if received.
- **DM1/DM2 decoding** (J1939-73): lamp status bytes (MIL, red stop, amber warning, protect; status + flash),
  then 4 bytes per DTC: SPN (19 bits: byte 3, byte 4, upper 3 bits of byte 5), FMI (low 5 bits of byte 5),
  CM (bit 8 of byte 6), OC (low 7 bits of byte 6; 127 = not available). Single-frame and multi-packet (via TP).
  Handle the "no DTC" pattern (SPN 0 / FMI 0 / OC 0 or all-ones). DTC objects keep raw bytes and source SA.
- DM1 is broadcast (passive); DM2 needs a request (level 1).
- **Simulated ECUs** (`app/simulation/ecus/`): engine (SA 0x00), transmission (0x03), brakes/EBS (0x0B) — each
  answers Address Claimed, sends periodic DM1 (with 0–n DTCs, configurable), answers DM2 / Component ID
  requests, uses BAM for multi-packet DM1.
- **GUI**: Connect tab gets a "Network" panel — ECU list (SA, name, identification). A temporary simple DTC list
  per ECU (SPN, FMI, OC, CM, active/previous, lamps) — the full Fault codes tab comes in stage 04.
- "Enable read requests" button showing the confirmation dialog (text in EN/FR explaining exactly which
  messages will be sent); level shown in status bar.

## Scope out
- SPN/FMI descriptions, severity, interpretation (stage 04). DM3/DM11 writes (stage 04).
- Live parameter decoding (stage 06). Proprietary/OEM protocols, UDS, KWP, J1587 (not in v1).

## Files / modules to create
`app/protocols/j1939/identifier.py`, `message.py`, `transport.py`, `name.py`, `address_claim.py`,
`requests.py`, `dm.py` (DM1/DM2 decoding), `constants.py` (PGNs with source comments),
`app/services/ecu_discovery.py`, `app/simulation/ecus/{base,engine,transmission,ebs}.py`,
`app/models/ecu.py`, `app/models/dtc_reading.py`, GUI network panel, migration, tests.

## Data / DB changes
Migration: `ecus` (id, session_id, source_address, name_raw, manufacturer_code, function, identification
JSON, first_seen, last_seen; index session_id + source_address) and `dtc_readings` (id, session_id, ecu_id,
dm_type 'DM1'/'DM2', spn, fmi, oc, cm, lamp_status JSON, raw bytes, read_at; indexes on spn, fmi, ecu_id,
session_id, read_at).

## Safety constraints
- Everything works in listen-only; anything that sends (requests, CTS, address claim) goes through the guard
  at level 1 and only for the whitelist.
- No DM3, DM11, or any non-whitelisted request in this stage.
- Every request sent and every scan is audited.

## Tests required
- Identifier: table-driven tests for PDU1/PDU2, priorities, round trip build/parse.
- Transport: BAM reassembly, RTS/CTS reassembly, out-of-order/missing packet → abort, timeouts, max size.
- NAME parsing round trip.
- DM1/DM2: single and multi-DTC payloads, lamp bits, OC = 127, CM = 1 flagged, "no DTC" pattern, multi-packet
  DM1 via BAM. Use hand-built byte vectors documented in the test with how they were derived.
- Request builder refuses non-whitelisted PGNs; in listen-only, discovery still lists ECUs passively.
- Integration (simulated bus): connect, enable read requests, discover the 3 simulated ECUs with identification,
  read DM1 and DM2 from each; verify audit entries.

## Definition of done
With the simulator: ECU list shows engine, transmission and EBS; DM1 codes appear passively; after enabling read
requests, DM2 and identification appear. All tests green; CHANGELOG; status updated.

## Owner checks before approving
1. Connect to the simulator; ECUs appear in listen-only (passive), with fewer details.
2. Enable read requests; read the confirmation text (EN and FR); ECU identification and DM2 appear.
3. Compare DTC numbers shown with the simulator configuration.
4. Confirm 0xF9 as the tool address (D13) and the legacy CM rule (D16).
