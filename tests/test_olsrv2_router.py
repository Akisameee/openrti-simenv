"""Control-plane exchanges only: no RTI, scheduler or radio side channel."""
import unittest
from ipaddress import ip_address, ip_network

from sim_env.protocols.olsrv2.router import OLSRv2Router
from sim_env.protocols.olsrv2.tc import TCAddress, build_tc
from sim_env.protocols.olsrv2.wire import ManetPacket, TLV, decode_packet, encode_packet


def router(last, **kwargs):
    result = OLSRv2Router(originator=f'10.0.0.{last}', **kwargs)
    result.add_interface('radio', [f'10.0.0.{last}'], now=0)
    return result


def wire(message):
    return decode_packet(encode_packet(ManetPacket(messages=[message]))).messages[0]


def connect(a, b, now=0, interface='radio'):
    for sender, receiver in ((a, b), (b, a), (a, b)):
        source = next(iter(sender.interfaces[interface].addresses)).network_address
        assert receiver.receive_hello(wire(sender.build_hello(interface, now=now)),
                                      interface_id=interface, source_address=source, now=now)


def remote_tc(originator='10.0.0.8', seq_num=1, ansn=1, hop_limit=255, addresses=None):
    if addresses is None:
        addresses = [TCAddress(ip_network('10.0.0.9'), roles=3, metric=2)]
    return build_tc(originator=ip_address(originator), seq_num=seq_num, ansn=ansn,
                    addresses=addresses, hop_limit=hop_limit)


class RouterTests(unittest.TestCase):
    def test_message_sequence_and_ansn_have_different_lifecycles(self):
        a, b = router(1), router(2, will_flooding=15, will_routing=15)
        connect(a, b)
        first = b.build_tc(now=0)
        self.assertIsNotNone(first)
        ansn = b.ansn
        self.assertIsNone(b.build_tc(now=0))
        second = b.build_tc(now=2)
        self.assertNotEqual(first.seq_num, second.seq_num)
        self.assertEqual(b.ansn, ansn)
        b.set_incoming_metric('radio', '10.0.0.1', 3, now=2)
        # Local incoming cost does not change the outgoing advertised edge.
        self.assertEqual(b.ansn, ansn)
        b.receive_hello(wire(a.build_hello('radio', now=2)), interface_id='radio',
                        source_address=a.originator, incoming_metric=3, now=2)
        a.set_incoming_metric('radio', '10.0.0.2', 5, now=2)
        b.receive_hello(wire(a.build_hello('radio', now=2)), interface_id='radio',
                        source_address=a.originator, now=2)
        self.assertNotEqual(b.ansn, ansn)
        self.assertTrue(all(item.metric == 5 for item in b.advertised_addresses))

    def test_forwarding_copies_header_and_preserves_unknown_tlvs(self):
        a, b = router(1), router(2, will_flooding=15)
        connect(a, b)
        message = remote_tc()
        message.tlv_block.tlvs.append(TLV(type=249, value=b'opaque'))
        before = bytes(message)
        result = b.receive_tc(wire(message), interface_id='radio', source_address=a.originator, now=0)
        self.assertTrue(result.processed)
        self.assertEqual(result.interfaces, ('radio',))
        self.assertEqual((result.forward.hop_limit, result.forward.hop_count), (254, 1))
        self.assertEqual(bytes(message), before)
        self.assertTrue(any(t.type == 249 and t.value == b'opaque' for t in result.forward.tlv_block.tlvs))
        duplicate = b.receive_tc(wire(message), interface_id='radio', source_address=a.originator, now=1)
        self.assertFalse(duplicate.processed)
        self.assertIsNone(duplicate.forward)

    def test_processing_and_forwarding_decisions_are_independent(self):
        a, b, c = router(1), router(2, will_flooding=15), router(3)
        connect(a, b)
        # A selects B. C was connected when B's advertised willingness was zero.
        b.set_willingness(flooding=0, routing=7, now=0)
        connect(c, b)
        message = remote_tc()
        first = b.receive_tc(wire(message), interface_id='radio', source_address=c.originator, now=0)
        self.assertTrue(first.processed)
        self.assertIsNone(first.forward)
        # Received Set is per interface: same-interface retry cannot be forwarded.
        second = b.receive_tc(wire(message), interface_id='radio', source_address=a.originator, now=0)
        self.assertFalse(second.processed)
        self.assertIsNone(second.forward)

    def test_hop_boundary_non_neighbor_self_and_invalid_tc(self):
        a, b = router(1), router(2, will_flooding=15)
        connect(a, b)
        result = b.receive_tc(remote_tc(hop_limit=1), interface_id='radio', source_address=a.originator, now=0)
        self.assertTrue(result.processed)
        self.assertIsNone(result.forward)
        before = (b.routes, b.processed_messages, b.received_messages, b.forwarded_messages, b.next_expiry)
        invalid = remote_tc(seq_num=2)
        invalid.tlv_block.tlvs.append(TLV(type=1, value=b'\x64'))
        self.assertFalse(b.receive_tc(invalid, interface_id='radio', source_address=a.originator, now=20).accepted)
        self.assertEqual((b.routes, b.processed_messages, b.received_messages, b.forwarded_messages, b.next_expiry), before)
        self.assertFalse(b.receive_tc(remote_tc(originator='10.0.0.2'), interface_id='radio',
                                     source_address=a.originator, now=0).accepted)
        self.assertFalse(b.receive_tc(remote_tc(seq_num=3), interface_id='radio', source_address='10.0.0.55', now=0).accepted)

    def test_other_interface_can_forward_an_already_processed_message(self):
        a, b, c = router(1), router(2, will_flooding=15), router(3)
        connect(a, b)
        b.add_interface('other', ['10.1.0.2'], now=0)
        c.add_interface('other', ['10.1.0.3'], now=0)
        b.set_willingness(flooding=0, routing=7, now=0)
        connect(c, b, interface='other')
        message = remote_tc()
        first = b.receive_tc(wire(message), interface_id='other', source_address='10.1.0.3', now=0)
        self.assertTrue(first.processed)
        self.assertIsNone(first.forward)
        second = b.receive_tc(wire(message), interface_id='radio', source_address=a.originator, now=0)
        self.assertFalse(second.processed)
        self.assertIsNotNone(second.forward)
        self.assertEqual(set(second.interfaces), {'radio', 'other'})

    def test_topology_refresh_keeps_routes_and_old_ansn_can_still_flood(self):
        a, b = router(1), router(2, will_flooding=15)
        connect(a, b)
        first = remote_tc(originator='10.0.0.1', ansn=2)
        b.receive_tc(wire(first), interface_id='radio', source_address=a.originator, now=0)
        routes = b.routes
        refresh = remote_tc(originator='10.0.0.1', seq_num=2, ansn=2)
        b.receive_tc(wire(refresh), interface_id='radio', source_address=a.originator, now=1)
        self.assertIs(b.routes, routes)
        stale = remote_tc(originator='10.0.0.1', seq_num=3, ansn=1, addresses=[])
        received = b.receive_tc(wire(stale), interface_id='radio', source_address=a.originator, now=2)
        self.assertIsNotNone(received.forward)
        self.assertIs(b.routes, routes)

    def test_four_nodes_form_route_from_local_hello_and_forwarded_tc(self):
        nodes = [router(i) for i in range(1, 5)]
        for a, b in zip(nodes, nodes[1:]):
            connect(a, b)
        for _ in range(3):
            for a, b in zip(nodes, nodes[1:]):
                connect(a, b)
        a, b, c, d = nodes
        tc = c.build_tc(now=0)
        self.assertIsNotNone(tc)
        forwarded = b.receive_tc(wire(tc), interface_id='radio', source_address=c.originator, now=0)
        self.assertIsNotNone(forwarded.forward)
        a.receive_tc(wire(forwarded.forward), interface_id='radio', source_address=b.originator, now=0)
        # B's TC supplies A's backbone connection to C.
        tc_b = b.build_tc(now=0)
        a.receive_tc(wire(tc_b), interface_id='radio', source_address=b.originator, now=0)
        route = a.lookup_route(d.originator)
        self.assertIsNotNone(route)
        self.assertEqual((route.next_hop, route.interface_id, route.metric, route.hops),
                         (b.originator, 'radio', 3, 3))
        a.expire(40)
        self.assertIsNone(a.lookup_route(d.originator))

    def test_tc_and_duplicate_expiry_are_independent_of_neighbor_lifetime(self):
        a, b = router(1), router(2, will_flooding=15)
        connect(a, b)
        message = build_tc(originator=a.originator, seq_num=1, ansn=1, validity=2, interval=1,
                           addresses=[TCAddress(ip_network('10.0.0.9'), roles=3, metric=2)])
        b.receive_tc(wire(message), interface_id='radio', source_address=a.originator, now=0)
        self.assertIsNotNone(b.lookup_route('10.0.0.9'))
        b.expire(2)
        self.assertIsNotNone(b.lookup_route(a.originator))
        self.assertIsNone(b.lookup_route('10.0.0.9'))
        self.assertTrue(b.processed_messages)
        b.expire(30)
        self.assertFalse(b.processed_messages)
        self.assertFalse(b.forwarded_messages)
        self.assertFalse(any(b.received_messages.values()))
        connect(a, b, now=31)
        again = b.receive_tc(wire(message), interface_id='radio', source_address=a.originator, now=31)
        self.assertTrue(again.processed)
        self.assertIsNotNone(again.forward)

    def test_last_advertisement_is_withdrawn_by_empty_tc(self):
        a, b = router(1), router(2, will_routing=15)
        connect(a, b)
        self.assertIsNotNone(b.build_tc(now=0))
        old = b.ansn
        b.expire(7)
        empty = b.build_tc(now=7)
        self.assertIsNotNone(empty)
        self.assertEqual(empty.address_blocks, [])
        self.assertNotEqual(b.ansn, old)
        b.expire(16)
        self.assertFalse(b.tc_required)
        self.assertIsNone(b.build_tc(now=16))

    def test_attached_prefix_lookup_and_removal(self):
        a, b = router(1), router(2)
        connect(a, b)
        b.set_attached_network('172.16.0.0/16', metric=4, hops=2, now=0)
        tc = b.build_tc(now=0)
        a.receive_tc(wire(tc), interface_id='radio', source_address=b.originator, now=0)
        route = a.lookup_route('172.16.3.4')
        self.assertEqual((route.destination, route.metric, route.hops), (ip_network('172.16.0.0/16'), 5, 3))
        b.remove_attached_network('172.16.0.0/16', now=2)
        a.receive_tc(wire(b.build_tc(now=2)), interface_id='radio', source_address=b.originator, now=2)
        self.assertIsNone(a.lookup_route('172.16.3.4'))

    def test_broad_attached_prefix_preserves_manet_neighbors_and_host_routes(self):
        a, b = router(1), router(2)
        connect(a, b)
        a.set_attached_network('10.0.0.0/8', metric=4, now=0)
        self.assertTrue(a.neighbors[0].symmetric)
        self.assertEqual(a.lookup_route(b.originator).next_hop, b.originator)
        self.assertIsNone(a.lookup_route('10.9.9.9'))
        self.assertTrue(a.receive_hello(wire(b.build_hello('radio', now=1)),
                                      interface_id='radio', source_address=b.originator, now=1))
        self.assertTrue(b.receive_tc(wire(a.build_tc(now=1)), interface_id='radio',
                                     source_address=a.originator, now=1).accepted)
        self.assertEqual(b.lookup_route('10.9.9.9').destination, ip_network('10.0.0.0/8'))
        a.remove_attached_network('10.0.0.0/8', now=2)
        self.assertEqual(a.lookup_route(b.originator).next_hop, b.originator)
