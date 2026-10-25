"""Transport protocol reassembly (J1939-21 §5.10), listen-only: BAM and overheard RTS/CTS.

Frame vectors are written by hand from the TP.CM / TP.DT layouts in ``app/protocols/j1939/transport.py``.
"""

import pytest

from app.protocols.j1939.constants import TP_MAX_MESSAGE_SIZE, TP_T1_S, TP_T2_S, TP_T3_S, TP_T4_S
from app.protocols.j1939.message import J1939Message
from app.protocols.j1939.transport import AbortReason, TransportAbort, TransportReassembler
from tests.j1939_helpers import ENGINE_DM1, ENGINE_DM1_BAM, msg

# Overheard RTS/CTS transfer of a 16-byte Component ID (PGN 65259 = 0x00FEEB -> EB FE 00) from SA 00 to SA FA.
# 16 bytes -> ceil(16 / 7) = 3 packets.
SENDER_CM = 0x1CECFA00  # TP.CM from 00 to FA
RECEIVER_CM = 0x1CEC00FA  # TP.CM from FA to 00
SENDER_DT = 0x1CEBFA00  # TP.DT from 00 to FA
RTS = "10 10 00 03 FF EB FE 00"  # 16 = RTS, size 0x0010, 3 packets, FF = no per-CTS limit, PGN
CTS_1_2 = "11 02 01 FF FF EB FE 00"  # 17 = CTS, send 2 packets starting at packet 1
CTS_3 = "11 01 03 FF FF EB FE 00"  # send 1 packet starting at 3
EOMA = "13 10 00 03 FF EB FE 00"  # 19 = End of Message Acknowledgment
PAYLOAD = b"ABCDEFGHIJKLMNOP"
DT = [
    "01" + PAYLOAD[0:7].hex(),
    "02" + PAYLOAD[7:14].hex(),
    "03" + PAYLOAD[14:16].hex() + "FFFFFFFFFF",
]


def feed_all(tp, frames, t0=0.0, step=0.05):
    out = []
    for i, (can_id, data) in enumerate(frames):
        out += tp.feed(msg(can_id, data, t0 + i * step))
    return out


def test_bam_reassembly():
    tp = TransportReassembler()
    out = feed_all(tp, ENGINE_DM1_BAM)
    assert len(out) == 1 and isinstance(out[0], J1939Message)
    m = out[0]
    assert (m.pgn, m.sa, m.da, m.priority, m.multi_packet) == (65226, 0x00, 0xFF, 7, True)
    assert m.data == ENGINE_DM1  # padding removed: exactly the 10 announced bytes
    assert tp.active_sessions == 0


def test_rts_cts_overheard_reassembly():
    tp = TransportReassembler()
    frames = [
        (SENDER_CM, RTS),
        (RECEIVER_CM, CTS_1_2),
        (SENDER_DT, DT[0]),
        (SENDER_DT, DT[1]),
        (RECEIVER_CM, CTS_3),
        (SENDER_DT, DT[2]),
    ]
    out = feed_all(tp, frames)
    assert len(out) == 1
    assert (out[0].pgn, out[0].sa, out[0].da, out[0].data) == (65259, 0x00, 0xFA, PAYLOAD)
    assert feed_all(tp, [(RECEIVER_CM, EOMA)]) == []  # the closing ack is just consumed
    assert tp.active_sessions == 0


def test_cts_can_ask_for_a_retransmission():
    tp = TransportReassembler()
    feed_all(tp, [(SENDER_CM, RTS), (RECEIVER_CM, CTS_1_2), (SENDER_DT, DT[0]), (SENDER_DT, DT[1])])
    # Receiver asks again for 3 packets from packet 1 ("11 03 01"): the sender repeats them all.
    out = feed_all(tp, [(RECEIVER_CM, "11 03 01 FF FF EB FE 00"), (SENDER_DT, DT[0]), (SENDER_DT, DT[1]),
                        (SENDER_DT, DT[2])], t0=1.0)
    assert len(out) == 1 and out[0].data == PAYLOAD


def test_missing_packet_aborts():
    tp = TransportReassembler()
    out = feed_all(tp, [ENGINE_DM1_BAM[0], ENGINE_DM1_BAM[2]])  # packet 2 arrives, packet 1 missing
    assert len(out) == 1 and out[0].reason is AbortReason.BAD_SEQUENCE
    assert tp.active_sessions == 0


def test_repeated_packet_aborts():
    tp = TransportReassembler()
    out = feed_all(tp, [ENGINE_DM1_BAM[0], ENGINE_DM1_BAM[1], ENGINE_DM1_BAM[1]])
    assert [r.reason for r in out] == [AbortReason.BAD_SEQUENCE]


def test_data_before_cts_or_outside_window_aborts():
    tp = TransportReassembler()
    out = feed_all(tp, [(SENDER_CM, RTS), (SENDER_DT, DT[0])])  # no CTS seen yet
    assert [r.reason for r in out] == [AbortReason.BAD_SEQUENCE]
    out = feed_all(tp, [(SENDER_CM, RTS), (RECEIVER_CM, "11 01 01 FF FF EB FE 00"), (SENDER_DT, DT[0]),
                        (SENDER_DT, DT[1])])  # CTS allowed only packet 1
    assert [r.reason for r in out] == [AbortReason.BAD_SEQUENCE]


def test_cts_for_packet_not_yet_sent_aborts():
    tp = TransportReassembler()
    out = feed_all(tp, [(SENDER_CM, RTS), (RECEIVER_CM, "11 01 03 FF FF EB FE 00")])  # skips packets 1-2
    assert [r.reason for r in out] == [AbortReason.BAD_SEQUENCE]


def test_orphan_data_and_short_frames_ignored():
    tp = TransportReassembler()
    assert tp.feed(msg(0x1CEBFF00, "01 04 FF 6E 00 00 03 64")) == []
    assert tp.feed(msg(0x1CECFF00, "20 0A 00")) == []
    assert tp.feed(msg(0x1CECFF00, "AA 0A 00 02 FF CA FE 00")) == []  # unknown control byte
    assert tp.feed(msg(0x1CEC00FA, CTS_1_2)) == []  # CTS without a session
    assert tp.active_sessions == 0


def test_bam_must_be_global_and_rts_must_not():
    tp = TransportReassembler()
    assert tp.feed(msg(0x1CECFA00, "20 0A 00 02 FF CA FE 00")) == []  # BAM to a single address
    assert tp.feed(msg(0x1CECFF00, RTS)) == []  # RTS to global
    assert tp.active_sessions == 0


def test_bam_timeout_t1():
    tp = TransportReassembler()
    feed_all(tp, ENGINE_DM1_BAM[:2])  # last packet at t = 0.05
    assert tp.expire(0.05 + TP_T1_S - 0.01) == []
    aborts = tp.expire(0.05 + TP_T1_S + 0.01)
    assert len(aborts) == 1 and aborts[0].reason is AbortReason.TIMEOUT
    assert (aborts[0].sa, aborts[0].pgn) == (0x00, 65226)


def test_rts_timeouts_t3_t2_t4():
    tp = TransportReassembler()
    tp.feed(msg(SENDER_CM, RTS, 0.0))
    assert tp.expire(TP_T3_S - 0.01) == []
    assert [a.reason for a in tp.expire(TP_T3_S + 0.01)] == [AbortReason.TIMEOUT]  # no CTS: T3

    tp.feed(msg(SENDER_CM, RTS, 10.0))
    tp.feed(msg(RECEIVER_CM, CTS_1_2, 10.1))
    assert tp.expire(10.1 + TP_T2_S - 0.01) == []
    assert len(tp.expire(10.1 + TP_T2_S + 0.01)) == 1  # CTS sent but no data: T2

    tp.feed(msg(SENDER_CM, RTS, 20.0))
    tp.feed(msg(RECEIVER_CM, "11 00 FF FF FF EB FE 00", 20.1))  # CTS with 0 packets = hold
    assert tp.expire(20.1 + TP_T4_S - 0.01) == []
    assert len(tp.expire(20.1 + TP_T4_S + 0.01)) == 1  # hold not renewed: T4


def test_connection_abort_message():
    tp = TransportReassembler()
    feed_all(tp, [(SENDER_CM, RTS), (RECEIVER_CM, CTS_1_2), (SENDER_DT, DT[0])])
    # Receiver aborts: FF = Abort, reason 03 (J1939-21 "timeout"), FF FF FF reserved, PGN
    out = tp.feed(msg(RECEIVER_CM, "FF 03 FF FF FF EB FE 00", 1.0))
    assert out == [TransportAbort(0x00, 0xFA, 65259, AbortReason.CONNECTION_ABORT, 1.0, abort_code=3)]
    assert tp.active_sessions == 0
    assert tp.feed(msg(RECEIVER_CM, "FF 03 FF FF FF EB FE 00", 1.1)) == []  # nothing left to abort


def test_new_announce_replaces_unfinished_transfer():
    tp = TransportReassembler()
    feed_all(tp, ENGINE_DM1_BAM[:2])
    out = feed_all(tp, ENGINE_DM1_BAM, t0=1.0)
    assert isinstance(out[0], TransportAbort) and out[0].reason is AbortReason.REPLACED
    assert isinstance(out[1], J1939Message) and out[1].data == ENGINE_DM1


def test_maximum_size_1785_bytes():
    # 1785 = 0x06F9 -> F9 06; 255 = 0xFF packets
    tp = TransportReassembler()
    payload = bytes(i % 251 for i in range(TP_MAX_MESSAGE_SIZE))
    out = tp.feed(msg(0x1CECFF00, "20 F9 06 FF FF CA FE 00", 0.0))
    assert out == []
    for seq in range(1, 256):
        chunk = payload[(seq - 1) * 7 : seq * 7]
        out = tp.feed(msg(0x1CEBFF00, bytes([seq]) + chunk, seq * 0.05))
    assert len(out) == 1 and len(out[0].data) == 1785 and out[0].data == payload


@pytest.mark.parametrize(
    "announce",
    [
        "20 FA 06 FF FF CA FE 00",  # 1786 bytes: above the maximum
        "20 08 00 02 FF CA FE 00",  # 8 bytes: fits in a single frame, not valid for TP
        "20 0A 00 03 FF CA FE 00",  # 10 bytes need 2 packets, not 3
    ],
)
def test_invalid_announce_rejected(announce):
    tp = TransportReassembler()
    out = tp.feed(msg(0x1CECFF00, announce))
    assert [r.reason for r in out] == [AbortReason.INVALID_ANNOUNCE]
    assert tp.active_sessions == 0


def test_bam_and_rts_from_same_sender_run_side_by_side():
    tp = TransportReassembler()
    frames = [ENGINE_DM1_BAM[0], (SENDER_CM, RTS), (RECEIVER_CM, CTS_1_2), ENGINE_DM1_BAM[1], (SENDER_DT, DT[0]),
              ENGINE_DM1_BAM[2], (SENDER_DT, DT[1]), (RECEIVER_CM, CTS_3), (SENDER_DT, DT[2])]
    out = feed_all(tp, frames)
    assert [m.pgn for m in out] == [65226, 65259]
