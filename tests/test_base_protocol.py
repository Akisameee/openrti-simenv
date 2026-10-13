import json
import unittest
from types import SimpleNamespace

from sim_env.base import ProtocolType
from sim_env.messages import HeartbeatMessage
from sim_env.protocols.base import ProtocolContext, ReceivedFrame, ScheduledFrame
from sim_env.protocols.baseline import BaseProtocolComponent
from sim_env.protocols.manager import ProtocolManager
from sim_env.runtime.scheduler import LogicalTimeScheduler


class BaseProtocolTests(unittest.TestCase):
    def test_existing_wire_format_and_direct_scheduling_are_preserved(self):
        frames, messages = [], []
        context = ProtocolContext(
            time_provider=lambda: 0.0,
            lookahead_provider=lambda: 0.001,
            scheduler=LogicalTimeScheduler(),
            owner=1,
            frame_scheduler=frames.append,
            message_deliverer=lambda message, frame: messages.append(message),
        )
        component = BaseProtocolComponent(ProtocolType.Base, context)
        component.txids.add(10)
        component.rxids.add(20)
        heartbeat = HeartbeatMessage(from_uid=1, lon=118.6, lat=25.5, alt=1000.0)
        component.schedule_message(heartbeat, 10, 0.001)
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0].start_time, 0.001)
        self.assertEqual(frames[0].txid, 10)
        self.assertEqual(json.loads(frames[0].payload), {
            'message_type': 'Heartbeat', 'payload': heartbeat.model_dump(mode='json'),
        })
        component.receive(ReceivedFrame(
            receive_time=0.01, from_uid=1, from_txid=10,
            receive_uid=2, receive_rxid=20, payload=frames[0].payload,
        ))
        self.assertEqual(messages, [heartbeat])

    def test_manager_submits_future_frame_without_scheduler_event(self):
        manager = ProtocolManager.__new__(ProtocolManager)
        manager.context = SimpleNamespace(time=0.25, lookahead=0.001)
        manager.scheduler = LogicalTimeScheduler()
        manager.unit = SimpleNamespace(data=SimpleNamespace(uid=1))
        manager._transmitters = {10: SimpleNamespace(
            get_signal=lambda payload: SimpleNamespace(payload=payload, duration=0.01),
        )}
        sent = []
        manager._send_signal = lambda signal, time: sent.append((signal, time))
        manager._schedule_frame(ScheduledFrame(start_time=1.0, txid=10, payload=b"x"))
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][1], 1.0)
        self.assertIsNone(manager.scheduler.next_time)

    def test_manager_rejects_frame_before_lookahead(self):
        manager = ProtocolManager.__new__(ProtocolManager)
        manager.context = SimpleNamespace(time=0.25, lookahead=0.001)
        with self.assertRaisesRegex(ValueError, 'violates lookahead'):
            manager._schedule_frame(ScheduledFrame(start_time=0.25, txid=10, payload=b"x"))

    def test_unimplemented_protocols_do_not_fall_back_to_base(self):
        manager = ProtocolManager.__new__(ProtocolManager)
        manager.components = {}
        for protocol in (ProtocolType.Unknown, ProtocolType.Converter, ProtocolType.Link11):
            with self.subTest(protocol=protocol), self.assertRaisesRegex(ValueError, 'Unsupported protocol type'):
                manager._get_component(protocol)


if __name__ == '__main__':
    unittest.main()
