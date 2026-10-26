import unittest
from unittest.mock import patch
from types import SimpleNamespace

from scapy.packet import Packet

from sim_env.common import ProtocolType
from sim_env.messages import (
    AirPositionMessage, HeartbeatMessage, MessageType, PositionMessage, TopologyMessage,
)
from sim_env.protocols.common import ReceivedFrame
from sim_env.protocols.base.codec import decode_message, encode_message
from sim_env.protocols.link16 import Link16NetworkConfig, Link16ProtocolComponent
from sim_env.protocols.link16.codec import Link16Codec, Link16Frame, Link16Header
from sim_env.protocols.link16.messages import (
    J00InitialEntry, J22AirPPLI,
    J22ContinuationWord1, J22ExtensionWord0, J22InitialWord,
)
from sim_env.protocols.manager import ProtocolManager
from sim_env.runtime.scheduler import LogicalTimeScheduler


class Link16ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.scheduler = LogicalTimeScheduler()
        self.sent = []
        self.duration_payloads = []
        self.unit = SimpleNamespace(
            alive=True,
            data=SimpleNamespace(uid=1, name='unit1', txids=[10], rxids=[20],
                                 pose=SimpleNamespace(lat=25.5, lon=118.6, alt=1000.0)),
            federate=SimpleNamespace(time=0.0),
            config=SimpleNamespace(lookahead=0.03125),
            team_config=SimpleNamespace(
                link16=Link16NetworkConfig(ntr_uid=1, time_origin=1.0, resources=[
                    dict(tx_uid=1, npg=1, slot_set='A', index=0, rrn=6),
                    dict(tx_uid=1, npg=5, slot_set='B', index=0, rrn=6),
                    dict(tx_uid=2, npg=5, slot_set='B', index=1, rrn=6),
                ]),
                tdma={},
            ),
        )
        self.manager = ProtocolManager(
            self.unit, self.scheduler, lambda signal, time: self.sent.append((signal, time)),
        )

        def transmit_duration(payload):
            self.duration_payloads.append(payload)
            return 1 / 4096

        self.tx = SimpleNamespace(
            id=10, host_uid=1, protocol_type=ProtocolType.Link16,
            get_transmit_duration=transmit_duration,
            get_signal=lambda payload: SimpleNamespace(payload=payload, duration=transmit_duration(payload)),
        )
        self.rx = SimpleNamespace(id=20, host_uid=1, protocol_type=ProtocolType.Link16)
        self.message = HeartbeatMessage(from_uid=1, lon=118.6, lat=25.5, alt=1000.0)

    def assert_heartbeat_close(self, actual, expected):
        self.assertIsInstance(actual, HeartbeatMessage)
        self.assertEqual(actual.message_type, MessageType.Heartbeat)
        self.assertEqual(actual.from_uid, expected.from_uid)
        self.assertAlmostEqual(actual.lat, expected.lat, delta=90 / ((1 << 23) - 2))
        self.assertAlmostEqual(actual.lon, expected.lon, delta=180 / ((1 << 24) - 2))
        self.assertAlmostEqual(actual.alt, expected.alt, delta=0.5)

    def test_heartbeat_uses_j22_binary_payload(self):
        self.assertEqual(decode_message(encode_message(self.message)), self.message)
        link16 = Link16ProtocolComponent(ProtocolType.Link16, self.manager.context)
        payload = link16.encode(self.message)
        self.assertEqual(len(payload), 36)
        frame = Link16Codec.decode(payload)
        self.assertEqual(frame.header.source_track_number, 1)
        self.assertEqual((frame.words[0].label, frame.words[0].sublabel,
                          frame.words[0].message_length_indicator), (2, 2, 2))
        self.assertEqual(frame.words[0].information & ((1 << 15) - 1), 1)
        self.assert_heartbeat_close(link16.decode(payload), self.message)

    def test_main_encode_and_decode_do_not_construct_packets(self):
        link16 = Link16ProtocolComponent(ProtocolType.Link16, self.manager.context)
        expected = Link16Codec.encode(Link16Frame(
            Link16Header(source_track_number=1), (
                J22InitialWord(track_number=1),
                J22ExtensionWord0(latitude_code=5382689, longitude_code=13915767, altitude_code=2000),
                J22ContinuationWord1(),
            ),
        ))
        with patch.object(Packet, '__init__', side_effect=AssertionError('Packet constructed')):
            payload = link16.encode(self.message)
            decoded = link16.decode(payload)
        self.assertEqual(payload, expected)
        self.assert_heartbeat_close(decoded, self.message)

    def test_transmitter_identity_is_separate_from_reported_identity(self):
        link16 = Link16ProtocolComponent(ProtocolType.Link16, self.manager.context)
        message = self.message.model_copy(update={'from_uid': 9})
        payload = link16.encode(message)
        frame = Link16Codec.decode(payload)
        self.assertEqual(frame.header.source_track_number, 1)
        self.assertEqual(frame.words[0].information & ((1 << 15) - 1), 9)
        self.assert_heartbeat_close(link16.decode(payload), message)

    def test_invalid_known_message_is_not_silently_ignored(self):
        link16 = Link16ProtocolComponent(ProtocolType.Link16, self.manager.context)
        for changes in (
            {'from_uid': -1}, {'from_uid': 1 << 15},
            {'lat': -90.1}, {'lat': 90.1}, {'lon': -180.1}, {'lon': 180.1},
            {'alt': -1000.1}, {'alt': 64534.1},
            {'lat': float('nan')}, {'lon': float('inf')}, {'alt': float('-inf')},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                link16.encode(self.message.model_copy(update=changes))
        self.assertEqual(len(link16.encode(self.message)), 36)

    def test_coordinate_endpoints_and_altitude_boundaries(self):
        link16 = Link16ProtocolComponent(ProtocolType.Link16, self.manager.context)
        for lat, lon, alt, expected_codes in (
            (-90.0, -180.0, -1000.0, (0, 0, 0)),
            (90.0, 180.0, 64534.0, ((1 << 23) - 2, (1 << 24) - 2, 65534)),
        ):
            with self.subTest(lat=lat, lon=lon, alt=alt):
                message = self.message.model_copy(update={'lat': lat, 'lon': lon, 'alt': alt})
                payload = link16.encode(message)
                _, fields = Link16Codec.decode_message(payload)
                extension = fields['message']['extension']
                self.assertEqual((extension['latitude_code'], extension['longitude_code'],
                                  extension['altitude_code']), expected_codes)
                self.assert_heartbeat_close(link16.decode(payload), message)

    def test_position_roundtrip_stays_within_quantization_error(self):
        link16 = Link16ProtocolComponent(ProtocolType.Link16, self.manager.context)
        for lat, lon, alt in ((31.2304, 121.4737, 1234.4), (-33.8688, -151.2093, -432.6)):
            with self.subTest(lat=lat, lon=lon, alt=alt):
                message = self.message.model_copy(update={'lat': lat, 'lon': lon, 'alt': alt})
                self.assert_heartbeat_close(link16.decode(link16.encode(message)), message)

    def test_unknown_types_log_once_per_message_type(self):
        link16 = Link16ProtocolComponent(ProtocolType.Link16, self.manager.context)
        position = PositionMessage(from_uid=1, lat=25.5, lon=118.6, alt=1000.0)
        air_position = AirPositionMessage(from_uid=1, lat=25.5, lon=118.6, alt=1000.0)
        with self.assertLogs('sim_env.protocols.link16', level='ERROR') as logged:
            for message in (TopologyMessage(), TopologyMessage(), position, air_position, position):
                self.assertIsNone(link16.encode(message))
        self.assertEqual(len(logged.records), 2)
        self.assertIn('Topology', logged.records[0].getMessage())
        self.assertIn('AlleyPosition', logged.records[1].getMessage())
        link16.reset()
        with self.assertNoLogs('sim_env.protocols.link16', level='ERROR'):
            self.assertIsNone(link16.encode(TopologyMessage()))
            self.assertIsNone(link16.encode(air_position))
            self.assertEqual(len(link16.encode(self.message)), 36)

    def test_unwrapped_component_does_not_submit_ignored_messages(self):
        link16 = Link16ProtocolComponent(ProtocolType.Link16, self.manager.context)
        link16.txids.add(10)
        with self.assertLogs('sim_env.protocols.link16', level='ERROR') as logged:
            for _ in range(3):
                link16.schedule_message(TopologyMessage(), 10, 0.03125)
        self.assertEqual(len(logged.records), 1)
        self.assertEqual(self.sent, [])
        self.assertIsNone(self.scheduler.next_time)

    def test_ignored_messages_do_not_consume_tdma_capacity(self):
        self.manager.add_transmitter(self.tx)
        self.manager.add_receiver(self.rx)
        self.manager.start()
        with self.assertLogs('sim_env.protocols.link16', level='ERROR') as logged:
            self.manager.send(TopologyMessage(), 10, 0.03125)
            self.assertEqual(self.sent, [])
            self.assertEqual(self.duration_payloads, [])
            self.manager.send(self.message, 10, 0.03125)
            for _ in range(3):
                self.manager.send(TopologyMessage(), 10, 0.03125)
        self.assertEqual(len(logged.records), 1)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(len(self.duration_payloads), 1)
        self.manager.send(self.message, 10, 0.03125)
        self.assertEqual([time for _, time in self.sent], [1.0078125, 13.0078125])
        self.assertEqual(len(self.duration_payloads), 2)
        self.assertEqual(self.scheduler.next_time, 0.0)

    def test_radio_registration_tdma_send_and_receive(self):
        self.manager.add_transmitter(self.tx)
        self.manager.add_receiver(self.rx)
        self.manager.validate()
        self.manager.start()
        self.assertTrue(self.manager.ready)
        component = self.manager.tx_components[10]
        self.assertIs(component, self.manager.rx_components[20])
        self.assertIsInstance(component, Link16ProtocolComponent)
        self.assertEqual(component.protocol_type, ProtocolType.Link16)
        self.manager.send(self.message, 10, 0.03125)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.unit.federate.time, 0.0)
        self.assertEqual(self.scheduler.next_time, 0.0)
        signal, start_time = self.sent[0]
        self.assertEqual(len(signal.payload), 36)
        self.assertEqual(start_time, 1.0078125)
        received = []
        self.manager.bind_message(MessageType.Heartbeat, lambda message, frame: received.append(message))
        self.manager.receive(ReceivedFrame(
            receive_time=1.0625, from_uid=1, from_txid=10,
            receive_uid=1, receive_rxid=20, payload=signal.payload,
        ))
        self.assertEqual(received, [])
        self.assertEqual(component.participants, {})  # Loopback PPLI is consumed.

    def test_ntr_startup_submits_entry_and_ppli_without_constructing_packets(self):
        self.manager.add_transmitter(self.tx)
        self.manager.add_receiver(self.rx)
        self.manager.start()
        with patch.object(Packet, '__init__', side_effect=AssertionError('Packet constructed')):
            self.scheduler.run_due(0.0)
        self.assertEqual([Link16Codec.identify_message(signal.payload) for signal, _ in self.sent],
                         [J00InitialEntry, J22AirPPLI])
        self.assertEqual([time for _, time in self.sent], [1.0, 1.0078125])
        self.assertEqual([len(signal.payload) for signal, _ in self.sent], [26, 36])

    def test_manager_clock_controls_tdma_without_changing_rti_time(self):
        self.manager.add_transmitter(self.tx)
        self.manager.add_receiver(self.rx)
        self.manager.start()
        component = self.manager.tx_components[10]
        self.assertIs(component.context.clock, self.manager.clock)
        self.manager.clock.set_time(0.125)
        self.manager.send(self.message, 10, 0.03125)
        self.assertEqual(self.sent[0][1], 0.8828125)
        self.assertEqual(self.manager.clock.time, 0.125)
        self.assertEqual(self.unit.federate.time, 0.0)
        self.assertEqual(self.manager.context.time, 0.0)
        self.assertEqual(self.scheduler.next_time, 0.0)

    def test_incomplete_position_is_not_delivered_as_heartbeat(self):
        self.manager.add_transmitter(self.tx)
        self.manager.add_receiver(self.rx)
        self.manager.start()
        received = []
        self.manager.bind_message(MessageType.Heartbeat, lambda message, frame: received.append(message))
        payload = Link16Codec.encode_message(J22AirPPLI,
            header={'source_track_number': 1}, message={'initial': {'track_number': 1}})
        with self.assertLogs('sim_env.protocols.link16', level='WARNING'):
            self.manager.receive(ReceivedFrame(
                receive_time=1.0625, from_uid=1, from_txid=10,
                receive_uid=1, receive_rxid=20, payload=payload,
            ))
        self.assertEqual(received, [])

    def test_partial_position_is_not_delivered_as_heartbeat(self):
        link16 = Link16ProtocolComponent(ProtocolType.Link16, self.manager.context)
        payload = Link16Codec.encode_message(J22AirPPLI, header={}, message={
            'initial': {'track_number': 1}, 'extension': {'latitude_code': ((1 << 23) - 2) // 2},
        })
        with self.assertLogs('sim_env.protocols.link16', level='WARNING'):
            self.assertIsNone(link16.decode(payload))

    def test_link16_requires_local_resources_in_the_network_plan(self):
        self.unit.data.uid = self.tx.host_uid = self.rx.host_uid = 3
        with self.assertRaisesRegex(ValueError, 'resource'):
            self.manager.add_transmitter(self.tx)
        self.assertFalse(self.manager.ready)

    def test_business_and_entry_choose_different_resources_without_blocking_each_other(self):
        self.manager.add_transmitter(self.tx)
        self.manager.add_receiver(self.rx)
        self.manager.start()
        self.manager.send(self.message, 10, 10.0)
        self.scheduler.run_due(0.0)
        entries = [(signal, time) for signal, time in self.sent
                   if Link16Codec.identify_message(signal.payload) is J00InitialEntry]
        self.assertEqual([time for _, time in entries], [1.0])
        self.assertEqual(len(entries), 1)  # One project J0.0 per entry opportunity.

    def test_entry_is_encoded_once_at_its_reserved_time(self):
        self.manager.add_transmitter(self.tx)
        self.manager.add_receiver(self.rx)
        self.manager.start()
        component = self.manager.components[ProtocolType.Link16]
        with patch.object(Link16Codec, 'encode_message', wraps=Link16Codec.encode_message) as encode:
            component._publish_entry()
        self.assertEqual(encode.call_count, 1)
        signal, start = self.sent[0]
        self.assertEqual(start, 1.0)
        _, fields = Link16Codec.decode_message(signal.payload)
        self.assertEqual(fields['message']['extension']['network_time_seconds'], 1)

    def test_entry_encoding_failure_does_not_consume_a_slot(self):
        self.manager.add_transmitter(self.tx)
        self.manager.add_receiver(self.rx)
        self.manager.start()
        component = self.manager.components[ProtocolType.Link16]
        with patch.object(Link16Codec, 'encode_message', side_effect=ValueError('invalid field')):
            with self.assertRaisesRegex(ValueError, 'invalid field'):
                component._publish_entry()
        self.assertEqual(self.sent, [])
        component._publish_entry()
        self.assertEqual(self.sent[0][1], 1.0)

    def test_component_rejects_unsupported_local_resource_plans(self):
        plan = self.unit.team_config.link16
        extra = plan.resources[1].model_copy(update={'slot_set': 'C'})
        for resources, timeout, error in (
            ([plan.resources[0], plan.resources[2]], 60.0, 'PPLI'),
            ([*plan.resources, extra], 60.0, 'single resource'),
            (plan.resources, 12.0, 'participant_timeout'),
        ):
            with self.subTest(error=error):
                self.unit.team_config.link16 = Link16NetworkConfig(
                    ntr_uid=1, resources=resources, participant_timeout=timeout,
                )
                with self.assertRaisesRegex(ValueError, error):
                    Link16ProtocolComponent(ProtocolType.Link16, self.manager.context)

    def test_physical_duration_failure_does_not_consume_a_slot(self):
        self.manager.add_transmitter(self.tx)
        self.manager.add_receiver(self.rx)
        self.manager.start()
        get_signal = self.tx.get_signal
        self.tx.get_signal = lambda payload: SimpleNamespace(payload=payload, duration=1.0)
        with self.assertRaisesRegex(ValueError, 'slot end'):
            self.manager.send(self.message, 10, 0.03125)
        self.assertEqual(self.sent, [])
        self.tx.get_signal = get_signal
        self.manager.send(self.message, 10, 0.03125)
        self.assertEqual(self.sent[0][1], 1.0078125)

    def test_reset_does_not_reuse_an_already_submitted_slot(self):
        self.manager.add_transmitter(self.tx)
        self.manager.add_receiver(self.rx)
        self.manager.start()
        self.manager.send(self.message, 10, 0.03125)
        self.manager.reset()
        self.manager.start()
        self.manager.send(self.message, 10, 0.03125)
        self.assertEqual([time for _, time in self.sent], [1.0078125, 13.0078125])

    def test_link16_requires_explicit_network_configuration(self):
        self.unit.team_config.link16 = None
        with self.assertRaisesRegex(ValueError, 'network configuration'):
            self.manager.add_transmitter(self.tx)
        self.assertFalse(self.manager.ready)


if __name__ == '__main__':
    unittest.main()
