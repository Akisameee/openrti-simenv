"""Directed routing examples with independently specified costs and next hops."""
import unittest
from ipaddress import ip_address, ip_network
from types import SimpleNamespace

from sim_env.protocols.olsrv2.information import (
    InterfaceParameters, LocalInterface, OLSRv2LinkTuple, OLSRv2NeighborTuple,
    OLSRv2TwoHopTuple,
)
from sim_env.protocols.olsrv2.routing import calculate_routes


def edge(source, target, metric, hops=1):
    return SimpleNamespace(originator=ip_address(source), destination=target,
                           metric=metric, hops=hops)


class RoutingTests(unittest.TestCase):
    def setup_graph(self):
        interfaces = {'radio': LocalInterface(frozenset([ip_network('10.0.0.1')]), True, InterfaceParameters())}
        # B's originator is separate from its actual receiving interface address.
        b = OLSRv2NeighborTuple(frozenset([ip_network('10.0.0.2')]), True,
                               originator=ip_address('10.9.0.2'), in_metric=9, out_metric=3, will_routing=7)
        link = OLSRv2LinkTuple(b.addresses, 6, 6, 12, in_metric=9, out_metric=3)
        return dict(interfaces=interfaces, links={'radio': (link,)}, neighbors=(b,),
                    two_hop=(), routers=(), routable=(), attached=(),
                    owned=frozenset([ip_network('10.0.0.1'), ip_network('10.9.0.1')]), now=0)

    def test_directed_backbone_and_real_next_hop(self):
        args = self.setup_graph()
        args['routers'] = (edge('10.9.0.2', ip_address('10.9.0.3'), 4),
                           edge('10.9.0.3', ip_address('10.9.0.4'), 2))
        routes = {r.destination: r for r in calculate_routes(**args)}
        result = routes[ip_network('10.9.0.4')]
        self.assertEqual((result.metric, result.hops), (9, 3))
        self.assertEqual(result.next_hop, ip_address('10.0.0.2'))
        self.assertEqual(result.local_address, ip_address('10.0.0.1'))
        self.assertEqual(result.interface_id, 'radio')
        args['routers'] = (edge('10.9.0.3', ip_address('10.9.0.2'), 1),)
        self.assertNotIn(ip_network('10.9.0.3'), {r.destination for r in calculate_routes(**args)})

    def test_leaf_addresses_are_not_transit_vertices(self):
        args = self.setup_graph()
        args['routable'] = (edge('10.9.0.2', ip_network('10.8.0.3'), 2),)
        args['routers'] = (edge('10.8.0.3', ip_address('10.9.0.4'), 1),)
        routes = {r.destination: r for r in calculate_routes(**args)}
        # A TC originator is a backbone vertex; address decorations cannot reach it.
        self.assertNotIn(ip_network('10.8.0.3'), routes)
        self.assertNotIn(ip_network('10.9.0.4'), routes)

    def test_heard_neighbor_originator_can_be_reached_as_routable_address(self):
        args = self.setup_graph()
        heard = OLSRv2NeighborTuple(frozenset([ip_network('10.0.0.3')]), False,
                                   originator=ip_address('10.9.0.3'))
        args['neighbors'] += (heard,)
        args['routable'] = (edge('10.9.0.2', ip_network('10.9.0.3'), 4),)
        routes = {r.destination: r for r in calculate_routes(**args)}
        route = routes[ip_network('10.9.0.3')]
        self.assertEqual((route.next_hop, route.metric, route.hops),
                         (ip_address('10.0.0.2'), 7, 2))

    def test_prefix_metric_hops_and_two_hop_fallback_priority(self):
        args = self.setup_graph()
        args['attached'] = (edge('10.9.0.2', ip_network('172.16.0.0/16'), 5, hops=3),)
        args['routable'] = (edge('10.9.0.2', ip_network('10.8.0.9'), 9),)
        args['two_hop'] = (OLSRv2TwoHopTuple(args['neighbors'][0].addresses,
                                          ip_network('10.8.0.9'), 6, 1, 1),)
        routes = {r.destination: r for r in calculate_routes(**args)}
        self.assertEqual((routes[ip_network('172.16.0.0/16')].metric,
                          routes[ip_network('172.16.0.0/16')].hops), (8, 4))
        self.assertEqual(routes[ip_network('10.8.0.9')].metric, 12)

    def test_lower_cost_interface_is_used_and_lost_link_removed(self):
        args = self.setup_graph()
        args['interfaces']['other'] = LocalInterface(frozenset([ip_network('10.1.0.1')]), True, InterfaceParameters())
        b = args['neighbors'][0]
        from dataclasses import replace
        args['neighbors'] = (replace(b, addresses=b.addresses | {ip_network('10.1.0.2')}, out_metric=1),)
        args['links']['other'] = (OLSRv2LinkTuple(frozenset([ip_network('10.1.0.2')]), 2, 2, 8,
                                               in_metric=1, out_metric=1),)
        routes = {r.destination: r for r in calculate_routes(**args)}
        self.assertEqual(routes[ip_network('10.9.0.2')].interface_id, 'other')
        args['now'] = 2
        routes = {r.destination: r for r in calculate_routes(**args)}
        self.assertEqual(routes[ip_network('10.9.0.2')].interface_id, 'radio')
