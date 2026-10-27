import unittest
from unittest.mock import patch
from types import SimpleNamespace

from scapy.packet import Packet

from sim_env.common import ProtocolType
from sim_env.messages import (
    AirPositionMessage, MessageType, PositionMessage, TopologyMessage,
)
from sim_env.protocols.common import ReceivedFrame
from sim_env.protocols.link16 import Link16NetworkConfig, Link16ProtocolComponent, Link16State
from sim_env.protocols.link16.codec import Link16Codec, Link16Frame, Link16Header
from sim_env.protocols.link16.messages import (
    J00InitialEntry, J02NetworkTimeUpdate, J22AirPPLI,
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

    def send_ppli(self, start_time=0.03125):
        component = self.manager.components[ProtocolType.Link16]
        component._schedule_payload(J22AirPPLI, component._encode_air_ppli(), 10, start_time)

    def test_ppli_uses_local_identity_and_position_without_application_messages(self):
        link16 = Link16ProtocolComponent(ProtocolType.Link16, self.manager.context)
        payload = link16._encode_air_ppli()
        self.assertEqual(len(payload), 36)
        message_type, fields = Link16Codec.decode_message(payload)
        self.assertIs(message_type, J22AirPPLI)
        self.assertEqual(fields['header']['source_track_number'], 1)
        self.assertEqual(fields['message']['initial']['track_number'], 1)
        self.unit.data.pose.alt = 2000
        _, fields = Link16Codec.decode_message(link16._encode_air_ppli())
        self.assertEqual(fields['message']['extension']['altitude_code'], 3000)

    def test_main_encode_and_receive_do_not_construct_packets(self):
        link16 = Link16ProtocolComponent(ProtocolType.Link16, self.manager.context)
        expected = Link16Codec.encode(Link16Frame(
            Link16Header(source_track_number=1), (
                J22InitialWord(track_number=1),
                J22ExtensionWord0(latitude_code=5382689, longitude_code=13915767, altitude_code=2000),
                J22ContinuationWord1(),
            ),
        ))
        with patch.object(Packet, '__init__', side_effect=AssertionError('Packet constructed')):
            payload = link16._encode_air_ppli()
            _, fields = Link16Codec.decode_message(payload)
            fields['message']['initial']['track_number'] = 2
            link16._receive_ppli(2, fields['message'], 0.25)
        self.assertEqual(payload, expected)
        record = link16.participants[2]
        self.assertAlmostEqual(record.lat, 25.5, delta=0.00002)
        self.assertAlmostEqual(record.lon, 118.6, delta=0.00003)
        self.assertEqual(record.alt, 1000)
        self.assertEqual(record.last_received, 0.25)

    def test_invalid_local_position_is_not_silently_ignored(self):
        link16 = Link16ProtocolComponent(ProtocolType.Link16, self.manager.context)
        for changes in (
            {'lat': -90.1}, {'lat': 90.1}, {'lon': -180.1}, {'lon': 180.1},
            {'alt': -1000.1}, {'alt': 64534.1},
            {'lat': float('nan')}, {'lon': float('inf')}, {'alt': float('-inf')},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.unit.data.pose = SimpleNamespace(**(dict(lat=25.5, lon=118.6, alt=1000) | changes))
                link16._encode_air_ppli()

    def test_coordinate_endpoints_and_altitude_boundaries(self):
        link16 = Link16ProtocolComponent(ProtocolType.Link16, self.manager.context)
        for lat, lon, alt, expected_codes in (
            (-90.0, -180.0, -1000.0, (0, 0, 0)),
            (90.0, 180.0, 64534.0, ((1 << 23) - 2, (1 << 24) - 2, 65534)),
        ):
            with self.subTest(lat=lat, lon=lon, alt=alt):
                self.unit.data.pose = SimpleNamespace(lat=lat, lon=lon, alt=alt)
                _, fields = Link16Codec.decode_message(link16._encode_air_ppli())
                extension = fields['message']['extension']
                self.assertEqual((extension['latitude_code'], extension['longitude_code'],
                                  extension['altitude_code']), expected_codes)

    def test_position_roundtrip_stays_within_quantization_error(self):
        link16 = Link16ProtocolComponent(ProtocolType.Link16, self.manager.context)
        for lat, lon, alt in ((31.2304, 121.4737, 1234.4), (-33.8688, -151.2093, -432.6)):
            with self.subTest(lat=lat, lon=lon, alt=alt):
                self.unit.data.pose = SimpleNamespace(lat=lat, lon=lon, alt=alt)
                _, fields = Link16Codec.decode_message(link16._encode_air_ppli())
                fields['message']['initial']['track_number'] = 2
                link16._receive_ppli(2, fields['message'], 0)
                record = link16.participants[2]
                self.assertAlmostEqual(record.lat, lat, delta=90 / ((1 << 23) - 2))
                self.assertAlmostEqual(record.lon, lon, delta=180 / ((1 << 24) - 2))
                self.assertAlmostEqual(record.alt, alt, delta=0.5)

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
            self.assertEqual(len(link16._encode_air_ppli()), 36)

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
            self.send_ppli()
            for _ in range(3):
                self.manager.send(TopologyMessage(), 10, 0.03125)
        self.assertEqual(len(logged.records), 1)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(len(self.duration_payloads), 1)
        self.send_ppli()
        self.assertEqual([time for _, time in self.sent], [1.0078125, 13.0078125])
        self.assertEqual(len(self.duration_payloads), 2)
        self.assertEqual(self.scheduler.next_time, 0.0)

    def test_bytes_and_encoded_application_messages_share_link16_slots(self):
        self.manager.add_transmitter(self.tx)
        self.manager.add_receiver(self.rx)
        self.manager.start()
        component = self.manager.components[ProtocolType.Link16]
        payload = component._encode_air_ppli()
        with patch.object(Link16Codec, 'decode_message', side_effect=AssertionError('full decode')):
            self.manager.context.send_bytes(payload, 10, 0.03125)
            # 模拟未来业务映射返回 J2.2，验证公共 send 也不能绕过选槽。
            with patch.object(component, 'encode', return_value=payload):
                self.manager.send(TopologyMessage(), 10, 0.03125)
        self.assertEqual([time for _, time in self.sent], [1.0078125, 13.0078125])
        self.assertTrue(all(signal.payload == payload for signal, _ in self.sent))

    def test_bytes_cannot_transmit_before_entry(self):
        self.manager.add_transmitter(self.tx)
        self.manager.add_receiver(self.rx)
        component = self.manager.components[ProtocolType.Link16]
        payload = component._encode_air_ppli()
        for state in (Link16State.STOPPED, Link16State.WAITING_ENTRY):
            with self.subTest(state=state):
                component._set_state(state)
                with self.assertRaisesRegex(RuntimeError, 'ACTIVE'):
                    self.manager.context.send_bytes(payload, 10, 0.03125)
        self.assertEqual(self.sent, [])

    def test_bytes_reject_external_slot_end_and_unconfigured_radio(self):
        self.manager.add_transmitter(self.tx)
        self.manager.add_receiver(self.rx)
        self.manager.start()
        component = self.manager.components[ProtocolType.Link16]
        payload = component._encode_air_ppli()
        with self.assertRaisesRegex(ValueError, 'slot_end_time'):
            component._schedule_bytes(payload, 10, 0.03125, slot_end_time=2.0)
        component.txids.add(11)
        with self.assertRaisesRegex(ValueError, 'no configured network resources'):
            component._schedule_bytes(payload, 11, 0.03125)
        self.assertEqual(self.sent, [])
        self.manager.context.send_bytes(payload, 10, 0.03125)
        self.assertEqual(self.sent[0][1], 1.0078125)

    def test_bytes_reject_incomplete_frame_without_reserving_a_slot(self):
        self.manager.add_transmitter(self.tx)
        self.manager.add_receiver(self.rx)
        self.manager.start()
        component = self.manager.components[ProtocolType.Link16]
        payload = component._encode_air_ppli()
        with self.assertRaisesRegex(ValueError, 'frame length'):
            self.manager.context.send_bytes(payload[:-1], 10, 0.03125)
        self.assertEqual(self.sent, [])
        self.manager.context.send_bytes(payload, 10, 0.03125)
        self.assertEqual(self.sent[0][1], 1.0078125)

    def test_bytes_require_a_transmit_resource_for_the_message_type(self):
        self.manager.add_transmitter(self.tx)
        self.manager.add_receiver(self.rx)
        self.manager.start()
        payload = Link16Codec.encode_message(J02NetworkTimeUpdate, header={}, message={})
        with self.assertRaisesRegex(ValueError, 'no unique resource'):
            self.manager.context.send_bytes(payload, 10, 0.03125)
        self.assertEqual(self.sent, [])
        self.send_ppli()
        self.assertEqual(self.sent[0][1], 1.0078125)

    def test_state_transitions_stop_and_restore_all_ntr_tasks(self):
        self.manager.add_transmitter(self.tx)
        self.manager.add_receiver(self.rx)
        self.manager.start()
        component = self.manager.components[ProtocolType.Link16]
        component._set_state(Link16State.WAITING_ENTRY)
        self.assertIsNone(self.scheduler.next_time)
        component._set_state(Link16State.ACTIVE)
        component._set_state(Link16State.ACTIVE)
        self.manager.start()
        self.scheduler.run_due(0.0)
        self.assertEqual([Link16Codec.identify_message(signal.payload) for signal, _ in self.sent],
                         [J00InitialEntry, J22AirPPLI])
        self.assertEqual(self.scheduler.next_time, 12.0)
        component._set_state(Link16State.WAITING_ENTRY)
        self.assertIsNone(self.scheduler.next_time)
        component._set_state(Link16State.ACTIVE)
        self.scheduler.run_due(0.0)
        self.assertEqual([Link16Codec.identify_message(signal.payload) for signal, _ in self.sent],
                         [J00InitialEntry, J22AirPPLI, J00InitialEntry, J22AirPPLI])
        self.assertEqual([time for _, time in self.sent],
                         [1.0, 1.0078125, 13.0, 13.0078125])
        self.manager.reset()
        self.assertIsNone(self.scheduler.next_time)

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
        self.send_ppli()
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.unit.federate.time, 0.0)
        self.assertEqual(self.scheduler.next_time, 0.0)
        signal, start_time = self.sent[0]
        self.assertEqual(len(signal.payload), 36)
        self.assertEqual(start_time, 1.0078125)
        received = []
        self.manager.bind_message(MessageType.AlleyPosition, lambda message, frame: received.append(message))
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
        self.send_ppli()
        self.assertEqual(self.sent[0][1], 0.8828125)
        self.assertEqual(self.manager.clock.time, 0.125)
        self.assertEqual(self.unit.federate.time, 0.0)
        self.assertEqual(self.manager.context.time, 0.0)
        self.assertEqual(self.scheduler.next_time, 0.0)

    def test_incomplete_ppli_does_not_update_participants(self):
        self.manager.add_transmitter(self.tx)
        self.manager.add_receiver(self.rx)
        self.manager.start()
        received = []
        self.manager.bind_message(MessageType.AlleyPosition, lambda message, frame: received.append(message))
        payload = Link16Codec.encode_message(J22AirPPLI,
            header={'source_track_number': 1}, message={'initial': {'track_number': 1}})
        with self.assertLogs('sim_env.protocols.link16', level='WARNING'):
            self.manager.receive(ReceivedFrame(
                receive_time=1.0625, from_uid=1, from_txid=10,
                receive_uid=1, receive_rxid=20, payload=payload,
            ))
        self.assertEqual(received, [])

    def test_partial_ppli_does_not_update_participants(self):
        link16 = Link16ProtocolComponent(ProtocolType.Link16, self.manager.context)
        payload = Link16Codec.encode_message(J22AirPPLI, header={}, message={
            'initial': {'track_number': 1}, 'extension': {'latitude_code': ((1 << 23) - 2) // 2},
        })
        with self.assertLogs('sim_env.protocols.link16', level='WARNING'):
            _, fields = Link16Codec.decode_message(payload)
            link16._receive_ppli(2, fields['message'], 0.0)
        self.assertEqual(link16.participants, {})

    def test_link16_requires_local_resources_in_the_network_plan(self):
        self.unit.data.uid = self.tx.host_uid = self.rx.host_uid = 3
        with self.assertRaisesRegex(ValueError, 'resource'):
            self.manager.add_transmitter(self.tx)
        self.assertFalse(self.manager.ready)

    def test_ppli_and_entry_choose_different_resources_without_blocking_each_other(self):
        self.manager.add_transmitter(self.tx)
        self.manager.add_receiver(self.rx)
        self.manager.start()
        self.send_ppli(10.0)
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
            self.send_ppli()
        self.assertEqual(self.sent, [])
        self.tx.get_signal = get_signal
        self.send_ppli()
        self.assertEqual(self.sent[0][1], 1.0078125)

    def test_reset_does_not_reuse_an_already_submitted_slot(self):
        self.manager.add_transmitter(self.tx)
        self.manager.add_receiver(self.rx)
        self.manager.start()
        self.send_ppli()
        self.manager.reset()
        self.manager.start()
        self.send_ppli()
        self.assertEqual([time for _, time in self.sent], [1.0078125, 13.0078125])

    def test_link16_requires_explicit_network_configuration(self):
        self.unit.team_config.link16 = None
        with self.assertRaisesRegex(ValueError, 'network configuration'):
            self.manager.add_transmitter(self.tx)
        self.assertFalse(self.manager.ready)


if __name__ == '__main__':
    unittest.main()
