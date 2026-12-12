"""Control-plane exchanges only: no RTI, scheduler or radio side channel."""
import json
import unittest
from ipaddress import ip_address, ip_network
from unittest.mock import patch

import networkx as nx

from sim_env.protocols.olsrv2.config import TCParameters
from sim_env.protocols.olsrv2.message import HelloMessage, ManetMessage, ManetPacket, TCAddress, TCMessage, TLV
from sim_env.protocols.olsrv2.router import OLSRv2Router
from sim_env.protocols.olsrv2.common import TCReception
from sim_env.protocols.olsrv2.topology import Topology


def receive_hello(topology, message, **context):
    try:
        hello = HelloMessage(bytes(message))
    except ValueError:
        return False
    return topology.receive_hello(hello, **context)


def receive_tc(topology, message, **context):
    try:
        tc = TCMessage(bytes(message))
    except ValueError:
        return TCReception()
    return topology.receive_tc(tc, **context)


def topology(last, **kwargs):
    result = Topology(originator=f'10.0.0.{last}', **kwargs)
    result.add_interface('radio', [f'10.0.0.{last}'], now=0)
    return result


def wire(message):
    return ManetPacket(bytes(ManetPacket(messages=[message]))).messages[0]


def connect(a, b, now=0, interface='radio'):
    for sender, receiver in ((a, b), (b, a), (a, b)):
        source = next(iter(sender.interfaces[interface].addresses)).network_address
        message = sender.prepare_hello(interface, now=now)
        assert receive_hello(receiver, wire(message),
                                      interface_id=interface, source_address=source, now=now)


def build_tc(topology, *, now):
    advertisement = topology.prepare_tc(now=now)
    if advertisement is None:
        return None
    topology.record_tc_generated(advertisement, now=now)
    return advertisement


def remote_tc(originator='10.0.0.8', seq_num=1, ansn=1, hop_limit=255, addresses=None):
    if addresses is None:
        addresses = [TCAddress(ip_network('10.0.0.9'), roles=3, metric=2)]
    return TCMessage.from_entries(
        originator=ip_address(originator),
        seq_num=seq_num,
        ansn=ansn,
        validity=15,
        entries=addresses,
        hop_limit=hop_limit,
    )


class RouterTests(unittest.TestCase):
    def test_routing_graph_exports_local_and_tc_edges(self):
        a, b = topology(1), topology(2)
        connect(a, b)
        tc = remote_tc(originator=str(a.originator))
        self.assertTrue(receive_tc(b, tc, interface_id='radio',
                                     source_address=a.originator, now=0).processed)
        graph = nx.node_link_graph(json.loads(json.dumps(b.routing_graph_data())), edges='edges')
        self.assertTrue(graph.is_directed())
        self.assertEqual(graph['10.0.0.2']['10.0.0.1']['next_hop'], '10.0.0.1')
        self.assertEqual(graph['10.0.0.1']['10.0.0.9'], {'metric': 2, 'seq_num': 1, 'expires': 15})
        self.assertEqual(OLSRv2Router(b).lookup_route('10.0.0.9').next_hop, a.originator)

    def test_message_sequence_and_ansn_have_different_lifecycles(self):
        a, b = topology(1), topology(2, will_flooding=15, will_routing=15)
        connect(a, b)
        advertisement = b.prepare_tc(now=0)
        self.assertIsNotNone(advertisement)
        self.assertEqual(b.prepare_tc(now=0), advertisement)
        first = build_tc(b, now=0)
        self.assertIsNotNone(first)
        ansn = b.ansn
        self.assertIsNone(build_tc(b, now=0))
        second = build_tc(b, now=2)
        self.assertNotEqual(first.seq_num, second.seq_num)
        self.assertEqual(b.ansn, ansn)
        b.set_incoming_metric('radio', '10.0.0.1', 3, now=2)
        # Local incoming cost does not change the outgoing advertised edge.
        self.assertEqual(b.ansn, ansn)
        receive_hello(b, wire(a.prepare_hello('radio', now=2)), interface_id='radio',
                        source_address=a.originator, incoming_metric=3, now=2)
        a.set_incoming_metric('radio', '10.0.0.2', 5, now=2)
        receive_hello(b, wire(a.prepare_hello('radio', now=2)), interface_id='radio',
                        source_address=a.originator, now=2)
        self.assertNotEqual(b.ansn, ansn)
        self.assertTrue(all(item.metric == 5 for item in b.advertised_addresses))

    def test_forwarding_copies_header_and_preserves_unknown_tlvs(self):
        a, b = topology(1), topology(2, will_flooding=15)
        connect(a, b)
        message = ManetMessage(bytes(remote_tc()))
        message.size = None
        message.tlv_block.length = None
        message.tlv_block.tlvs.append(TLV(type=249, value=b'opaque'))
        message = wire(message)
        self.assertIsInstance(message, TCMessage)
        before = bytes(message)
        result = receive_tc(b, message, interface_id='radio', source_address=a.originator, now=0)
        self.assertTrue(result.processed)
        self.assertEqual(result.interfaces, ('radio',))
        forward = message.forwarded()
        self.assertEqual((forward.hop_limit, forward.hop_count), (254, 1))
        self.assertEqual(bytes(message), before)
        wire_copy = ManetMessage(bytes(forward))
        self.assertTrue(any(t.type == 249 and t.value == b'opaque' for t in wire_copy.tlv_block.tlvs))
        duplicate = receive_tc(b, wire(message), interface_id='radio', source_address=a.originator, now=1)
        self.assertFalse(duplicate.processed)
        self.assertFalse(duplicate.interfaces)

    def test_processing_and_forwarding_decisions_are_independent(self):
        a, b, c = topology(1), topology(2, will_flooding=15), topology(3)
        connect(a, b)
        # A selects B. C was connected when B's advertised willingness was zero.
        b.set_willingness(flooding=0, routing=7, now=0)
        connect(c, b)
        message = remote_tc()
        first = receive_tc(b, wire(message), interface_id='radio', source_address=c.originator, now=0)
        self.assertTrue(first.processed)
        self.assertFalse(first.interfaces)
        # Received Set is per interface: same-interface retry cannot be forwarded.
        second = receive_tc(b, wire(message), interface_id='radio', source_address=a.originator, now=0)
        self.assertFalse(second.processed)
        self.assertFalse(second.interfaces)

    def test_hop_boundary_non_neighbor_self_and_invalid_tc(self):
        a, b = topology(1), topology(2, will_flooding=15)
        connect(a, b)
        result = receive_tc(b, remote_tc(hop_limit=1), interface_id='radio', source_address=a.originator, now=0)
        self.assertTrue(result.processed)
        self.assertFalse(result.interfaces)
        router = OLSRv2Router(b)
        before = (router.routes, b.processed_messages, b.received_messages, b.forwarded_messages, b.next_expiry)
        invalid = remote_tc(seq_num=2)
        invalid.tlv_block.tlvs.append(TLV(type=1, value=b'\x64'))
        self.assertFalse(receive_tc(b, invalid, interface_id='radio', source_address=a.originator, now=20).accepted)
        self.assertEqual((router.routes, b.processed_messages, b.received_messages, b.forwarded_messages, b.next_expiry), before)
        self.assertFalse(receive_tc(b, remote_tc(originator='10.0.0.2'), interface_id='radio',
                                     source_address=a.originator, now=0).accepted)
        self.assertFalse(receive_tc(b, remote_tc(seq_num=3), interface_id='radio', source_address='10.0.0.55', now=0).accepted)

    def test_other_interface_can_forward_an_already_processed_message(self):
        a, b, c = topology(1), topology(2, will_flooding=15), topology(3)
        connect(a, b)
        b.add_interface('other', ['10.1.0.2'], now=0)
        c.add_interface('other', ['10.1.0.3'], now=0)
        b.set_willingness(flooding=0, routing=7, now=0)
        connect(c, b, interface='other')
        message = remote_tc()
        first = receive_tc(b, wire(message), interface_id='other', source_address='10.1.0.3', now=0)
        self.assertTrue(first.processed)
        self.assertFalse(first.interfaces)
        second = receive_tc(b, wire(message), interface_id='radio', source_address=a.originator, now=0)
        self.assertFalse(second.processed)
        self.assertTrue(second.interfaces)
        self.assertEqual(set(second.interfaces), {'radio', 'other'})

    def test_topology_refresh_keeps_routes_and_old_ansn_can_still_flood(self):
        a, b = topology(1), topology(2, will_flooding=15)
        connect(a, b)
        first = remote_tc(originator='10.0.0.1', ansn=2)
        receive_tc(b, wire(first), interface_id='radio', source_address=a.originator, now=0)
        router = OLSRv2Router(b)
        routes = router.routes
        refresh = remote_tc(originator='10.0.0.1', seq_num=2, ansn=2)
        receive_tc(b, wire(refresh), interface_id='radio', source_address=a.originator, now=1)
        self.assertIs(router.routes, routes)
        stale = remote_tc(originator='10.0.0.1', seq_num=3, ansn=1, addresses=[])
        received = receive_tc(b, wire(stale), interface_id='radio', source_address=a.originator, now=2)
        self.assertTrue(received.interfaces)
        self.assertIs(router.routes, routes)

    def test_four_nodes_form_route_from_local_hello_and_forwarded_tc(self):
        nodes = [topology(i) for i in range(1, 5)]
        for a, b in zip(nodes, nodes[1:]):
            connect(a, b)
        for _ in range(3):
            for a, b in zip(nodes, nodes[1:]):
                connect(a, b)
        a, b, c, d = nodes
        tc = build_tc(c, now=0)
        self.assertIsNotNone(tc)
        forwarded = receive_tc(b, wire(tc), interface_id='radio', source_address=c.originator, now=0)
        self.assertTrue(forwarded.interfaces)
        message = tc.forwarded()
        receive_tc(a, wire(message), interface_id='radio', source_address=b.originator, now=0)
        # B's TC supplies A's backbone connection to C.
        tc_b = build_tc(b, now=0)
        receive_tc(a, wire(tc_b), interface_id='radio', source_address=b.originator, now=0)
        router = OLSRv2Router(a)
        route = router.lookup_route(d.originator)
        self.assertIsNotNone(route)
        self.assertEqual((route.next_hop, route.interface_id, route.metric, route.hops),
                         (b.originator, 'radio', 3, 3))
        a.expire(40)
        self.assertIsNone(router.lookup_route(d.originator))

    def test_tc_and_duplicate_expiry_are_independent_of_neighbor_lifetime(self):
        a, b = topology(1), topology(2, will_flooding=15)
        connect(a, b)
        message = TCMessage.from_entries(
            originator=a.originator,
            seq_num=1,
            ansn=1,
            hop_limit=255,
            validity=2,
            interval=1,
            entries=(TCAddress(ip_network('10.0.0.9'), roles=3, metric=2),),
        )
        receive_tc(b, wire(message), interface_id='radio', source_address=a.originator, now=0)
        router = OLSRv2Router(b)
        self.assertIsNotNone(router.lookup_route('10.0.0.9'))
        b.expire(2)
        self.assertIsNotNone(router.lookup_route(a.originator))
        self.assertIsNone(router.lookup_route('10.0.0.9'))
        self.assertTrue(b.processed_messages)
        b.expire(30)
        self.assertFalse(b.processed_messages)
        self.assertFalse(b.forwarded_messages)
        self.assertFalse(any(b.received_messages.values()))
        connect(a, b, now=31)
        again = receive_tc(b, wire(message), interface_id='radio', source_address=a.originator, now=31)
        self.assertTrue(again.processed)
        self.assertTrue(again.interfaces)

    def test_duplicate_deadlines_are_independent_and_do_not_reconcile_topology(self):
        parameters = TCParameters(processed_hold_time=1, received_hold_time=2, forwarded_hold_time=3)
        a, b = topology(1), topology(2, will_flooding=15, tc_parameters=parameters)
        connect(a, b)
        first = remote_tc(seq_num=1)
        second = remote_tc(seq_num=2)
        context = dict(interface_id='radio', source_address=a.originator)
        self.assertTrue(receive_tc(b, first, now=0, **context).interfaces)
        self.assertTrue(receive_tc(b, second, now=.25, **context).interfaces)
        duplicate = receive_tc(b, first, now=.5, **context)
        self.assertFalse(duplicate.processed)
        self.assertFalse(duplicate.interfaces)
        self.assertEqual(b.next_expiry, 1)
        revision = b.routing_revision
        with (
            patch.object(b.neighborhood, 'expire', side_effect=AssertionError('unexpected neighborhood expiry')),
            patch.object(b._tc, 'expire', side_effect=AssertionError('unexpected TC expiry')),
            patch.object(b, '_refresh_routing', side_effect=AssertionError('unexpected route comparison')),
        ):
            b.expire(1)
            self.assertEqual(list(b.processed_messages.values()), [1.25])
            self.assertEqual(b.next_expiry, 1.25)
            b.expire(2)
            self.assertFalse(b.processed_messages)
            self.assertEqual(list(b.received_messages['radio'].values()), [2.25])
            self.assertEqual(len(b.forwarded_messages), 2)
            b.expire(3.25)
            self.assertFalse(b.forwarded_messages)
            self.assertEqual(b.next_expiry, 6)
        self.assertEqual(b.routing_revision, revision)

    def test_removed_interface_drops_only_its_received_window(self):
        parameters = TCParameters(received_hold_time=1)
        a, b = topology(1), topology(2, will_flooding=15, tc_parameters=parameters)
        connect(a, b)
        result = receive_tc(b, remote_tc(), interface_id='radio', source_address=a.originator, now=0)
        self.assertTrue(result.interfaces)
        self.assertEqual(b.next_expiry, 1)
        b.remove_interface('radio', now=.5)
        self.assertNotIn('radio', b.received_messages)
        self.assertTrue(b.processed_messages)
        self.assertTrue(b.forwarded_messages)
        self.assertEqual(b.next_expiry, 6.5)
        b.expire(30)
        self.assertIsNone(b.next_expiry)

    def test_tc_and_link_expire_together_after_renewal(self):
        a, b = topology(1), topology(2)
        connect(a, b)
        for seq_num, validity in ((1, 2), (2, 6)):
            message = TCMessage.from_entries(
                originator=a.originator, seq_num=seq_num, ansn=1, hop_limit=255, validity=validity,
                entries=[TCAddress(ip_network('10.0.0.9'), roles=3, metric=2)],
            )
            result = receive_tc(b, message, interface_id='radio', source_address=a.originator, now=0)
            self.assertTrue(result.processed)
            self.assertEqual(b.next_expiry, validity)
        revision = b.routing_revision
        b.expire(6)
        self.assertEqual(b.routing_revision, revision + 1)
        self.assertFalse(b.advertising)
        self.assertFalse(b.routable)
        self.assertFalse(b.graph.edges)
        self.assertEqual(set(b.graph), {b.originator})
        self.assertEqual(b.next_expiry, 12)

    def test_last_advertisement_is_withdrawn_by_empty_tc(self):
        a, b = topology(1), topology(2, will_routing=15)
        connect(a, b)
        self.assertIsNotNone(build_tc(b, now=0))
        old = b.ansn
        b.expire(7)
        empty = build_tc(b, now=7)
        self.assertIsNotNone(empty)
        self.assertEqual(empty.address_blocks, [])
        self.assertNotEqual(b.ansn, old)
        b.expire(16)
        self.assertFalse(b.tc_required)
        self.assertIsNone(build_tc(b, now=16))

    def test_attached_prefix_lookup_and_removal(self):
        a, b = topology(1), topology(2)
        connect(a, b)
        b.set_attached_network('172.16.0.0/16', metric=4, hops=2, now=0)
        tc = build_tc(b, now=0)
        receive_tc(a, wire(tc), interface_id='radio', source_address=b.originator, now=0)
        router = OLSRv2Router(a)
        route = router.lookup_route('172.16.3.4')
        self.assertEqual((route.destination, route.metric, route.hops), (ip_network('172.16.0.0/16'), 5, 3))
        b.remove_attached_network('172.16.0.0/16', now=2)
        receive_tc(a, wire(build_tc(b, now=2)), interface_id='radio', source_address=b.originator, now=2)
        self.assertIsNone(router.lookup_route('172.16.3.4'))

    def test_broad_attached_prefix_preserves_manet_neighbors_and_host_routes(self):
        a, b = topology(1), topology(2)
        connect(a, b)
        a.set_attached_network('10.0.0.0/8', metric=4, now=0)
        self.assertTrue(a.neighbors[0].symmetric)
        router_a = OLSRv2Router(a)
        router_b = OLSRv2Router(b)
        self.assertEqual(router_a.lookup_route(b.originator).next_hop, b.originator)
        self.assertIsNone(router_a.lookup_route('10.9.9.9'))
        self.assertTrue(receive_hello(a, wire(b.prepare_hello('radio', now=1)),
                                      interface_id='radio', source_address=b.originator, now=1))
        self.assertTrue(receive_tc(b, wire(build_tc(a, now=1)), interface_id='radio',
                                     source_address=a.originator, now=1).accepted)
        self.assertEqual(router_b.lookup_route('10.9.9.9').destination, ip_network('10.0.0.0/8'))
        a.remove_attached_network('10.0.0.0/8', now=2)
        self.assertEqual(router_a.lookup_route(b.originator).next_hop, b.originator)
