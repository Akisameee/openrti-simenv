import unittest
from types import SimpleNamespace

from sim_env.common import ProtocolType, Team
from sim_env.messages import MessageType, PositionMessage, TopologyLink, TopologyMessage
from sim_env.mobility import Pose
from sim_env.protocols.base import BaseProtocolComponent, BaseState
from sim_env.protocols.base.topology import TopologyManager
from sim_env.protocols.base.codec import DiscoveryFrame, decode_frame, encode_discovery
from sim_env.protocols.common import ReceivedFrame
from sim_env.protocols.manager import ProtocolManager
from sim_env.protocols.link16 import Link16NetworkConfig, Link16State
from sim_env.protocols.tdma import FixedTDMAProtocolComponent, FixedTDMASchedule
from sim_env.radios import FrequencyBand
from sim_env.runtime.scheduler import LogicalTimeScheduler
from sim_env.units import BaseUnit, UnitData, UnitType


class BaseNetworkHarness:
    def __init__(self, *, command=False, tdma=False, protocol_type=ProtocolType.Base):
        self.scheduler = LogicalTimeScheduler()
        self.sent = []
        self.network_band = FrequencyBand(freq_min=100, freq_max=110)
        self.data_band = FrequencyBand(freq_min=120, freq_max=130)
        self.data = UnitData(
            uid=1, team=Team.Red, type=UnitType.Command if command else UnitType.Comm,
            pose=Pose.from_lla(118.6, 25.5, 1000), txids=[10, 11, 12], rxids=[20, 21, 22],
            protocol_type=protocol_type,
        )
        self.peer = self.data.model_copy(update={'uid': 2, 'txids': [30, 31], 'rxids': [40, 41]})
        self.units = {1: self.data, 2: self.peer}

        def radio(radio_id, host_uid, band):
            return SimpleNamespace(
                id=radio_id, host_uid=host_uid, protocol_type=protocol_type, freq_band=band,
                attitude=SimpleNamespace(azim_elev=None), sync_attrs=lambda *args: None,
                get_transmit_duration=lambda payload: 0.03125,
                get_signal=lambda payload: SimpleNamespace(payload=payload, duration=0.03125),
            )

        self.transmitters = {radio_id: radio(radio_id, unit.uid,
            self.network_band if index == 0 else FrequencyBand.empty())
            for unit in self.units.values() for index, radio_id in enumerate(unit.txids)}
        self.receivers = {radio_id: radio(radio_id, unit.uid,
            self.network_band if index == 0 else FrequencyBand.empty())
            for unit in self.units.values() for index, radio_id in enumerate(unit.rxids)}
        ranges = [SimpleNamespace(
            name='data', protocol_type=protocol_type, freq_min=100, freq_max=200,
            band_split=lambda: [self.data_band],
        )]
        schedule = FixedTDMASchedule(epoch=1.0, slot_duration=0.125, slots=[1, 2])
        self.unit = SimpleNamespace(
            data=self.data, alive=True,
            config=SimpleNamespace(
                lookahead=0.03125, update_interval=0.125, topology_update_interval=1.0,
                max_comm_range=100000,
            ),
            team_config=SimpleNamespace(
                link16=Link16NetworkConfig(ntr_uid=2, resources=[
                    dict(tx_uid=2, npg=1, slot_set='A', index=0, rrn=6),
                    dict(tx_uid=1, npg=5, slot_set='B', index=0, rrn=6),
                    dict(tx_uid=2, npg=5, slot_set='B', index=1, rrn=6),
                ]) if protocol_type == ProtocolType.Link16 else None,
                networking_freq_band=self.network_band, heartbeat_interval=5.0, freq_ranges=ranges,
                tdma={protocol_type: schedule} if tdma else {},
            ),
            federate=SimpleNamespace(
                time=0.0, ambassador=None,
                radio_transmitters=SimpleNamespace(get_radio=self.transmitters.get),
                radio_receivers=SimpleNamespace(get_radio=self.receivers.get),
                unit_datas=SimpleNamespace(uid_map=self.units, get_units=lambda **kwargs: list(self.units.values())),
            ),
        )
        self.manager = ProtocolManager(self.unit, self.scheduler,
            lambda signal, time: self.sent.append((signal, time)))
        for radio_id in self.data.txids:
            self.manager.add_transmitter(self.transmitters[radio_id])
        for radio_id in self.data.rxids:
            self.manager.add_receiver(self.receivers[radio_id])
        component = self.manager.components[protocol_type]
        self.component = component.codec if isinstance(component, FixedTDMAProtocolComponent) else component

    def receive(self, message, from_uid=2):
        self.manager.receive(ReceivedFrame(
            receive_time=self.unit.federate.time, from_uid=from_uid, from_txid=30,
            receive_uid=1, receive_rxid=20, payload=message if isinstance(message, bytes) else self.component.encode(message),
        ))


class BaseNetworkingTests(unittest.TestCase):
    def test_periodic_discovery_reads_current_unit_pose_and_obeys_tdma(self):
        for tdma in (False, True):
            with self.subTest(tdma=tdma):
                harness = BaseNetworkHarness(tdma=tdma)
                harness.manager.start()
                self.assertEqual(harness.sent, [])
                harness.data.pose = Pose.from_lla(120.0, 30.0, 2000.0)
                harness.unit.federate.time = 0.125
                harness.scheduler.run_due(0.125)
                signal, time = harness.sent[0]
                discovery = decode_frame(signal.payload)
                self.assertIsInstance(discovery, DiscoveryFrame)
                self.assertEqual((discovery.from_uid, discovery.lon, discovery.lat, discovery.alt),
                                 (1, 120.0, 30.0, 2000.0))
                self.assertEqual(time, 1.0 if tdma else 0.15625)
                harness.manager.reset()
                self.assertIsNone(harness.scheduler.next_time)

    def test_unit_no_longer_provides_base_networking_entry_points(self):
        for name in ('heartbeat', 'update_topology', 'apply_topology_message', 'send_message_to_uids'):
            self.assertFalse(hasattr(BaseUnit, name), name)

    def test_base_owns_periodic_control_messages_and_restart(self):
        harness = BaseNetworkHarness(command=True)
        self.assertTrue(harness.manager.ready)
        self.assertIs(harness.manager.get_state(ProtocolType.Base), BaseState.STOPPED)
        harness.manager.start()
        self.assertIs(harness.manager.get_state(ProtocolType.Base), BaseState.DISCOVERING)
        harness.manager.start()
        harness.scheduler.run_due(0.0)
        self.assertIs(harness.manager.get_state(ProtocolType.Base), BaseState.ACTIVE)
        self.assertEqual(len(harness.sent), 1)
        self.assertIsInstance(decode_frame(harness.sent[0][0].payload), TopologyMessage)
        harness.unit.federate.time = 0.125
        harness.scheduler.run_due(0.125)
        self.assertEqual(len(harness.sent), 2)
        self.assertIsInstance(decode_frame(harness.sent[1][0].payload), DiscoveryFrame)
        harness.manager.reset()
        self.assertIs(harness.manager.get_state(ProtocolType.Base), BaseState.STOPPED)
        self.assertIsNone(harness.scheduler.next_time)
        harness.manager.start()
        self.assertIs(harness.manager.get_state(ProtocolType.Base), BaseState.DISCOVERING)
        self.assertEqual(harness.scheduler.next_time, 0.125)

    def test_control_messages_are_consumed_by_base(self):
        harness = BaseNetworkHarness(command=True)
        harness.manager.start()
        delivered = []
        harness.manager.bind_message(MessageType.Topology, lambda *args: delivered.append(args))
        harness.receive(encode_discovery(2, Pose.from_lla(118.7, 25.6, 2000)))
        self.assertIn(2, harness.component.topology.discovered_positions)
        self.assertEqual(delivered, [])
        position = PositionMessage(from_uid=2, lon=118.7, lat=25.6, alt=2000)
        harness.manager.bind_message(MessageType.AlleyPosition, lambda message, frame: delivered.append(message))
        harness.receive(position)
        self.assertEqual(delivered, [position])
        self.assertIs(harness.manager.get_state(ProtocolType.Base), BaseState.DISCOVERING)

    def test_other_team_topology_does_not_activate_base(self):
        harness = BaseNetworkHarness()
        harness.peer.team = Team.Blue
        harness.manager.start()
        harness.receive(TopologyMessage())
        self.assertIs(harness.manager.get_state(ProtocolType.Base), BaseState.DISCOVERING)

    def test_topology_application_and_routing_live_inside_base(self):
        harness = BaseNetworkHarness()
        harness.manager.start()
        topology = TopologyMessage(topology={
            1: [TopologyLink(to_uid=2, freq_band=harness.data_band)],
            2: [TopologyLink(to_uid=3, freq_band=harness.data_band)],
        })
        harness.receive(topology)
        network = harness.component.topology
        self.assertEqual(network.radio_map, {(1, 2): (11, 21)})
        self.assertEqual(harness.transmitters[11].freq_band, harness.data_band)
        self.assertEqual(list(harness.component.route([2, 3, 2, 99])), [11])
        message = PositionMessage(from_uid=1, lon=118.6, lat=25.5, alt=1000)
        harness.manager.send_to(message, [2, 3], 0.03125, protocol_type=ProtocolType.Base)
        self.assertEqual(len(harness.sent), 1)
        self.assertEqual(decode_frame(harness.sent[0][0].payload), message)
        harness.receive(TopologyMessage())
        self.assertIs(harness.manager.get_state(ProtocolType.Base), BaseState.ACTIVE)
        self.assertEqual(network.radio_map, {})
        self.assertEqual(harness.transmitters[11].freq_band, FrequencyBand.empty())
        self.assertEqual(network.active_incident_edges, set())

    def test_command_planning_keeps_the_existing_algorithm(self):
        harness = BaseNetworkHarness(command=True)
        network = harness.component.topology
        self.assertIsInstance(network, TopologyManager)
        network.record_position(2, Pose.from_lla(118.6, 25.5, 1000))
        message = network.update()
        self.assertEqual(set(network.topology_graph.edges()), {(1, 2)})
        self.assertEqual(message.topology[1][0].to_uid, 2)
        self.assertEqual(message.topology[1][0].freq_band, harness.data_band)

    def test_tdma_preserves_base_lifecycle_receive_and_route(self):
        harness = BaseNetworkHarness(command=True, tdma=True)
        self.assertIs(harness.manager.get_state(ProtocolType.Base), BaseState.STOPPED)
        harness.manager.start()
        self.assertIs(harness.manager.get_state(ProtocolType.Base), BaseState.DISCOVERING)
        harness.scheduler.run_due(0.0)
        self.assertIs(harness.manager.get_state(ProtocolType.Base), BaseState.ACTIVE)
        self.assertEqual(harness.sent[0][1], 1.0)
        harness.receive(TopologyMessage(topology={1: [TopologyLink(to_uid=2, freq_band=harness.data_band)]}))
        harness.manager.send_to(PositionMessage(from_uid=1, lon=0, lat=0, alt=0), [2],
                                0.03125, protocol_type=ProtocolType.Base)
        self.assertEqual([time for signal, time in harness.sent], [1.0, 1.03125])
        harness.manager.reset()
        self.assertIs(harness.manager.get_state(ProtocolType.Base), BaseState.STOPPED)
        self.assertIsNone(harness.scheduler.next_time)
        harness.manager.start()
        self.assertIs(harness.manager.get_state(ProtocolType.Base), BaseState.DISCOVERING)

    def test_link16_does_not_start_base_networking_or_use_its_routes(self):
        harness = BaseNetworkHarness(protocol_type=ProtocolType.Link16)
        self.assertNotIsInstance(harness.component, BaseProtocolComponent)
        harness.manager.start()
        self.assertIs(harness.manager.get_state(ProtocolType.Link16), Link16State.WAITING_ENTRY)
        self.assertIsNone(harness.scheduler.next_time)
        with self.assertRaisesRegex(NotImplementedError, 'routing'):
            harness.manager.send_to(PositionMessage(from_uid=1, lon=0, lat=0, alt=0), [2],
                                    0.03125, protocol_type=ProtocolType.Link16)

    def test_base_rejects_traffic_until_started_and_business_until_active(self):
        for tdma in (False, True):
            with self.subTest(tdma=tdma):
                harness = BaseNetworkHarness(tdma=tdma)
                position = PositionMessage(from_uid=1, lon=0, lat=0, alt=0)
                with self.assertRaisesRegex(RuntimeError, 'STOPPED'):
                    harness.manager.send(position, 10, 0.03125)
                harness.manager.start()
                with self.assertRaisesRegex(RuntimeError, 'ACTIVE'):
                    harness.manager.send(position, 10, 0.03125)
                with self.assertRaisesRegex(RuntimeError, 'ACTIVE'):
                    harness.manager.send_to(position, [2], 0.03125, protocol_type=ProtocolType.Base)
                self.assertEqual(harness.sent, [])
                harness.component._publish_discovery()
                self.assertEqual(len(harness.sent), 1)
                self.assertEqual(harness.sent[0][1], 1.0 if tdma else 0.03125)
                harness.receive(TopologyMessage())
                self.assertIs(harness.manager.get_state(ProtocolType.Base), BaseState.ACTIVE)
                self.assertEqual(list(harness.component.route([2])), [])
                harness.manager.send(position, 10, 0.03125)
                self.assertEqual(len(harness.sent), 2)
                self.assertEqual(harness.sent[1][1], 1.03125 if tdma else 0.03125)

    def test_stopped_base_ignores_received_frames_and_restart_waits_for_topology(self):
        harness = BaseNetworkHarness(command=True)
        discovery = encode_discovery(2, Pose.from_lla(0, 0, 0))
        harness.receive(discovery)
        harness.receive(TopologyMessage())
        harness.component._publish_discovery()
        harness.component.update_topology()
        self.assertEqual(harness.sent, [])
        self.assertEqual(harness.component.topology.discovered_positions, {})
        self.assertIs(harness.manager.get_state(ProtocolType.Base), BaseState.STOPPED)
        harness.manager.start()
        harness.receive(TopologyMessage())
        self.assertIs(harness.manager.get_state(ProtocolType.Base), BaseState.ACTIVE)
        harness.manager.reset()
        harness.receive(TopologyMessage())
        self.assertIs(harness.manager.get_state(ProtocolType.Base), BaseState.STOPPED)
        self.assertIsNone(harness.scheduler.next_time)
        harness.manager.start()
        self.assertIs(harness.manager.get_state(ProtocolType.Base), BaseState.DISCOVERING)


if __name__ == '__main__':
    unittest.main()
