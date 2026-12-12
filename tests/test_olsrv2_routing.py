"""Directed routing examples with independently specified costs and next hops."""
import unittest
from ipaddress import ip_address, ip_network

from sim_env.protocols.olsrv2.common import LinkStatus, LocalIf, MetricKind
from sim_env.protocols.olsrv2.message import HelloAddress, HelloMessage, TCAddress, TCMessage
from sim_env.protocols.olsrv2.router import OLSRv2Router
from sim_env.protocols.olsrv2.topology import Topology


def peer(address, metric):
    return TCAddress(ip_network(address), roles=1, metric=metric)


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.topology = Topology(originator='10.9.0.1')
        self.topology.add_interface('radio', ['10.0.0.1'], now=0)
        self.router = OLSRv2Router(self.topology)
        # B's originator is separate from its actual receiving interface address.
        self.hello('10.9.0.2', ['10.0.0.2'], incoming=9, outgoing=3)
        self.b = self.topology.neighbors[0]

    def hello(
        self,
        originator,
        sending,
        *,
        other=(),
        interface='radio',
        incoming=1,
        outgoing=1,
        targets=(),
        validity=6,
        now=0,
    ):
        entries = {
            ip_network(address): HelloAddress(LocalIf.THIS_IF, None, None, {}, None)
            for address in sending
        }
        for address in other:
            entries[ip_network(address)] = HelloAddress(LocalIf.OTHER_IF, None, None, {}, None)
        if outgoing is not None:
            local = next(iter(self.topology.interfaces[interface].addresses))
            entries[local] = HelloAddress(None, LinkStatus.SYMMETRIC, None, {MetricKind.IN_LINK: outgoing}, None)
        for target in targets:
            metrics = {MetricKind.IN_NEIGHBOR: 1, MetricKind.OUT_NEIGHBOR: 1}
            entries[ip_network(target)] = HelloAddress(None, None, LinkStatus.SYMMETRIC, metrics, None)
        message = HelloMessage.from_entries(
            originator=ip_address(originator), validity=validity, willingness=(7, 7), entries=entries,
        )
        accepted = self.topology.receive_hello(
            HelloMessage(bytes(message)), interface_id=interface, source_address=sending[0],
            now=now, incoming_metric=incoming,
        )
        self.assertTrue(accepted)

    def advertise(self, originator, *addresses, ansn=1):
        tc = TCMessage.from_entries(
            originator=ip_address(originator), seq_num=ansn, ansn=ansn,
            validity=15, hop_limit=255, entries=addresses,
        )
        result = self.topology.receive_tc(
            TCMessage(bytes(tc)), now=0, interface_id='radio', source_address='10.0.0.2'
        )
        self.assertTrue(result.processed)

    def routes(self):
        return {route.destination: route for route in self.router.routes}

    def test_directed_backbone_and_real_next_hop(self):
        self.advertise(self.b.originator, peer('10.9.0.3', 4))
        self.advertise('10.9.0.3', peer('10.9.0.4', 2))
        result = self.routes()[ip_network('10.9.0.4')]
        self.assertEqual((result.metric, result.hops), (9, 3))
        self.assertEqual(result.next_hop, ip_address('10.0.0.2'))
        self.assertEqual(result.local_address, ip_address('10.0.0.1'))
        self.assertEqual(result.interface_id, 'radio')
        self.advertise(self.b.originator, ansn=2)
        self.advertise('10.9.0.3', peer(self.b.originator, 1), ansn=2)
        self.assertNotIn(ip_network('10.9.0.3'), self.routes())

    def test_leaf_addresses_are_not_transit_vertices(self):
        address = ip_network('10.8.0.3')
        self.advertise(self.b.originator, TCAddress(address, roles=2, metric=2))
        self.advertise('10.8.0.3', peer('10.9.0.4', 1))
        routes = self.routes()
        # A TC originator is a backbone vertex; address decorations cannot reach it.
        self.assertNotIn(address, routes)
        self.assertNotIn(ip_network('10.9.0.4'), routes)

    def test_heard_neighbor_originator_can_be_reached_as_routable_address(self):
        address = ip_network('10.9.0.3')
        self.hello(address.network_address, ['10.0.0.3'], outgoing=None)
        self.advertise(self.b.originator, TCAddress(address, roles=2, metric=4))
        route = self.routes()[address]
        self.assertEqual((route.next_hop, route.metric, route.hops),
                         (ip_address('10.0.0.2'), 7, 2))

    def test_prefix_metric_hops_and_two_hop_fallback_priority(self):
        prefix, address = ip_network('172.16.0.0/16'), ip_network('10.8.0.9')
        self.advertise(self.b.originator, TCAddress(prefix, metric=5, gateway_hops=3),
                       TCAddress(address, roles=2, metric=9))
        self.hello(self.b.originator, ['10.0.0.2'], incoming=9, outgoing=3, targets=[address])
        routes = self.routes()
        self.assertEqual((routes[prefix].metric, routes[prefix].hops), (8, 4))
        self.assertEqual(routes[address].metric, 12)

    def test_lower_cost_interface_is_used_and_lost_link_removed(self):
        self.topology.add_interface('other', ['10.1.0.1'], now=0)
        self.hello(self.b.originator, ['10.1.0.2'], other=['10.0.0.2'], interface='other', validity=2)
        self.assertEqual(len(self.b.links), 2)
        destination = ip_network(self.b.originator)
        self.assertEqual(self.routes()[destination].interface_id, 'other')
        self.topology.expire(2)
        graph = self.topology.graph
        self.assertEqual(graph[self.topology.originator][self.b.originator]['interface_id'], 'radio')
        self.assertEqual(self.router.lookup_route(self.b.originator).interface_id, 'radio')

    def test_equal_cost_prefers_fewer_hops_then_lower_next_hop(self):
        self.hello('10.9.0.3', ['10.0.0.3'])
        c = self.topology.neighborhood.neighbor_by_address[ip_network('10.0.0.3')]
        d, e = ip_address('10.9.0.4'), ip_address('10.9.0.5')
        self.advertise(self.b.originator, peer(d, 7), peer(e, 2))
        self.advertise(c.originator, peer(d, 9))
        self.advertise(e, peer(d, 5))

        route = self.routes()[ip_network(d)]
        self.assertEqual((route.metric, route.hops), (10, 2))
        self.assertEqual(route.next_hop, ip_address('10.0.0.2'))

        self.advertise(self.b.originator, peer(e, 2), ansn=2)
        route = self.routes()[ip_network(d)]
        self.assertEqual((route.hops, route.next_hop), (2, ip_address('10.0.0.3')))

    def test_merge_replaces_both_sources_and_keeps_the_new_target(self):
        self.hello(self.b.originator, ['10.0.0.2'], targets=['10.0.0.8'])
        self.hello('10.9.0.3', ['10.0.0.3'], targets=['10.0.0.9'])
        old_links = self.topology.links('radio')
        self.assertEqual(len(self.topology.two_hop('radio')), 2)
        self.hello(self.b.originator, ['10.0.0.2', '10.0.0.3'], targets=['10.0.0.4'], now=1)

        link, = self.topology.links('radio')
        neighbor, = self.topology.neighbors
        self.assertIs(link.neighbor, neighbor)
        self.assertEqual(neighbor.links, {link})
        self.assertIs(link.interface, self.topology.interfaces['radio'])
        for address in neighbor.addresses:
            self.assertIs(link.interface.link_by_address[address], link)
            self.assertIs(self.topology.neighborhood.neighbor_by_address[address], neighbor)
        for old in old_links:
            self.assertIsNone(old.neighbor)
            self.assertFalse(old.two_hop)
        target, = self.topology.two_hop('radio')
        self.assertEqual((target.address, target.expires, target.out_metric), (ip_network('10.0.0.4'), 7, 1))
        self.assertIs(target.link, link)
        self.assertEqual(self.topology.routing_mprs(), {neighbor.originator})
        self.assertEqual(self.routes()[target.address].hops, 2)

    def test_renewal_retains_identity_and_partial_hello_preserves_other_targets(self):
        self.hello(self.b.originator, ['10.0.0.2'], targets=['10.0.0.4', '10.0.0.5'])
        link, = self.topology.links('radio')
        target = link.two_hop[ip_network('10.0.0.4')]
        revision = self.topology.routing_revision
        self.hello(self.b.originator, ['10.0.0.2'], targets=['10.0.0.4'], now=1)
        self.assertIs(self.b, link.neighbor)
        self.assertIs(self.topology.links('radio')[0], link)
        self.assertIs(link.two_hop[target.address], target)
        self.assertEqual(target.expires, 7)
        self.assertEqual(self.topology.routing_revision, revision)
        self.assertEqual(self.topology.next_expiry, 6)
        self.topology.expire(6)
        self.assertEqual(link.two_hop, {target.address: target})

    def test_owning_an_unrefreshed_target_removes_its_earlier_deadline(self):
        self.hello(self.b.originator, ['10.0.0.2'], targets=['10.0.0.4'])
        self.hello(self.b.originator, ['10.0.0.2'], now=1)
        self.assertEqual(self.topology.next_expiry, 6)
        self.topology.add_address('radio', '10.0.0.4', now=2)
        self.assertFalse(self.topology.two_hop('radio'))
        self.assertEqual(self.topology.next_expiry, 7)
        self.topology.expire(6)
        self.assertTrue(self.b.symmetric)
        self.assertEqual(self.topology.next_expiry, 7)

    def test_lost_link_outlives_neighbor_and_can_be_reused(self):
        link, = self.topology.links('radio')
        self.topology.expire(6)
        self.assertIsNone(link.neighbor)
        self.assertFalse(self.b.links)
        self.assertFalse(self.topology.neighbors)
        self.assertFalse(self.topology.neighborhood.neighbor_by_address)
        self.assertEqual(link.status(6), LinkStatus.LOST)
        self.hello(self.b.originator, ['10.0.0.2'], now=7)
        self.assertIs(self.topology.links('radio')[0], link)
        self.assertIs(link.neighbor, self.topology.neighbors[0])
        self.assertFalse(self.topology.lost_neighbors)
        self.topology.expire(19)
        self.assertFalse(link.interface.links)
        self.assertFalse(link.interface.link_by_address)
        self.assertFalse(self.topology.lost_neighbors)

    def test_reconnect_on_other_interface_then_withdraw_old_address(self):
        self.topology.add_interface('other', ['10.1.0.1'], now=0)
        old, = self.topology.links('radio')
        self.topology.expire(6)
        self.assertIsNone(old.neighbor)
        self.hello(self.b.originator, ['10.1.0.2'], other=['10.0.0.2'], interface='other', now=7)
        neighbor, = self.topology.neighbors
        new, = self.topology.links('other')
        self.assertIs(old.neighbor, neighbor)
        self.assertEqual(neighbor.links, {old, new})
        self.hello(self.b.originator, ['10.1.0.2'], interface='other', now=8)
        self.assertIsNone(old.neighbor)
        self.assertFalse(old.interface.link_by_address)
        self.assertEqual(neighbor.links, {new})
        self.assertTrue(neighbor.symmetric)
        self.assertEqual(self.router.lookup_route(neighbor.originator).interface_id, 'other')
