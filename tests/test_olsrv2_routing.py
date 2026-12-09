"""Directed routing examples with independently specified costs and next hops."""
import unittest
from dataclasses import replace
from ipaddress import ip_address, ip_network

from sim_env.protocols.olsrv2.common import OLSRv2LinkTuple, OLSRv2NeighborTuple, OLSRv2TwoHopTuple
from sim_env.protocols.olsrv2.message import TCAddress, TCMessage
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
        self.b = OLSRv2NeighborTuple(frozenset([ip_network('10.0.0.2')]), True,
                               originator=ip_address('10.9.0.2'), in_metric=9, out_metric=3, will_routing=7)
        link = OLSRv2LinkTuple(self.b.addresses, 6, 6, 12, in_metric=9, out_metric=3)
        self.topology._neighbors = [self.b]
        self.topology._links['radio'] = [link]

    def advertise(self, originator, *addresses, ansn=1):
        tc = TCMessage(originator=ip_address(originator), seq_num=ansn, ansn=ansn, addresses=addresses)
        self.assertTrue(self.topology._apply_tc(tc, now=0, owned=self.topology.owned_addresses))

    def routes(self, now=0):
        self.topology._refresh_routing(now)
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
        self.topology._neighbors.append(OLSRv2NeighborTuple(frozenset([ip_network('10.0.0.3')]), False,
                                                           originator=address.network_address))
        self.advertise(self.b.originator, TCAddress(address, roles=2, metric=4))
        route = self.routes()[address]
        self.assertEqual((route.next_hop, route.metric, route.hops),
                         (ip_address('10.0.0.2'), 7, 2))

    def test_prefix_metric_hops_and_two_hop_fallback_priority(self):
        prefix, address = ip_network('172.16.0.0/16'), ip_network('10.8.0.9')
        self.advertise(self.b.originator, TCAddress(prefix, metric=5, gateway_hops=3),
                       TCAddress(address, roles=2, metric=9))
        self.topology._two_hop['radio'] = [OLSRv2TwoHopTuple(self.b.addresses, address, 6, 1, 1)]
        routes = self.routes()
        self.assertEqual((routes[prefix].metric, routes[prefix].hops), (8, 4))
        self.assertEqual(routes[address].metric, 12)

    def test_lower_cost_interface_is_used_and_lost_link_removed(self):
        self.topology.add_interface('other', ['10.1.0.1'], now=0)
        address = frozenset([ip_network('10.1.0.2')])
        self.topology._neighbors = [replace(self.b, addresses=self.b.addresses | address, out_metric=1)]
        self.topology._links['other'] = [OLSRv2LinkTuple(address, 2, 2, 8, in_metric=1, out_metric=1)]
        destination = ip_network(self.b.originator)
        self.assertEqual(self.routes()[destination].interface_id, 'other')
        self.topology.expire(2)
        graph = self.topology._graph
        self.assertEqual(graph[self.topology.originator][self.b.originator]['interface_id'], 'radio')
        self.assertEqual(self.router.lookup_route(self.b.originator).interface_id, 'radio')

    def test_equal_cost_prefers_fewer_hops_then_lower_next_hop(self):
        c = OLSRv2NeighborTuple(frozenset([ip_network('10.0.0.3')]), True,
                               originator=ip_address('10.9.0.3'), out_metric=1)
        self.topology._neighbors.append(c)
        self.topology._links['radio'].append(OLSRv2LinkTuple(c.addresses, 6, 6, 12, out_metric=1))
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
