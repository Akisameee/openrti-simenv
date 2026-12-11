"""Manager integration over an explicit byte-delivery network, without RTI."""
import unittest
from ipaddress import ip_address
from types import SimpleNamespace

from simpy import Environment

from sim_env.common import ProtocolType
from sim_env.protocols.common import ReceivedFrame
from sim_env.protocols.manager import ProtocolManager
from sim_env.protocols.olsrv2.codec import OLSRv2Codec
from sim_env.protocols.olsrv2.config import OLSRv2Config
from sim_env.protocols.olsrv2.message import ControlFrame, HelloMessage, ManetPacket
from sim_env.units import NetworkInterface
from sim_env.protocols.olsrv2.topology import Topology


def config(uid):
    address = f'10.0.0.{uid}'
    return dict(network_interfaces=[dict(
        name='radio', txid=uid, rxid=uid, addresses=[address], source_address=address,
        mac=f'02:00:00:00:00:{uid:02x}')])


class ByteNetwork:
    """Delivery graph belongs to the test channel; nodes never receive it."""
    def __init__(self, edges, count=4, node_options=None):
        self.time = 0.0
        self.env = Environment()
        self.edges = {frozenset(edge) for edge in edges}
        self.sent = []
        self.managers = {}
        team_config = SimpleNamespace(olsrv2_config=OLSRv2Config(**(node_options or {})))
        for uid in range(1, count + 1):
            local = config(uid)
            unit = SimpleNamespace(alive=True, data=SimpleNamespace(uid=uid, name=f'node{uid}',
                txids=[uid], rxids=[uid], protocol_types=[ProtocolType.OLSRv2],
                network_interfaces=[NetworkInterface(**i) for i in local['network_interfaces']]),
                federate=SimpleNamespace(time=0.0), config=SimpleNamespace(lookahead=.01),
                team_config=team_config)
            manager = ProtocolManager(unit, self.env,
                lambda signal, start, uid=uid: self.transmit(uid, signal, start))
            self.managers[uid] = manager
            radio = SimpleNamespace(id=uid, host_uid=uid, protocol_type=ProtocolType.OLSRv2,
                get_transmit_duration=lambda payload: len(payload) * 8 / 1e6,
                get_signal=lambda payload: SimpleNamespace(payload=payload, duration=len(payload) * 8 / 1e6))
            manager.add_transmitter(radio)
            manager.add_receiver(radio)

    def component(self, uid):
        return self.managers[uid].components[ProtocolType.OLSRv2]

    def transmit(self, uid, signal, start):
        if start < self.time + .01:
            raise AssertionError('lookahead violation')
        self.sent.append((uid, start, signal))
        event = self.env.timeout(start + signal.duration - self.env.now)
        event.callbacks.append(lambda _: self.deliver(uid, signal.payload))

    def deliver(self, uid, payload):
        for peer, manager in self.managers.items():
            if frozenset((uid, peer)) in self.edges:
                manager.receive(ReceivedFrame(receive_time=self.time, from_uid=-777, from_txid=-777,
                    receive_uid=peer, receive_rxid=peer, payload=payload))

    def start(self):
        for uid in self.managers:
            self.component(uid).start()

    def advance(self, until):
        iterations = 0
        while self.env.peek() <= until:
            self.time = self.env.peek()
            for manager in self.managers.values():
                manager.unit.federate.time = self.time
            self.env.step()
            iterations += 1
            if iterations > 100000:
                raise AssertionError('unbounded control events')
        self.time = until
        for manager in self.managers.values():
            manager.unit.federate.time = until
        if self.env.now < until:
            self.env.run(until=until)


class RuntimeTests(unittest.TestCase):
    def test_unchanged_neighbor_refresh_does_not_trigger_extra_hellos(self):
        net = ByteNetwork([(1, 2), (1, 3), (2, 3)], count=3,
                          node_options=dict(hp_jitter=0, ht_jitter=0))
        net.start()
        net.advance(16)
        codec = OLSRv2Codec()
        starts = [
            start
            for uid, start, signal in net.sent
            if uid == 1 and start > 8
            and any(m.message_type == 0 for m in codec.decode_frame(signal.payload).messages)
        ]
        self.assertGreaterEqual(len(starts), 3)
        for a, b in zip(starts, starts[1:]):
            self.assertAlmostEqual(b - a, 2)

    def test_chain_forms_routes_from_wire_and_mprs_forward_tc(self):
        net = ByteNetwork([(1, 2), (2, 3), (3, 4)])
        net.start()
        net.advance(35)
        for uid, peers in {1: {2}, 2: {1, 3}, 3: {2, 4}, 4: {3}}.items():
            topology = net.component(uid).topology
            self.assertEqual({int(n.originator) & 255 for n in topology.neighbors if n.symmetric}, peers)
        route = net.component(1).router.lookup_route('10.0.0.4')
        self.assertIsNotNone(route)
        self.assertEqual((route.next_hop, route.interface_id, route.hops), (ip_address('10.0.0.2'), 'radio', 3))
        self.assertIsNotNone(net.component(4).router.lookup_route('10.0.0.1'))
        self.assertTrue(any(c.topology.flooding_mprs() for c in (net.component(2), net.component(3))))
        codec = OLSRv2Codec()
        forwarded = [
            (uid, message)
            for uid, _, signal in net.sent
            for message in codec.decode_frame(signal.payload).messages
            if message.message_type == 1 and message.hop_count > 0
        ]
        self.assertTrue(forwarded)
        self.assertTrue(all(message.originator != ip_address(f'10.0.0.{uid}') for uid, message in forwarded))

    def test_diamond_reconverges_after_selected_next_hop_is_lost(self):
        net = ByteNetwork([(1, 2), (1, 3), (2, 4), (3, 4)])
        net.start()
        net.advance(35)
        before = net.component(1).router.lookup_route('10.0.0.4')
        self.assertIsNotNone(before)
        disconnected = int(before.next_hop) & 255
        net.edges = {edge for edge in net.edges if disconnected not in edge}
        net.advance(75)
        after = net.component(1).router.lookup_route('10.0.0.4')
        self.assertIsNotNone(after)
        self.assertNotEqual(after.next_hop, before.next_hop)
        self.assertEqual(after.hops, 2)
        self.assertIsNone(net.component(disconnected).router.lookup_route('10.0.0.4'))

    def test_partition_expires_routes_and_stops_empty_tc_after_hold(self):
        net = ByteNetwork([(1, 2), (2, 3), (3, 4)])
        net.start()
        net.advance(35)
        self.assertIsNotNone(net.component(1).router.lookup_route('10.0.0.4'))
        net.edges.clear()
        net.advance(80)
        for uid in net.managers:
            component = net.component(uid)
            self.assertEqual(component.router.routes, ())
            self.assertFalse(component.topology.tc_required)
            self.assertEqual(component.topology.neighbors, ())
        mark = len(net.sent)
        net.advance(90)
        codec = OLSRv2Codec()
        self.assertTrue(all(
            message.message_type == 0
            for _, _, signal in net.sent[mark:]
            for message in codec.decode_frame(signal.payload).messages
        ))

    def test_41_node_unit_metric_control_messages_fit_mtu_with_all_mprs(self):
        center = Topology(originator='10.0.0.1', will_routing=15, will_flooding=15)
        center.add_interface('radio', ['10.0.0.1'], now=0)
        others = []
        for uid in range(2, 42):
            node = Topology(originator=f'10.0.0.{uid}', will_routing=15, will_flooding=15)
            node.add_interface('radio', [f'10.0.0.{uid}'], now=0)
            others.append(node)
        # Complete dense HELLO dissemination, never inject neighbor information.
        codec = OLSRv2Codec()
        nodes = [center, *others]
        for now in range(3):
            messages = [(node, node.prepare_hello('radio', now=now)) for node in nodes]
            for sender, message in messages:
                hello = HelloMessage(bytes(message), address_family=sender.address_family,
                                         metric_type=sender.metric_type)
                for receiver in nodes:
                    if receiver is not sender:
                        self.assertTrue(receiver.receive_hello(hello, interface_id='radio',
                            source_address=sender.originator, now=now))
        hello = center.prepare_hello('radio', now=3)
        advertisement = center.prepare_tc(now=3)
        self.assertIsNotNone(advertisement)
        center.record_tc_generated(advertisement, now=3)
        for message in (hello, advertisement):
            frame = ControlFrame.from_packet(
                ManetPacket(messages=[message]),
                source_ip=center.originator,
                source_mac='02:00:00:00:00:01',
                destination_ip=OLSRv2Config().control_ip,
                destination_mac='01:00:5e:00:00:6d',
                control_port=269,
            )
            self.assertLessEqual(len(codec.encode_frame(frame)), 1518)


if __name__ == '__main__':
    unittest.main()
