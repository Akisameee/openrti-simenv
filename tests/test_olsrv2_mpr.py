"""Independent neighborhood-graph examples and RFC 7181 MPR properties."""
import unittest
from ipaddress import ip_address, ip_network

from sim_env.protocols.olsrv2.common import (
    OLSRv2LinkTuple, OLSRv2NeighborTuple, OLSRv2TwoHopTuple,
)
from sim_env.protocols.olsrv2.config import InterfaceParameters
from sim_env.protocols.olsrv2.topology.mpr import (
    _MPRCandidate, _MPRGraph, _flooding_graph, _routing_graph, _select_mprs,
)
from sim_env.protocols.olsrv2.topology.neighborhood import LocalInterface


def addr(last):
    return ip_network(f'10.0.0.{last}')


def candidate(last, metric=1, willingness=7, **edges):
    return _MPRCandidate(frozenset([addr(last)]), willingness, metric,
                     tuple((addr(int(target)), cost) for target, cost in edges.items()))


def link_to(neighbor, *targets, address=None, interface='radio'):
    local = LocalInterface(interface, frozenset([addr(1)]), True, InterfaceParameters())
    link = OLSRv2LinkTuple(
        neighbor.addresses if address is None else frozenset([address]),
        6, 6, 12, interface=local, in_metric=neighbor.in_metric, out_metric=neighbor.out_metric,
    )
    link.neighbor = neighbor
    neighbor.links.add(link)
    local.links.add(link)
    for target, expires, incoming, outgoing in targets:
        link.two_hop[target] = OLSRv2TwoHopTuple(target, expires, incoming, outgoing, link=link)
    return link


class MPRTests(unittest.TestCase):
    def assert_properties(self, graph, selected):
        eligible = [c for c in graph.candidates if c.willingness > 0]
        self.assertLessEqual(selected, {c.addresses for c in eligible})
        self.assertTrue(all(c.addresses in selected for c in eligible if c.willingness == 15))
        targets = {target for c in eligible for target, _ in c.edges}
        direct = dict(graph.direct)
        for target in targets:
            all_costs = [c.metric + cost for c in eligible for y, cost in c.edges if y == target]
            selected_costs = [c.metric + cost for c in eligible if c.addresses in selected
                              for y, cost in c.edges if y == target]
            if target in direct:
                all_costs.append(direct[target])
                selected_costs.append(direct[target])
            self.assertTrue(selected_costs)
            self.assertEqual(min(all_costs), min(selected_costs))

    def test_empty_and_always_without_two_hop(self):
        self.assertEqual(_select_mprs(_MPRGraph()), frozenset())
        graph = _MPRGraph((candidate(2, willingness=15), candidate(3)))
        result = _select_mprs(graph)
        self.assertEqual(result, frozenset([frozenset([addr(2)])]))
        self.assert_properties(graph, result)

    def test_diamond_deterministic_tie(self):
        first, second = candidate(2, **{'4': 1}), candidate(3, **{'4': 1})
        for candidates in ((first, second), (second, first)):
            graph = _MPRGraph(candidates)
            result = _select_mprs(graph)
            self.assertEqual(result, frozenset([first.addresses]))
            self.assert_properties(graph, result)

    def test_more_willing_cannot_replace_minimum_cost_coverage(self):
        low = candidate(2, willingness=1, **{'4': 1})
        high = candidate(3, willingness=14, **{'4': 9})
        graph = _MPRGraph((low, high))
        self.assertEqual(_select_mprs(graph), frozenset([low.addresses]))
        self.assert_properties(graph, _select_mprs(graph))

    def test_direct_address_can_still_need_cheaper_two_hop(self):
        via = candidate(2, **{'3': 1})
        for cost, expected in ((1, frozenset()), (2, frozenset()),
                               (9, frozenset([via.addresses]))):
            graph = _MPRGraph((via,), ((addr(3), cost),))
            self.assertEqual(_select_mprs(graph), expected)
            self.assert_properties(graph, expected)

    def test_never_and_multiple_minimum_cost_targets(self):
        graph = _MPRGraph((candidate(2, willingness=0, **{'5': 1}),
                               candidate(3, **{'5': 1, '6': 2}),
                               candidate(4, **{'6': 1})))
        result = _select_mprs(graph)
        self.assertEqual(result, frozenset([frozenset([addr(3)]), frozenset([addr(4)])]))
        self.assert_properties(graph, result)

    def test_incoming_and_outgoing_graphs_choose_different_neighbors(self):
        # Local<-B<-D costs 1+8, local<-C<-D costs 1+2.
        # Local->B->D costs 1+1, local->C->D costs 1+9.
        neighbors = [OLSRv2NeighborTuple(frozenset([addr(i)]), True,
                     originator=ip_address(f'10.0.0.{i}'), in_metric=1, out_metric=1,
                     will_flooding=7, will_routing=7) for i in (2, 3)]
        links = [
            link_to(neighbors[0], (addr(4), 6, 8, 1)),
            link_to(neighbors[1], (addr(4), 6, 2, 9)),
        ]
        flood = _flooding_graph(links, 0)
        route = _routing_graph(neighbors, 0)
        self.assertEqual(_select_mprs(flood), frozenset([neighbors[0].addresses]))
        self.assertEqual(_select_mprs(route), frozenset([neighbors[1].addresses]))
        self.assert_properties(flood, _select_mprs(flood))
        self.assert_properties(route, _select_mprs(route))

    def test_multiple_interface_two_hop_records_use_minimum_incoming_cost(self):
        neighbor = OLSRv2NeighborTuple(frozenset([addr(2), addr(3)]), True,
                   originator=ip_address('10.0.0.2'), in_metric=4, out_metric=5,
                   will_flooding=7, will_routing=7)
        link_to(neighbor, (addr(4), 6, 9, 1), address=addr(2))
        link_to(neighbor, (addr(4), 6, 2, 8), address=addr(3), interface='second')
        graph = _routing_graph([neighbor], 0)
        self.assertEqual(graph.candidates[0].edges, ((addr(4), 2),))
        self.assert_properties(graph, _select_mprs(graph))

    def test_never_neighbors_still_supply_direct_paths(self):
        willing = OLSRv2NeighborTuple(frozenset([addr(2)]), True,
                  originator=ip_address('10.0.0.2'), in_metric=1, out_metric=1,
                  will_flooding=7, will_routing=7)
        never = OLSRv2NeighborTuple(frozenset([addr(3)]), True,
                originator=ip_address('10.0.0.3'), in_metric=1, out_metric=1)
        neighbors = [willing, never]
        links = [link_to(willing, (addr(3), 6, 1, 1)), link_to(never)]
        graphs = (_flooding_graph(links, 0), _routing_graph(neighbors, 0))
        for graph in graphs:
            self.assertEqual([c.addresses for c in graph.candidates], [willing.addresses])
            self.assertEqual(graph.direct, ((addr(3), 1),))
            self.assertEqual(_select_mprs(graph), frozenset())
            self.assert_properties(graph, frozenset())

    def test_expired_and_unknown_second_hop_metrics_are_directional(self):
        neighbor = OLSRv2NeighborTuple(frozenset([addr(2)]), True,
                   originator=ip_address('10.0.0.2'), in_metric=1, out_metric=1,
                   will_flooding=7, will_routing=7)
        link = link_to(
            neighbor,
            (addr(4), 1, 1, 1),
            (addr(5), 6, None, 1),
            (addr(6), 6, 1, None),
            (addr(7), 6, None, None),
        )
        flood = _flooding_graph([link], 1)
        route = _routing_graph([neighbor], 1)
        self.assertEqual(flood.candidates[0].edges, ((addr(5), 1),))
        self.assertEqual(route.candidates[0].edges, ((addr(6), 1),))
        for graph in (flood, route):
            self.assertEqual(_select_mprs(graph), frozenset([neighbor.addresses]))
            self.assert_properties(graph, _select_mprs(graph))

    def test_flooding_selections_union_separate_local_interfaces(self):
        neighbors = [OLSRv2NeighborTuple(frozenset([addr(i)]), True,
                     originator=ip_address(f'10.0.0.{i}'), in_metric=1, out_metric=1,
                     will_flooding=7, will_routing=7) for i in (2, 3)]
        selected = set()
        for neighbor in neighbors:
            link = link_to(neighbor, (addr(4), 6, 1, 1))
            graph = _flooding_graph([link], 0)
            result = _select_mprs(graph)
            self.assertEqual(result, frozenset([neighbor.addresses]))
            self.assert_properties(graph, result)
            selected.update(result)
        self.assertEqual(selected, {neighbor.addresses for neighbor in neighbors})

    def test_unknown_originator_cannot_be_selected_even_if_always(self):
        neighbor = OLSRv2NeighborTuple(frozenset([addr(2)]), True,
                   in_metric=1, out_metric=1, will_flooding=15, will_routing=15)
        link = link_to(neighbor, (addr(4), 6, 1, 1))
        graphs = (_flooding_graph([link], 0), _routing_graph([neighbor], 0))
        for graph in graphs:
            self.assertEqual(graph, _MPRGraph())
            self.assertEqual(_select_mprs(graph), frozenset())
