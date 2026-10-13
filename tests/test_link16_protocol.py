import unittest
from types import SimpleNamespace

from sim_env.base import ProtocolType
from sim_env.messages import HeartbeatMessage, MessageType
from sim_env.protocols.base import ReceivedFrame
from sim_env.protocols.baseline import BaseProtocolComponent
from sim_env.protocols.link16 import Link16ProtocolComponent
from sim_env.protocols.manager import ProtocolManager
from sim_env.protocols.tdma import FixedTDMAProtocolComponent, FixedTDMASchedule
from sim_env.runtime.scheduler import LogicalTimeScheduler


class Link16ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.scheduler = LogicalTimeScheduler()
        self.sent = []
        self.unit = SimpleNamespace(
            data=SimpleNamespace(uid=1, name='unit1', txids=[10], rxids=[20]),
            federate=SimpleNamespace(time=0.0),
            config=SimpleNamespace(lookahead=0.03125),
            team_config=SimpleNamespace(tdma={ProtocolType.Link16: FixedTDMASchedule(
                epoch=1.0, slot_duration=0.125, slots=[1, 2],
            )}),
        )
        self.manager = ProtocolManager(
            self.unit, self.scheduler, lambda signal, time: self.sent.append((signal, time)),
        )
        self.tx = SimpleNamespace(
            id=10, host_uid=1, protocol_type=ProtocolType.Link16,
            get_transmit_duration=lambda payload: 0.0625,
            get_signal=lambda payload: SimpleNamespace(payload=payload, duration=0.0625),
        )
        self.rx = SimpleNamespace(id=20, host_uid=1, protocol_type=ProtocolType.Link16)
        self.message = HeartbeatMessage(from_uid=1, lon=118.6, lat=25.5, alt=1000.0)

    def test_shared_codec_preserves_base_wire_format(self):
        base = BaseProtocolComponent(ProtocolType.Base, self.manager.context)
        link16 = Link16ProtocolComponent(ProtocolType.Link16, self.manager.context)
        self.assertEqual(link16.encode(self.message), base.encode(self.message))
        self.assertEqual(link16.decode(base.encode(self.message)), self.message)
        self.assertEqual(base.decode(link16.encode(self.message)), self.message)

    def test_radio_registration_tdma_send_and_receive(self):
        self.manager.add_transmitter(self.tx)
        self.manager.add_receiver(self.rx)
        self.manager.validate()
        self.assertTrue(self.manager.ready)
        component = self.manager.tx_components[10]
        self.assertIs(component, self.manager.rx_components[20])
        self.assertIsInstance(component, FixedTDMAProtocolComponent)
        self.assertIsInstance(component.codec, Link16ProtocolComponent)
        self.assertEqual(component.protocol_type, ProtocolType.Link16)
        self.manager.send(self.message, 10, 0.03125)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.unit.federate.time, 0.0)
        self.assertIsNone(self.scheduler.next_time)
        signal, start_time = self.sent[0]
        self.assertEqual(start_time, 1.0)
        received = []
        self.manager.bind_message(MessageType.Heartbeat, lambda message, frame: received.append(message))
        self.manager.receive(ReceivedFrame(
            receive_time=1.0625, from_uid=1, from_txid=10,
            receive_uid=1, receive_rxid=20, payload=signal.payload,
        ))
        self.assertEqual(received, [self.message])

    def test_link16_requires_tdma_schedule(self):
        self.unit.team_config.tdma.clear()
        with self.assertRaisesRegex(ValueError, 'Link16 requires a fixed TDMA schedule'):
            self.manager.add_transmitter(self.tx)
        self.assertFalse(self.manager.ready)


if __name__ == '__main__':
    unittest.main()
