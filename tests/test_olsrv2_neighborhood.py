"""OLSRv2 neighbor discovery using actual HELLO byte exchanges, without RTI."""
import unittest
from ipaddress import ip_address, ip_network
from unittest.mock import patch

from sim_env.protocols.olsrv2.common import LinkStatus, LocalIf
from sim_env.protocols.olsrv2.message import AddressBlock, HelloMessage, ManetMessage, ManetPacket, TLV, TLVBlock
from sim_env.protocols.olsrv2.topology import Topology


def receive_hello(topology, message, **context):
    try:
        hello = HelloMessage(bytes(message))
    except ValueError:
        return False
    return topology.receive_hello(hello, **context)


def node(address, **kwargs):
    instance = Topology(originator=address, address_family=ip_address(address).version, **kwargs)
    instance.add_interface('radio', [address], now=0)
    return instance


def exchange(sender, receiver, source, now=0, interface='radio', receive_interface='radio', **kwargs):
    message = sender.prepare_hello(interface, now=now)
    decoded = ManetPacket(bytes(ManetPacket(messages=[message]))).messages[0]
    return receive_hello(receiver, decoded, interface_id=receive_interface,
                                  source_address=source, now=now, **kwargs)


def pair(a, b, aa='10.0.0.1', ba='10.0.0.2', now=0):
    exchange(a, b, aa, now)
    exchange(b, a, ba, now)
    exchange(a, b, aa, now)


def snapshot(instance):
    # Values must be captured before the next in-place update.
    return (
        {key: iface.addresses for key, iface in instance.interfaces.items()},
        frozenset(
            (n.addresses, n.originator, n.symmetric, n.in_metric, n.out_metric, n.routing_mpr_selector)
            for n in instance.neighbors
        ),
        frozenset(
            (
                key, link.neighbor_addresses, link.heard_until, link.symmetric_until, link.expires,
                link.in_metric, link.out_metric, link.flooding_mpr_selector,
                frozenset((t.address, t.expires, t.in_metric, t.out_metric) for t in link.two_hop.values()),
            )
            for key, iface in instance.interfaces.items()
            for link in iface.links
        ),
        dict(instance.lost_neighbors), instance.next_expiry,
        instance.flooding_mprs(), instance.routing_mprs(), instance.routing_revision,
    )


def hello(
    *,
    local=('10.0.0.2',),
    other=(),
    reports=(),
    originator='10.0.0.2',
    willingness=b'\x77',
):
    blocks = []
    for addresses, value in ((local, b'\0'), (other, b'\1')):
        for address in addresses:
            blocks.append(AddressBlock.from_entries({ip_network(address): [TLV(type=2, value=value)]}))
    for address, tlvs in reports:
        blocks.append(AddressBlock.from_entries({ip_network(address): tlvs}))
    times = [TLV(type=1, value=b'\x64')]
    if willingness is not None:
        times.append(TLV(type=7, value=willingness))
    return ManetMessage(originator=ip_address(originator).packed if originator else None,
                        tlv_block=TLVBlock(tlvs=times), address_blocks=blocks)


def symmetric(address, metric=b'\x80\x00', mpr=None):
    tlvs = [TLV(type=3, value=b'\1')]
    if metric is not None:
        tlvs.append(TLV(type=7, value=metric))
    if mpr is not None:
        tlvs.append(TLV(type=8, value=mpr))
    return address, tlvs


class NeighborhoodTests(unittest.TestCase):
    def test_hello_revision_tracks_actual_local_addresses_and_willingness(self):
        a = node('10.0.0.1')
        a.add_interface('second', ['10.1.0.1'], now=0)
        names = ('radio', 'second')
        initial = {name: a.hello_revision(name) for name in names}
        a.add_address('radio', '10.0.0.9', now=0)
        for name, role in zip(names, (LocalIf.THIS_IF, LocalIf.OTHER_IF)):
            message = a.prepare_hello(name, now=0, periodic=False)
            entries = HelloMessage(bytes(message)).read_addresses(a.metric_type)
            self.assertEqual(entries[ip_network('10.0.0.9')].local_if, role)
            self.assertEqual(a.hello_revision(name), initial[name] + 1)
        a.set_willingness(flooding=0, routing=7, now=1)
        a.set_willingness(flooding=0, routing=7, now=1)
        for name in names:
            self.assertEqual(a.prepare_hello(name, now=1).willingness, (0, 7))
            self.assertEqual(a.hello_revision(name), initial[name] + 2)
        a.remove_address('radio', '10.0.0.9', now=2)
        a.expire(8)
        for name in names:
            self.assertEqual(a.hello_revision(name), initial[name] + 3)

    def test_hello_revision_distinguishes_selectors_from_our_mprs(self):
        a = node('10.0.0.1')
        a.add_interface('second', ['10.1.0.1'], now=0)
        context = dict(interface_id='radio', source_address='10.0.0.2', now=0)
        report = symmetric('10.0.0.1')
        before = a.hello_revision('second')
        self.assertTrue(receive_hello(a, hello(reports=[report]), **context))
        self.assertEqual(a.hello_revision('second'), before + 1)
        radio, second = a.hello_revision('radio'), a.hello_revision('second')
        selector = symmetric('10.0.0.1', mpr=b'\x03')
        self.assertTrue(receive_hello(a, hello(reports=[selector]), **context))
        self.assertTrue(a.advertised_addresses)
        self.assertEqual(a.hello_revision('radio'), radio)
        self.assertEqual(a.hello_revision('second'), second)
        target = symmetric('10.0.0.8', metric=b'\x30\x00')
        self.assertTrue(receive_hello(a, hello(reports=[selector, target]), **context))
        self.assertEqual(a.hello_revision('radio'), radio + 1)
        self.assertEqual(a.hello_revision('second'), second)
        a.expire(6)
        self.assertEqual(a.hello_revision('radio'), radio + 2)
        self.assertEqual(a.hello_revision('second'), second + 1)
        a.expire(12)
        self.assertEqual(a.hello_revision('radio'), radio + 3)
        self.assertEqual(a.hello_revision('second'), second + 2)

    def test_asymmetric_metrics_cross_wire(self):
        a, b = node('10.0.0.1', default_in_metric=3), node('10.0.0.2', default_in_metric=7)
        pair(a, b)
        self.assertEqual((a.links('radio')[0].in_metric, a.links('radio')[0].out_metric), (3, 7))
        self.assertEqual((b.links('radio')[0].in_metric, b.links('radio')[0].out_metric), (7, 3))
        self.assertEqual(a.neighbors[0].originator, ip_address('10.0.0.2'))
        a.set_incoming_metric('radio', '10.0.0.2', 257, now=1)
        self.assertEqual(a.links('radio')[0].in_metric, 258)
        exchange(a, b, '10.0.0.1', now=1)
        self.assertEqual(b.links('radio')[0].out_metric, 258)

    def test_three_nodes_learn_selectors_only_through_hello(self):
        a, b, c = (node(f'10.0.0.{i}') for i in (1, 2, 3))
        pair(a, b)
        pair(b, c, '10.0.0.2', '10.0.0.3')
        exchange(b, a, '10.0.0.2')
        self.assertEqual(a.flooding_mprs(), frozenset([b.originator]))
        self.assertEqual(a.routing_mprs(), frozenset([b.originator]))
        neighbor_a = next(n for n in b.neighbors if n.originator == a.originator)
        self.assertFalse(neighbor_a.routing_mpr_selector)
        exchange(a, b, '10.0.0.1')
        self.assertTrue(next(n for n in b.neighbors if n.originator == a.originator).routing_mpr_selector)
        self.assertTrue(next(l for l in b.links('radio') if ip_network('10.0.0.1') in l.neighbor_addresses).flooding_mpr_selector)
        a.set_willingness(flooding=0, routing=0, now=1)
        self.assertEqual(a.will_flooding, 0)

    def test_invalid_extensions_do_not_advance_or_mutate(self):
        a, b = node('10.0.0.1'), node('10.0.0.2')
        pair(a, b)
        before = snapshot(a)
        message = ManetMessage(bytes(b.prepare_hello('radio', now=0)))
        message.size = None
        message.tlv_block.length = None
        message.tlv_block.tlvs.append(TLV(type=7, value=b'\x77'))
        self.assertFalse(receive_hello(a, message, interface_id='radio', source_address='10.0.0.2', now=10))
        self.assertEqual(snapshot(a), before)

    def test_unknown_metric_type_does_not_invent_outgoing_metric(self):
        a, b = node('10.0.0.1'), node('10.0.0.2', metric_type=1)
        pair(a, b)
        self.assertIsNone(a.links('radio')[0].out_metric)
        self.assertNotEqual(a.links('radio')[0].status(0), LinkStatus.SYMMETRIC)
        self.assertFalse(a.routing_mprs())

    def test_ipv6_hello_exchange(self):
        a, b = node('2001:db8::1'), node('2001:db8::2')
        pair(a, b, '2001:db8::1', '2001:db8::2')
        self.assertTrue(a.neighbors[0].symmetric)
        self.assertEqual(a.neighbors[0].originator, b.originator)

    def test_refresh_only_does_not_recompute_mpr(self):
        a, b = node('10.0.0.1'), node('10.0.0.2', will_flooding=15, will_routing=15)
        pair(a, b)
        with patch.object(a.neighborhood, 'refresh_mprs', side_effect=AssertionError('unchanged MPR graph')):
            exchange(b, a, '10.0.0.2', now=1)
            a.prepare_hello('radio', now=1)
        self.assertEqual(a.routing_mprs(), frozenset([b.originator]))
        a.expire(20)
        self.assertFalse(a.routing_mprs())
        self.assertFalse(a.flooding_mprs())

    def test_metric_setter_does_not_create_neighbors(self):
        a = node('10.0.0.1')
        before = snapshot(a)
        with self.assertRaises(ValueError):
            a.set_incoming_metric('radio', '10.0.0.2', 1, now=2)
        self.assertEqual(snapshot(a), before)

    def test_partial_advertisement_preserves_then_explicitly_revokes_selectors(self):
        a = node('10.0.0.1')
        first = hello(reports=[symmetric('10.0.0.1', mpr=b'\x83'),
                               symmetric('10.0.0.9', metric=b'\x30\x00')])
        self.assertTrue(receive_hello(a, first, interface_id='radio', source_address='10.0.0.2', now=0))
        self.assertTrue(a.links('radio')[0].flooding_mpr_selector)
        self.assertTrue(a.neighbors[0].routing_mpr_selector)
        self.assertEqual(len(a.two_hop('radio')), 1)
        self.assertTrue(receive_hello(a, hello(), interface_id='radio', source_address='10.0.0.2', now=1))
        self.assertTrue(a.neighbors[0].routing_mpr_selector)
        self.assertEqual(a.links('radio')[0].out_metric, 1)
        self.assertEqual(a.two_hop('radio')[0].expires, 6)
        self.assertTrue(receive_hello(a, hello(reports=[symmetric('10.0.0.1')]),
                        interface_id='radio', source_address='10.0.0.2', now=2))
        self.assertFalse(a.links('radio')[0].flooding_mpr_selector)
        self.assertFalse(a.neighbors[0].routing_mpr_selector)
        self.assertEqual(a.two_hop('radio')[0].expires, 6)

    def test_explicit_local_address_without_metric_demotes_and_can_recover(self):
        for report in (symmetric('10.0.0.1', metric=None),
                       ('10.0.0.1', [TLV(type=3, value=b'\2')]),
                       ('10.0.0.1', [TLV(type=4, value=b'\1')]), ('10.0.0.1', [])):
            with self.subTest(report=report):
                a = node('10.0.0.1')
                initial = hello(reports=[symmetric('10.0.0.1')])
                receive_hello(a, initial, interface_id='radio', source_address='10.0.0.2', now=0)
                receive_hello(a, hello(reports=[report]), interface_id='radio', source_address='10.0.0.2', now=1)
                self.assertIsNone(a.links('radio')[0].out_metric)
                self.assertFalse(a.neighbors[0].symmetric)
                receive_hello(a, initial, interface_id='radio', source_address='10.0.0.2', now=2)
                self.assertTrue(a.neighbors[0].symmetric)

    def test_conflicting_cross_block_metrics_and_invalid_mpr_are_atomic(self):
        a = node('10.0.0.1')
        a.add_address('radio', '10.0.0.10', now=0)
        initial = hello(reports=[symmetric('10.0.0.1')])
        receive_hello(a, initial, interface_id='radio', source_address='10.0.0.2', now=0)
        for reports in (
            [symmetric('10.0.0.1'), symmetric('10.0.0.1', metric=b'\x80\x01')],
            [symmetric('10.0.0.1'), symmetric('10.0.0.10', metric=b'\x80\x01')],
            [('10.0.0.1', [TLV(type=3, value=b'\2'), TLV(type=8, value=b'\1')])],
        ):
            before = snapshot(a)
            self.assertFalse(receive_hello(a, hello(reports=reports), interface_id='radio',
                             source_address='10.0.0.2', now=20))
            self.assertEqual(snapshot(a), before)

    def test_originator_inference_ambiguity_and_identity_replacement(self):
        a = node('10.0.0.1')
        receive_hello(a, hello(originator=None), interface_id='radio', source_address='10.0.0.2', now=0)
        self.assertEqual(a.neighbors[0].originator, ip_address('10.0.0.2'))
        ambiguous = hello(originator=None, local=('10.0.0.3', '10.0.0.4'))
        receive_hello(a, ambiguous, interface_id='radio', source_address='10.0.0.3', now=1)
        self.assertIsNone(next(n for n in a.neighbors if ip_network('10.0.0.3') in n.addresses).originator)
        receive_hello(a, hello(local=('10.0.0.5',), originator='10.0.0.2'), interface_id='radio',
                        source_address='10.0.0.5', now=2)
        self.assertFalse(any(ip_network('10.0.0.2') in l.neighbor_addresses for l in a.links('radio')))
        self.assertEqual(next(n for n in a.neighbors if n.originator == ip_address('10.0.0.2')).addresses,
                         frozenset([ip_network('10.0.0.5')]))

    def test_multi_interface_removal_retains_neighbor_and_aggregates_metrics(self):
        a, b = node('10.0.0.1'), node('10.0.0.2', will_flooding=15, will_routing=15)
        a.add_interface('second', ['10.1.0.1'], now=0)
        b.add_interface('second', ['10.1.0.2'], now=0)
        pair(a, b)
        for sender, receiver, source, cost in ((a, b, '10.1.0.1', 4),
                                               (b, a, '10.1.0.2', 3),
                                               (a, b, '10.1.0.1', 4)):
            exchange(sender, receiver, source, interface='second', receive_interface='second', incoming_metric=cost)
        self.assertEqual(len(a.neighbors), 1)
        self.assertEqual(a.neighbors[0].in_metric, 1)
        a.remove_interface('radio', now=1)
        self.assertTrue(a.neighbors[0].symmetric)
        self.assertEqual((a.neighbors[0].in_metric, a.neighbors[0].out_metric), (3, 4))
        self.assertEqual(a.flooding_mprs('second'), frozenset([b.originator]))
        self.assertEqual(a.routing_mprs(), frozenset([b.originator]))

    def test_new_local_address_removes_two_hop_target_and_mpr_immediately(self):
        a = node('10.0.0.1')
        receive_hello(a, hello(reports=[symmetric('10.0.0.1'),
                                      symmetric('10.0.0.9', metric=b'\x30\0')]),
                        interface_id='radio', source_address='10.0.0.2', now=0)
        self.assertTrue(a.routing_mprs())
        a.add_address('radio', '10.0.0.9', now=1)
        self.assertFalse(a.two_hop('radio'))
        self.assertFalse(a.routing_mprs())
        self.assertFalse(a.flooding_mprs())

    def test_adding_multi_address_interface_updates_tc_content_once(self):
        a = node('10.0.0.1')
        peers = ('10.0.0.2', '10.0.0.3')
        for peer in peers:
            message = hello(local=(peer,), originator=peer,
                            reports=[symmetric('10.0.0.1', mpr=b'\x02')])
            self.assertTrue(receive_hello(a, message, interface_id='radio', source_address=peer, now=0))
        self.assertEqual(len(a.advertised_addresses), 2)
        previous = a.ansn

        a.add_interface('second', peers, now=1)

        self.assertEqual(a.ansn, (previous + 1) & 0xffff)
        self.assertFalse(a.advertised_addresses)
        self.assertFalse(a.links('radio'))
        self.assertFalse(a.lost_neighbors)

    def test_standalone_local_originator_is_owned_and_neighbor_originator_conflicts_removed(self):
        a = Topology(originator='10.9.0.1')
        a.add_interface('radio', ['10.0.0.1'], now=0)
        before = snapshot(a)
        self.assertFalse(receive_hello(a, hello(originator='10.9.0.1'), interface_id='radio',
                         source_address='10.0.0.2', now=0))
        self.assertEqual(snapshot(a), before)
        receive_hello(a, hello(originator='10.9.0.2', reports=[symmetric('10.0.0.1')]),
                        interface_id='radio', source_address='10.0.0.2', now=0)
        a.add_address('radio', '10.9.0.2', now=1)
        self.assertFalse(a.neighbors)
        self.assertFalse(a.links('radio'))

    def test_neighbor_merge_replaces_old_two_hop_and_directional_state(self):
        a = node('10.0.0.1')
        for peer, target in (('10.0.0.2', '10.0.0.8'), ('10.0.0.3', '10.0.0.9')):
            receive_hello(a, hello(local=(peer,), originator=peer,
                           reports=[symmetric('10.0.0.1'), symmetric(target, metric=b'\x30\0')]),
                            interface_id='radio', source_address=peer, now=0, incoming_metric=7)
        self.assertEqual(len(a.two_hop('radio')), 2)
        merged = hello(local=('10.0.0.2', '10.0.0.3'), reports=[symmetric('10.0.0.1', metric=b'\x80\x02')])
        receive_hello(a, merged, interface_id='radio', source_address='10.0.0.2', now=1, incoming_metric=4)
        self.assertEqual(len(a.neighbors), 1)
        self.assertEqual((a.neighbors[0].in_metric, a.neighbors[0].out_metric), (4, 3))
        self.assertFalse(a.two_hop('radio'))
        self.assertFalse(a.routing_mprs())

    def test_nhdp_only_refresh_does_not_reset_existing_extension_metrics(self):
        a = node('10.0.0.1')
        reports = [symmetric('10.0.0.1'), symmetric('10.0.0.9', metric=b'\x30\x04')]
        receive_hello(a, hello(reports=reports), interface_id='radio', source_address='10.0.0.2', now=0)
        nhdp_only = hello(willingness=None,
                          reports=[symmetric('10.0.0.1', metric=None), symmetric('10.0.0.9', metric=None)])
        receive_hello(a, nhdp_only, interface_id='radio', source_address='10.0.0.2', now=1)
        self.assertEqual((a.two_hop('radio')[0].in_metric, a.two_hop('radio')[0].out_metric), (5, 5))
        self.assertEqual(a.two_hop('radio')[0].expires, 7)
        self.assertEqual(a.neighbors[0].will_routing, 7)
