import unittest
import struct
from unittest.mock import patch
from types import SimpleNamespace

from sim_env.common import ProtocolType
from sim_env.messages import HeartbeatMessage
from sim_env.protocols.clock import ProtocolClock
from sim_env.protocols.common import ProtocolComponent, ProtocolContext, ScheduledFrame
from sim_env.protocols.manager import ProtocolManager
from sim_env.protocols.base.codec import decode_message, encode_message
from sim_env.protocols.tdma import FixedTDMAProtocolComponent, FixedTDMASchedule
from sim_env.runtime import SimulationFederate
from sim_env.runtime.scheduler import LogicalTimeScheduler


class JSONProtocol(ProtocolComponent):
    def encode(self, message):
        return encode_message(message)

    def decode(self, payload):
        return decode_message(payload)


class TDMAHarness:
    def __init__(self, owner=1, duration=0.05, schedule=None, lookahead=0.03125, clock_offset=0.0):
        self.time = 0.0
        self.clock = ProtocolClock(lambda: self.time, offset=clock_offset)
        self.lookahead = lookahead
        self.duration = duration
        self.scheduler = LogicalTimeScheduler()
        self.sent = []
        self.context = ProtocolContext(
            time_provider=lambda: self.time,
            lookahead_provider=lambda: self.lookahead,
            scheduler=self.scheduler,
            unit=SimpleNamespace(data=SimpleNamespace(uid=owner)),
            clock=self.clock,
            message_sender=lambda message, txid, time: self.component.schedule_message(message, txid, time),
            frame_sender=lambda payload, txid, time: self.component.schedule_frame(payload, txid, time),
            frame_scheduler=self.schedule_frame,
            message_deliverer=lambda message, frame: None,
        )
        self.component = FixedTDMAProtocolComponent(
            JSONProtocol(ProtocolType.Base, self.context),
            schedule or FixedTDMASchedule(epoch=1.0, slot_duration=0.125, slots=[1, 2]),
            owner,
            lambda txid, payload: self.duration,
            self.clock,
        )
        self.component.txids.add(owner)
        self.owner = owner

    def schedule_frame(self, frame):
        if frame.start_time < self.time + self.lookahead:
            raise AssertionError('frame violates lookahead when scheduled')
        self.sent.append(frame)

    def send(self, count=1, start_time=None):
        for _ in range(count):
            self.component.schedule_message(
                HeartbeatMessage(from_uid=self.owner, lon=118.6, lat=25.5, alt=1000.0),
                self.owner,
                self.time + self.lookahead if start_time is None else start_time,
            )

    def advance(self, target):
        self.time = target


class FixedTDMATests(unittest.TestCase):
    def test_native_frame_encoder_uses_the_reserved_time_without_an_event(self):
        harness = TDMAHarness()
        harness.context.send_frame(lambda time: struct.pack('!d', time), 1, 0.03125)
        self.assertEqual(len(harness.sent), 1)
        frame = harness.sent[0]
        self.assertEqual(struct.unpack('!d', frame.payload)[0], frame.start_time)
        self.assertEqual(frame.start_time, 1.0)
        self.assertIsNone(harness.scheduler.next_time)

    def test_length_changing_encoder_does_not_submit_or_consume_a_slot(self):
        harness = TDMAHarness()
        with self.assertRaisesRegex(ValueError, 'preserve payload length'):
            harness.context.send_frame(lambda time: b'x' if time < 1 else b'xx', 1, 0.03125)
        self.assertEqual(harness.sent, [])
        harness.send()
        self.assertEqual(harness.sent[0].start_time, 1.0)

    def test_positive_clock_offset_advances_physical_slot(self):
        harness = TDMAHarness(clock_offset=0.125)
        harness.send()
        frame = harness.sent[0]
        self.assertEqual(frame.start_time, 0.875)
        self.assertEqual(frame.slot_end_time, 1.0)
        self.assertEqual(harness.clock.to_local(frame.start_time), 1.0)
        self.assertIsNone(harness.scheduler.next_time)

    def test_negative_clock_offset_delays_physical_slot(self):
        harness = TDMAHarness(clock_offset=-0.125)
        harness.send()
        self.assertEqual(harness.sent[0].start_time, 1.125)
        self.assertEqual(harness.sent[0].slot_end_time, 1.25)

    def test_clock_shifted_slot_still_respects_lookahead(self):
        harness = TDMAHarness(clock_offset=0.125)
        harness.advance(0.875)
        harness.send()
        self.assertEqual(harness.sent[0].start_time, 1.125)

    def test_earliest_start_remains_in_simulation_time(self):
        harness = TDMAHarness(duration=0.03125, clock_offset=0.125)
        harness.send(start_time=0.9375)
        self.assertEqual(harness.sent[0].start_time, 1.125)

    def test_clock_correction_preserves_submitted_transmission_end(self):
        harness = TDMAHarness(duration=0.0625)
        harness.send()
        harness.clock.set_time(-0.03125)
        harness.send()
        self.assertEqual([frame.start_time for frame in harness.sent], [1.0, 1.0625])
        self.assertEqual(harness.sent[0].slot_end_time, 1.125)
        self.assertEqual(harness.sent[1].slot_end_time, 1.15625)

    def test_backward_clock_correction_does_not_retain_old_slot_number(self):
        harness = TDMAHarness(duration=0.0625)
        harness.send(start_time=2.0)
        harness.clock.set_time(-0.5)
        harness.send()
        self.assertEqual([frame.start_time for frame in harness.sent], [2.0, 2.0625])

    def test_clock_correction_can_make_reserved_slot_too_short(self):
        harness = TDMAHarness(duration=0.0625)
        harness.send()
        harness.clock.set_time(0.0625)
        harness.send()
        self.assertEqual([frame.start_time for frame in harness.sent], [1.0, 1.1875])

    def test_future_frames_submit_immediately_without_scheduler_events(self):
        harness = TDMAHarness()
        harness.send(2)
        self.assertEqual(harness.time, 0.0)
        self.assertEqual([frame.start_time for frame in harness.sent], [1.0, 1.05])
        self.assertIsNone(harness.scheduler.next_time)

    def test_arrival_before_cutoff_fills_reserved_slot(self):
        harness = TDMAHarness()
        harness.send()
        harness.advance(0.5)
        harness.send(2)
        self.assertEqual([frame.start_time for frame in harness.sent], [1.0, 1.05, 1.25])
        self.assertIsNone(harness.scheduler.next_time)

    def test_reserved_slot_respects_later_message_earliest_start(self):
        harness = TDMAHarness(duration=0.03125)
        harness.send()
        harness.send(start_time=1.0625)
        self.assertEqual([frame.start_time for frame in harness.sent], [1.0, 1.0625])

    def test_future_head_preserves_fifo(self):
        harness = TDMAHarness()
        harness.send(start_time=2.0)
        harness.send()
        self.assertEqual([frame.start_time for frame in harness.sent], [2.0, 2.05])

    def test_transmitters_share_slot_capacity(self):
        harness = TDMAHarness()
        harness.component.txids.add(2)
        harness.send()
        harness.component.schedule_message(
            HeartbeatMessage(from_uid=1, lon=118.6, lat=25.5, alt=1000.0),
            2, harness.lookahead,
        )
        self.assertEqual([frame.txid for frame in harness.sent], [1, 2])
        self.assertEqual([frame.start_time for frame in harness.sent], [1.0, 1.05])

    def test_owners_use_distinct_slots(self):
        a, b = TDMAHarness(1), TDMAHarness(2)
        for harness in (a, b):
            harness.send()
            harness.advance(1.5)
        self.assertEqual(a.sent[0].start_time, 1.0)
        self.assertEqual(b.sent[0].start_time, 1.125)
        self.assertLessEqual(a.sent[0].start_time + a.duration, b.sent[0].start_time)

    def test_fifo_packs_frames_and_reserves_next_slot(self):
        harness = TDMAHarness()
        harness.send(3)
        harness.advance(1.5)
        self.assertEqual([frame.start_time for frame in harness.sent], [1.0, 1.05, 1.25])
        for frame in harness.sent:
            self.assertLessEqual(frame.start_time + harness.duration, frame.slot_end_time)

    def test_exact_fit(self):
        harness = TDMAHarness(duration=0.125)
        harness.send(2)
        harness.advance(1.5)
        self.assertEqual([frame.start_time for frame in harness.sent], [1.0, 1.25])

    def test_late_arrival_waits_for_next_owned_slot(self):
        harness = TDMAHarness()
        harness.time = 0.98
        harness.send()
        harness.advance(1.5)
        self.assertEqual(harness.sent[0].start_time, 1.25)

    def test_exact_cutoff_boundary_can_send(self):
        harness = TDMAHarness()
        harness.time = 1.0 - harness.lookahead
        harness.send()
        harness.advance(1.0)
        self.assertEqual(harness.sent[0].start_time, 1.0)

    def test_arrival_after_cutoff_cannot_reuse_reserved_slot(self):
        harness = TDMAHarness()
        harness.send()
        harness.advance(0.98)
        harness.send()
        harness.advance(1.5)
        self.assertEqual([frame.start_time for frame in harness.sent], [1.0, 1.25])

    def test_future_message_respects_earliest_start(self):
        harness = TDMAHarness()
        harness.send(start_time=1.1)
        harness.advance(1.5)
        self.assertEqual(harness.sent[0].start_time, 1.25)

    def test_oversize_frame_fails_without_submission(self):
        harness = TDMAHarness(duration=0.2)
        with self.assertRaises(ValueError):
            harness.send()
        self.assertIsNone(harness.scheduler.next_time)

    def test_failed_submission_does_not_consume_slot_capacity(self):
        harness = TDMAHarness()
        harness.send()
        with patch.object(harness.context, 'schedule_frame', side_effect=RuntimeError('submission failed')):
            with self.assertRaisesRegex(RuntimeError, 'submission failed'):
                harness.send()
        harness.send()
        self.assertEqual([frame.start_time for frame in harness.sent], [1.0, 1.05])
        self.assertIsNone(harness.scheduler.next_time)

    def test_reset_preserves_submitted_reservations(self):
        harness = TDMAHarness()
        harness.send(3)
        harness.component.reset()
        harness.scheduler.cancel_owner(harness.owner)
        harness.time = 0.5
        harness.send()
        self.assertEqual([frame.start_time for frame in harness.sent], [1.0, 1.05, 1.25, 1.3])

    def test_suspension_does_not_retract_submitted_frames(self):
        harness = TDMAHarness()
        harness.send(3)
        harness.component.reset()
        harness.scheduler.cancel_owner(harness.owner)
        self.assertEqual([frame.start_time for frame in harness.sent], [1.0, 1.05, 1.25])
        self.assertIsNone(harness.scheduler.next_time)

    def test_repeated_owner_and_idle_slots(self):
        harness = TDMAHarness(
            duration=0.125,
            schedule=FixedTDMASchedule(epoch=1.0, slot_duration=0.125, slots=[1, None, 1, 2]),
        )
        harness.send(3)
        harness.advance(2.0)
        self.assertEqual([frame.start_time for frame in harness.sent], [1.0, 1.25, 1.5])

    def test_changed_bitrate_cannot_overlap_reserved_frames(self):
        manager = ProtocolManager.__new__(ProtocolManager)
        manager._transmitters = {1: SimpleNamespace(get_signal=lambda payload: SimpleNamespace(duration=0.06))}
        sent = []
        manager._send_signal = lambda signal, time: sent.append(signal)
        frame = ScheduledFrame(start_time=1.0, txid=1, payload=b"x", slot_end_time=1.125, duration=0.05)
        with self.assertRaises(ValueError):
            manager._dispatch_frame(frame)
        self.assertEqual(sent, [])

    def test_decimal_slots_use_absolute_time_and_legal_lookahead(self):
        harness = TDMAHarness(
            duration=0.06, lookahead=0.03,
            schedule=FixedTDMASchedule(epoch=0.2, slot_duration=0.1, slots=[1, None, 2]),
        )
        harness.send(20)
        harness.advance(7.0)
        self.assertEqual(len(harness.sent), 20)
        for index, frame in enumerate(harness.sent):
            self.assertEqual(frame.start_time, 0.2 + (index * 3) * 0.1)

    def test_invalid_schedule_rejected(self):
        for fields in (
            {'slots': []}, {'slots': [None]}, {'slot_duration': 0},
            {'slot_duration': float('nan')}, {'epoch': -1}, {'slots': [-1]},
        ):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                FixedTDMASchedule(**({'slot_duration': 0.125, 'slots': [1]} | fields))

    def test_unassigned_sender_rejected(self):
        harness = TDMAHarness(owner=3)
        with self.assertRaises(ValueError):
            harness.component.validate()

    def test_final_advance_is_clipped_without_skipping_pending_event(self):
        federate = SimulationFederate.__new__(SimulationFederate)
        federate.config = SimpleNamespace(update_interval=0.125, max_run_time=5.0)
        federate.time = 4.88
        federate.scheduler = LogicalTimeScheduler()
        self.assertEqual(federate._next_advance_time(), 5.0)
        federate.scheduler.call_at(4.94, lambda: None)
        self.assertEqual(federate._next_advance_time(), 4.94)


if __name__ == '__main__':
    unittest.main()
