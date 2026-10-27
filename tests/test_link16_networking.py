from types import SimpleNamespace
from pathlib import Path
import json
import unittest
from unittest.mock import patch

from sim_env.common import ProtocolType
from sim_env.messages import MessageType
from sim_env.protocols.common import ReceivedFrame
from sim_env.protocols.link16 import Link16NetworkConfig, Link16State
from sim_env.protocols.link16.codec import Link16Codec
from sim_env.protocols.link16.messages import J00InitialEntry, J22AirPPLI
from sim_env.protocols.manager import ProtocolManager
from sim_env.runtime.scheduler import LogicalTimeScheduler
from sim_env.schemas import SimulationConfig


class NetworkHarness:
    def __init__(self):
        self.scheduler = LogicalTimeScheduler()
        self.sent, self.delivered = [], []
        self.units, self.managers = {}, {}
        network = Link16NetworkConfig(
            ntr_uid=1, time_origin=1.0, participant_timeout=2.0,
            resources=[
                dict(tx_uid=1, npg=1, slot_set='A', index=0, rrn=9),
                dict(tx_uid=1, npg=5, slot_set='B', index=0, rrn=9),
                dict(tx_uid=2, npg=5, slot_set='B', index=1, rrn=9),
            ],
        )
        for uid in (1, 2):
            unit = SimpleNamespace(
                alive=True,
                data=SimpleNamespace(uid=uid, name=f'unit{uid}', txids=[uid * 10],
                                     rxids=[uid * 10 + 1],
                                     pose=SimpleNamespace(lon=118.6, lat=25.5, alt=1000.0)),
                config=SimpleNamespace(lookahead=1 / 1024),
                team_config=SimpleNamespace(tdma={}, link16=network),
                federate=SimpleNamespace(time=0.0),
            )
            manager = ProtocolManager(unit, self.scheduler,
                lambda signal, time, sender=uid: self.emit(sender, signal, time))
            manager.add_transmitter(SimpleNamespace(
                id=uid * 10, host_uid=uid, protocol_type=ProtocolType.Link16,
                get_transmit_duration=lambda payload: 1 / 2048,
                get_signal=lambda payload: SimpleNamespace(payload=payload, duration=1 / 2048),
            ))
            manager.add_receiver(SimpleNamespace(
                id=uid * 10 + 1, host_uid=uid, protocol_type=ProtocolType.Link16,
            ))
            manager.bind_message(MessageType.AlleyPosition,
                lambda message, frame, receiver=uid: self.delivered.append((receiver, message)))
            self.units[uid], self.managers[uid] = unit, manager

    def emit(self, sender, signal, time):
        self.sent.append((sender, signal, time))
        receiver = 3 - sender
        receive_time = time + signal.duration + 1 / 1024
        self.scheduler.call_at(receive_time, lambda: self.receive(
            receiver, signal.payload, receive_time, physical_sender=sender,
        ))

    def receive(self, uid, payload, time, physical_sender=999):
        self.managers[uid].receive(ReceivedFrame(
            receive_time=time, from_uid=physical_sender, from_txid=physical_sender * 10,
            receive_uid=uid, receive_rxid=uid * 10 + 1, payload=payload,
        ))

    def component(self, uid):
        return self.managers[uid].components[ProtocolType.Link16]

    def advance(self, target):
        while self.scheduler.next_time is not None and self.scheduler.next_time <= target:
            time = self.scheduler.next_time
            for unit in self.units.values():
                unit.federate.time = time
            self.scheduler.run_due(time)
        for unit in self.units.values():
            unit.federate.time = target


class Link16NetworkingTests(unittest.TestCase):
    def test_periodic_ppli_reads_unit_pose_without_application_send(self):
        harness = NetworkHarness()
        for manager in harness.managers.values():
            manager.start()
        harness.advance(1.25)
        pose = harness.units[2].data.pose
        pose.lat, pose.lon, pose.alt = 30.0, 120.0, 2000.0
        harness.advance(2.75)
        record = harness.component(1).participants[2]
        self.assertAlmostEqual(record.lat, 30.0, delta=0.00002)
        self.assertAlmostEqual(record.lon, 120.0, delta=0.00003)
        self.assertEqual(record.alt, 2000.0)
        self.assertEqual(harness.delivered, [])

    def test_scene_has_configured_ntrs_and_rejects_a_ntr_from_another_team(self):
        path = Path(__file__).resolve().parents[1] / 'resources/init_envs/offline_link16_41_41.json'
        data = json.loads(path.read_text())
        config = SimulationConfig.from_env_dict(data)
        self.assertEqual(sorted(team.link16.ntr_uid for team in config.team_configs.values()), [0, 41])
        data['team_configs']['Red']['link16']['ntr_uid'] = 41
        with self.assertRaisesRegex(ValueError, 'NTR.*entry'):
            SimulationConfig.from_env_dict(data)

    def test_scene_rejects_an_old_link16_tdma_table(self):
        path = Path(__file__).resolve().parents[1] / 'resources/init_envs/offline_link16_41_41.json'
        data = json.loads(path.read_text())
        data['team_configs']['Red']['tdma'] = {
            'Link16': dict(epoch=0.125, slot_duration=1 / 128, slots=list(range(41))),
        }
        with self.assertRaisesRegex(ValueError, 'link16.resources'):
            SimulationConfig.from_env_dict(data)

    def test_scene_rejects_resources_without_a_matching_radio_owner(self):
        path = Path(__file__).resolve().parents[1] / 'resources/init_envs/offline_link16_41_41.json'
        data = json.loads(path.read_text())
        data['radio_transmitters'] = [radio for radio in data['radio_transmitters']
                                      if radio['host_uid'] != 1]
        with self.assertRaisesRegex(ValueError, 'resource owners'):
            SimulationConfig.from_env_dict(data)

    def test_ntr_entry_and_ppli_form_a_network_without_changing_clocks(self):
        harness = NetworkHarness()
        harness.managers[2].start()
        self.assertIs(harness.component(2).state, Link16State.WAITING_ENTRY)
        harness.advance(0.5)
        self.assertEqual(harness.sent, [])
        harness.managers[1].start()
        harness.advance(1.25)
        for uid in (1, 2):
            manager = harness.managers[uid]
            self.assertIs(manager.get_state(ProtocolType.Link16), Link16State.ACTIVE)
            self.assertIs(manager.context.clock, manager.clock)
            self.assertEqual(manager.clock.time, manager.context.time)
            self.assertIn(3 - uid, harness.component(uid).participants)
        types = [Link16Codec.decode_message(signal.payload)[0] for _, signal, _ in harness.sent]
        self.assertEqual(types.count(J00InitialEntry), 1)
        self.assertEqual(types.count(J22AirPPLI), 2)
        self.assertEqual(harness.delivered, [])  # Entry and PPLI are protocol control traffic.

    def test_entry_timestamp_uses_the_reserved_transmission_time(self):
        harness = NetworkHarness()
        harness.managers[1].start()
        harness.advance(0.0)
        entries = [(signal, time) for _, signal, time in harness.sent
                   if Link16Codec.decode_message(signal.payload)[0] is J00InitialEntry]
        self.assertEqual([time for _, time in entries], [1.0])
        for signal, time in entries:
            _, decoded = Link16Codec.decode_message(signal.payload)
            fields = decoded['message']['extension']
            declared = fields['network_time_seconds'] + fields['network_time_fraction'] / (1 << 32)
            self.assertEqual(declared, harness.managers[1].clock.to_local(time))
            self.assertEqual(fields['time_quality'], 15)
            self.assertEqual(decoded['message']['initial']['time_slot_number'], 0)

    def test_entry_identity_comes_from_payload_and_duplicate_entry_does_not_restart(self):
        harness = NetworkHarness()
        manager = harness.managers[2]
        manager.start()
        for station, quality in ((3, 15), (1, 0)):
            payload = Link16Codec.encode_message(J00InitialEntry,
                header={'source_track_number': station}, message={
                    'initial': {'time_slot_number': 0, 'epoch_number': 0},
                    'extension': {'time_quality': quality},
                })
            harness.receive(2, payload, 0.0, physical_sender=1)
            self.assertIs(harness.component(2).state, Link16State.WAITING_ENTRY)
        payload = Link16Codec.encode_message(J00InitialEntry,
            header={'source_track_number': 1}, message={
                'initial': {'time_slot_number': 0, 'epoch_number': 0},
                'extension': {'time_quality': 15},
            })
        harness.receive(2, payload, 0.0)
        harness.receive(2, payload, 0.0)
        manager.start()
        harness.advance(0.0)
        self.assertIs(harness.component(2).state, Link16State.ACTIVE)
        self.assertEqual(len(harness.sent), 1)

    def test_waiting_member_does_not_publish_or_record_ppli(self):
        harness = NetworkHarness()
        manager = harness.managers[2]
        manager.start()
        harness.component(2)._publish_ppli()
        payload = harness.component(1)._encode_air_ppli()
        harness.receive(2, payload, 0.0)
        self.assertEqual(harness.component(2).participants, {})
        self.assertEqual(harness.delivered, [])
        self.assertEqual(harness.sent, [])

    def test_participant_identity_and_position_are_decoded_from_ppli(self):
        harness = NetworkHarness()
        harness.managers[1].start()
        pose = harness.units[2].data.pose
        pose.lat, pose.lon, pose.alt = 25.6, 118.7, 2000
        _, fields = Link16Codec.decode_message(harness.component(2)._encode_air_ppli())
        fields['message']['initial']['track_number'] = 7
        payload = Link16Codec.encode_message(J22AirPPLI, **fields)
        harness.receive(1, payload, 0.0, physical_sender=999)
        record = harness.component(1).participants[7]
        self.assertEqual(record.source_track_number, 2)
        self.assertAlmostEqual(record.lat, 25.6, delta=0.00002)
        self.assertAlmostEqual(record.lon, 118.7, delta=0.00003)
        self.assertEqual(record.alt, 2000)
        self.assertNotIn(999, harness.component(1).participants)

    def test_timeout_and_reset_clear_local_participants_and_stop_periodic_sends(self):
        harness = NetworkHarness()
        for manager in harness.managers.values():
            manager.start()
        harness.advance(1.25)
        self.assertIn(2, harness.component(1).participants)
        harness.managers[2].reset()
        self.assertEqual(harness.component(2).participants, {})
        count = sum(sender == 2 for sender, _, _ in harness.sent)
        harness.advance(5.5)
        self.assertNotIn(2, harness.component(1).participants)
        self.assertEqual(sum(sender == 2 for sender, _, _ in harness.sent), count)
        harness.managers[2].start()
        self.assertIs(harness.component(2).state, Link16State.WAITING_ENTRY)
        harness.advance(7.5)
        self.assertIs(harness.component(2).state, Link16State.ACTIVE)
        self.assertIn(2, harness.component(1).participants)

    def test_participant_timeout_uses_receive_time_despite_clock_corrections(self):
        for corrected_time in (100.0, -100.0):
            with self.subTest(corrected_time=corrected_time):
                harness = NetworkHarness()
                manager = harness.managers[1]
                manager.start()
                manager.clock.set_time(20.0)
                # 接收事件发生于 0.25，处理于 1.0；超时基准必须仍是接收事件。
                harness.units[1].federate.time = 1.0
                harness.receive(1, harness.component(2)._encode_air_ppli(), 0.25)
                component = harness.component(1)
                self.assertEqual(component.participants[2].last_received, 0.25)
                manager.clock.set_time(corrected_time)
                component._publish_ppli()
                self.assertIn(2, component.participants)
                harness.units[1].federate.time = 2.25
                component._publish_ppli()
                self.assertNotIn(2, component.participants)

    def test_receive_decodes_once_before_handling_protocol_traffic(self):
        harness = NetworkHarness()
        harness.managers[1].start()
        payload = harness.component(2)._encode_air_ppli()
        with patch.object(Link16Codec, 'decode_message', wraps=Link16Codec.decode_message) as decode:
            harness.receive(1, payload, 0.0)
        decode.assert_called_once_with(payload)
        self.assertIn(2, harness.component(1).participants)
        self.assertEqual(harness.delivered, [])

    def test_malformed_frame_is_dropped_without_stopping_the_component(self):
        harness = NetworkHarness()
        harness.managers[2].start()
        with self.assertLogs('sim_env.protocols.link16', level='WARNING'):
            harness.receive(2, b'corrupted', 0.0)
        self.assertIs(harness.component(2).state, Link16State.WAITING_ENTRY)


if __name__ == '__main__':
    unittest.main()
