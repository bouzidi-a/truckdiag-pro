"""J1939 constants used in stage 02. Every value names the part of SAE J1939 it comes from.

Only the handful of numbers this code needs is written here by hand; no SAE tables are copied (CLAUDE.md).
"""

from __future__ import annotations

from dataclasses import dataclass

# --- Addresses (SAE J1939-81, "Network management": global and null addresses) ---
GLOBAL_ADDRESS = 0xFF  # J1939-81: destination "all nodes"
NULL_ADDRESS = 0xFE  # J1939-81: source of "Cannot Claim Address"; never a real node address

# D13 (owner decision 2026-10-25): the tool's own source address, J1939 base document preferred address for
# "Off-board diagnostic-service tool #1". Unused while the application is listen-only (it claims no address).
TOOL_SOURCE_ADDRESS = 0xF9

# --- Parameter group numbers ---
PGN_REQUEST = 59904  # 0xEA00, J1939-21 §5.4.2 "Request"
PGN_ADDRESS_CLAIMED = 60928  # 0xEE00, J1939-81 §4.2.2 "Address Claimed" (also "Cannot Claim" from SA 0xFE)
PGN_TP_CM = 60416  # 0xEC00, J1939-21 §5.10.3 "Transport Protocol — Connection Management"
PGN_TP_DT = 60160  # 0xEB00, J1939-21 §5.10.4 "Transport Protocol — Data Transfer"
PGN_DM1 = 65226  # 0xFECA, J1939-73 §5.7.1 "DM1 Active Diagnostic Trouble Codes"
PGN_DM2 = 65227  # 0xFECB, J1939-73 §5.7.2 "DM2 Previously Active Diagnostic Trouble Codes"
PGN_COMPONENT_ID = 65259  # 0xFEEB, J1939-71 "Component Identification"
PGN_SOFTWARE_ID = 65242  # 0xFEDA, J1939-71 "Software Identification"
PGN_ECU_ID = 64965  # 0xFDC5, J1939-71 "ECU Identification Information"
PGN_VEHICLE_ID = 65260  # 0xFEEC, J1939-71 "Vehicle Identification" (VIN)

# --- Transport protocol (J1939-21 §5.10) ---
TP_CM_RTS = 16  # Request To Send
TP_CM_CTS = 17  # Clear To Send
TP_CM_END_OF_MSG_ACK = 19  # End of Message Acknowledgment
TP_CM_BAM = 32  # Broadcast Announce Message
TP_CM_ABORT = 255  # Connection Abort
TP_MAX_PACKETS = 255  # J1939-21: packet numbers 1..255, 7 data bytes each
TP_BYTES_PER_PACKET = 7
TP_MAX_MESSAGE_SIZE = TP_MAX_PACKETS * TP_BYTES_PER_PACKET  # 1785 bytes
TP_MIN_MESSAGE_SIZE = 9  # J1939-21: 0..8 bytes are sent in one frame, TP starts at 9
# Timeouts in seconds (J1939-21 §5.10.2.4 "Connection closure", Tr/Th/T1..T4)
TP_T1_S = 0.750  # receiver: maximum gap between TP.DT packets
TP_T2_S = 1.250  # receiver: after sending CTS, wait for data
TP_T3_S = 1.250  # sender: after last packet or RTS, wait for CTS / EndOfMsgAck
TP_T4_S = 1.050  # sender: after a CTS(0) "hold", wait for the next CTS
TP_BAM_PACKET_GAP_S = 0.050  # J1939-21: BAM packets are sent 50..200 ms apart

# --- Industry groups (J1939-81 NAME field) ---
INDUSTRY_GROUP_ON_HIGHWAY = 1  # J1939-81 / J1939 base document "On-Highway Equipment"


@dataclass(frozen=True)
class PreferredAddress:
    address: int
    i18n_key: str  # translated name in app/i18n/*.json
    source: str


_SOURCE_PREFERRED = "SAE J1939 base document, preferred addresses (industry groups 0 and 1)"

# A small hand-written subset — enough to name the ECUs of the simulator and the most common truck ECUs.
# Any other address is shown as "Unknown / not in the table" (the real name comes from its NAME / identification).
PREFERRED_ADDRESSES: dict[int, PreferredAddress] = {
    entry.address: entry
    for entry in (
        PreferredAddress(0x00, "address.engine_1", _SOURCE_PREFERRED),
        PreferredAddress(0x01, "address.engine_2", _SOURCE_PREFERRED),
        PreferredAddress(0x03, "address.transmission_1", _SOURCE_PREFERRED),
        PreferredAddress(0x0B, "address.brakes_system_controller", _SOURCE_PREFERRED),
        PreferredAddress(0x17, "address.instrument_cluster_1", _SOURCE_PREFERRED),
        PreferredAddress(0x21, "address.body_controller", _SOURCE_PREFERRED),
        PreferredAddress(0xF9, "address.offboard_tool_1", _SOURCE_PREFERRED),
        PreferredAddress(0xFA, "address.offboard_tool_2", _SOURCE_PREFERRED),
    )
}
