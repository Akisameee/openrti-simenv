import json
import unittest
from enum import Enum
from types import SimpleNamespace
from typing import ClassVar

from simpy import Environment

from sim_env.common import ProtocolType, Team
from sim_env.messages import TopologyMessage
from sim_env.protocols.common import ProtocolComponent, ScheduledFrame
from sim_env.protocols.base.codec import decode_frame
from sim_env.protocols.manager import ProtocolManager
from sim_env.radios import FrequencyBand
from sim_env.units import UnitType


class BaseProtocolTests(unittest.TestCase):
    def test_existing_wire_format_and_direct_scheduling_are_preserved(self):
        frames = []
        unit = SimpleNamespace(
            data=SimpleNamespace(uid=1, name='unit1', team=Team.Red, type=UnitType.Comm,
                                 txids=[10], rxids=[20], protocol_types=[ProtocolType.Base]),
            alive=True,
            federate=SimpleNamespace(time=0.0),
            config=SimpleNamespace(max_comm_range=10000, update_interval=0.125, lookahead=0.001),
            team_config=SimpleNamespace(networking_freq_band=FrequencyBand.empty(), heartbeat_interval=5.0),
        )
        manager = ProtocolManager(unit, Environment(), lambda signal, time: None)
        manager.schedule_frame = frames.append
        component = manager.components[ProtocolType.Base]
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

    def test_manager_submits_future_frame_without_scheduler_event(self):
        manager = ProtocolManager.__new__(ProtocolManager)
        manager.unit = SimpleNamespace(
            data=SimpleNamespace(uid=1),
            federate=SimpleNamespace(time=0.25),
            config=SimpleNamespace(lookahead=0.001),
        )
        manager.env = Environment()
        manager._transmitters = {10: SimpleNamespace(
            get_signal=lambda payload: SimpleNamespace(payload=payload, duration=0.01),
        )}
        sent = []
        manager._send_signal = lambda signal, time: sent.append((signal, time))
        signal = manager.schedule_frame(ScheduledFrame(start_time=1.0, txid=10, payload=b"x"))
        self.assertEqual(len(sent), 1)
        self.assertIs(signal, sent[0][0])
        self.assertEqual(signal.duration, 0.01)
        self.assertEqual(sent[0][1], 1.0)
        self.assertEqual(manager.env.peek(), float('inf'))

    def test_manager_skips_unavailable_transmitter(self):
        unit = SimpleNamespace(
            data=SimpleNamespace(name='unit1', txids=[10], protocol_types=[]),
            federate=SimpleNamespace(time=0.25),
            config=SimpleNamespace(lookahead=0.001),
        )
        manager = ProtocolManager(unit, Environment(), lambda signal, time: self.fail('unexpected send'))
        with self.assertLogs(level='WARNING'):
            signal = manager.schedule_frame(ScheduledFrame(start_time=1.0, txid=10, payload=b'x'))
        self.assertIsNone(signal)

    def test_manager_rejects_frame_before_lookahead(self):
        manager = ProtocolManager.__new__(ProtocolManager)
        manager.unit = SimpleNamespace(
            federate=SimpleNamespace(time=0.25),
            config=SimpleNamespace(lookahead=0.001),
        )
        with self.assertRaisesRegex(ValueError, 'violates lookahead'):
            manager.schedule_frame(ScheduledFrame(start_time=0.25, txid=10, payload=b"x"))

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
            protocol_type: ClassVar[ProtocolType] = ProtocolType.Base

            def __init__(self):
                super().__init__(SimpleNamespace(owner=1, time=0.5), initial_state=State.COLD)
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
