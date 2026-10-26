"""J1939Parser service (layer 5): subscribes to the listener, publishes J1939 messages, never sends."""

from app.communication.frame import CanFrame
from app.protocols.j1939.parser import J1939Parser
from tests.j1939_helpers import ENGINE_DM1, ENGINE_DM1_BAM, frame


class FakeListener:
    def __init__(self):
        self.subscribers = []

    def subscribe(self, callback):
        self.subscribers.append(callback)

    def unsubscribe(self, callback):
        self.subscribers.remove(callback)

    def push(self, f):
        for callback in list(self.subscribers):
            callback(f)


def test_subscribes_to_listener_and_publishes_messages():
    listener = FakeListener()
    parser = J1939Parser(listener)
    received = []
    parser.subscribe(received.append)
    listener.push(frame(0x18FEEE00, "01 02 03 04 05 06 07 08", 0.0))  # single frame from SA 00
    for i, (can_id, data) in enumerate(ENGINE_DM1_BAM):
        listener.push(frame(can_id, data, 0.1 + i * 0.05))
    assert [(m.pgn, m.multi_packet) for m in received] == [(65262, False), (65226, True)]
    assert received[1].data == ENGINE_DM1
    stats = parser.statistics()
    assert (stats.messages, stats.multi_packet, stats.active_transfers) == (2, 1, 0)
    parser.close()
    assert listener.subscribers == []


def test_ignores_11_bit_and_error_frames():
    parser = J1939Parser()
    received = []
    parser.subscribe(received.append)
    parser.on_frame(CanFrame(0x123, False, b"\x01"))
    parser.on_frame(CanFrame(0, False, is_error_frame=True))
    assert received == [] and parser.statistics().ignored_frames == 2
    assert parser.sources() == {}


def test_source_activity_and_new_source_callback():
    parser = J1939Parser()
    new_sources = []
    parser.subscribe_new_sources(lambda sa, t: new_sources.append((sa, t)))
    parser.on_frame(frame(0x1CECFF0B, "20 0A 00 02 FF CA FE 00", 1.0))  # a TP frame also counts as activity
    parser.on_frame(frame(0x18FECA0B, "00 FF 00 00 00 00 FF FF", 2.0))
    parser.on_frame(frame(0x18FECA03, "00 FF 00 00 00 00 FF FF", 2.5))
    activity = parser.sources()
    assert activity[0x0B].frames == 2 and activity[0x0B].first_seen == 1.0 and activity[0x0B].last_seen == 2.0
    assert new_sources == [(0x0B, 1.0), (0x03, 2.5)]


def test_transport_aborts_are_counted():
    parser = J1939Parser()
    parser.on_frame(frame(*ENGINE_DM1_BAM[0], 0.0))
    parser.on_frame(frame(*ENGINE_DM1_BAM[2], 0.05))  # packet 1 missing
    parser.on_frame(frame(*ENGINE_DM1_BAM[0], 1.0))
    assert parser.expire(5.0)[0].reason.value == "timeout"
    assert parser.statistics().transport_aborts == {"bad_sequence": 1, "timeout": 1}
    assert len(parser.recent_aborts) == 2


def test_failing_subscriber_does_not_stop_others():
    parser = J1939Parser()
    received = []

    def broken(_message):
        raise RuntimeError("boom")

    parser.subscribe(broken)
    parser.subscribe(received.append)
    parser.subscribe_new_sources(lambda sa, t: 1 / 0)
    parser.on_frame(frame(0x18FEEE00, "01 02 03 04 05 06 07 08"))
    assert len(received) == 1
    parser.unsubscribe(broken)
    parser.unsubscribe(broken)  # unknown callback: ignored
