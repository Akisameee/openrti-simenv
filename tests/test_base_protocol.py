import json
import unittest
from enum import Enum
from types import SimpleNamespace

from sim_env.common import ProtocolType, Team
from sim_env.messages import PositionMessage, TopologyMessage
from sim_env.protocols.common import ProtocolComponent, ProtocolContext, ReceivedFrame, ScheduledFrame
from sim_env.protocols.clock import ProtocolClock
from sim_env.protocols.base import BaseProtocolComponent
from sim_env.protocols.base.codec import decode_frame
from sim_env.protocols.manager import ProtocolManager
from sim_env.runtime.scheduler import LogicalTimeScheduler
from sim_env.radios import FrequencyBand
from sim_env.units import UnitType


class BaseProtocolTests(unittest.TestCase):
    def test_existing_wire_format_and_direct_scheduling_are_preserved(self):
        frames, messages = [], []
        unit = SimpleNamespace(
            data=SimpleNamespace(uid=1, name='unit1', team=Team.Red, type=UnitType.Comm,
                                 txids=[10], rxids=[20]),
            alive=True, config=SimpleNamespace(max_comm_range=10000, update_interval=0.125),
            team_config=SimpleNamespace(networking_freq_band=FrequencyBand.empty(), heartbeat_interval=5.0),
        )
        context = ProtocolContext(
            time_provider=lambda: 0.0,
            lookahead_provider=lambda: 0.001,
            scheduler=LogicalTimeScheduler(),
            unit=unit,
            clock=ProtocolClock(lambda: 0.0),
            message_sender=lambda message, txid, time: None,
            bytes_sender=lambda payload, txid, time: None,
            frame_scheduler=frames.append,
            message_deliverer=lambda message, frame: messages.append(message),
            transmit_duration=lambda txid, payload: 0.01,
        )
        component = BaseProtocolComponent(ProtocolType.Base, context)
        component.txids.add(10)
        component.rxids.add(20)
        component.start()
        topology = TopologyMessage()
        component.schedule_message(topology, 10, 0.001)
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0].start_time, 0.001)
        self.assertEqual(frames[0].txid, 10)
        self.assertEqual(json.loads(frames[0].payload), {
            'message_type': 'Topology', 'payload': topology.model_dump(mode='json'),
        })
        self.assertEqual(decode_frame(frames[0].payload), topology)
        position = PositionMessage(from_uid=1, lon=118.6, lat=25.5, alt=1000.0)
        component.receive(ReceivedFrame(
            receive_time=0.01, from_uid=1, from_txid=10,
            receive_uid=2, receive_rxid=20, payload=component.encode(position),
        ))
        self.assertEqual(messages, [position])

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

    def test_components_define_their_own_state_enum_and_transition_hook(self):
        class State(Enum):
            COLD = 'cold'
            HOT = 'hot'

        class StatefulProtocol(ProtocolComponent):
            def __init__(self):
                super().__init__(ProtocolType.Base, SimpleNamespace(owner=1, time=0.5),
                                 initial_state=State.COLD)
                self.transitions = []

            def _on_state_changed(self, old_state, new_state):
                self.transitions.append((old_state, new_state))

            def encode(self, message):
                return b''

            def receive(self, frame):
                pass

        component = StatefulProtocol()
        self.assertIs(component.state, State.COLD)
        with self.assertLogs('sim_env.protocols.common', level='INFO') as logs:
            component._set_state(State.HOT)
            component._set_state(State.HOT)
        self.assertEqual(component.transitions, [(State.COLD, State.HOT)])
        self.assertEqual(len(logs.output), 1)
        self.assertIn('COLD -> HOT', logs.output[0])
        with self.assertRaises(TypeError):
            component._set_state(ProtocolType.Base)
        with self.assertRaises(AttributeError):
            component.state = State.COLD
        self.assertIs(component.state, State.HOT)


if __name__ == '__main__':
    unittest.main()
