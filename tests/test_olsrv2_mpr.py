"""Independent neighborhood-graph examples and RFC 7181 MPR properties."""
import unittest
from ipaddress import ip_network

from sim_env.protocols.olsrv2.mpr import (
    Candidate, NeighborGraph, select_mprs, flooding_graph, routing_graph,
)
from sim_env.protocols.olsrv2.information import (
    OLSRv2LinkTuple, OLSRv2NeighborTuple, OLSRv2TwoHopTuple,
)
from ipaddress import ip_address


def addr(last):
    return ip_network(f'10.0.0.{last}')


def candidate(last, metric=1, willingness=7, **edges):
    return Candidate(frozenset([addr(last)]), willingness, metric,
                     tuple((addr(int(target)), cost) for target, cost in edges.items()))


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
        self.assertEqual(select_mprs(NeighborGraph()), frozenset())
        graph = NeighborGraph((candidate(2, willingness=15), candidate(3)))
        result = select_mprs(graph)
        self.assertEqual(result, frozenset([frozenset([addr(2)])]))
        self.assert_properties(graph, result)

    def test_diamond_deterministic_tie(self):
        first, second = candidate(2, **{'4': 1}), candidate(3, **{'4': 1})
        for candidates in ((first, second), (second, first)):
            graph = NeighborGraph(candidates)
            result = select_mprs(graph)
            self.assertEqual(result, frozenset([first.addresses]))
            self.assert_properties(graph, result)

    def test_more_willing_cannot_replace_minimum_cost_coverage(self):
        low = candidate(2, willingness=1, **{'4': 1})
        high = candidate(3, willingness=14, **{'4': 9})
        graph = NeighborGraph((low, high))
        self.assertEqual(select_mprs(graph), frozenset([low.addresses]))
        self.assert_properties(graph, select_mprs(graph))

    def test_direct_address_can_still_need_cheaper_two_hop(self):
        via = candidate(2, **{'3': 1})
        for cost, expected in ((1, frozenset()), (2, frozenset()),
                               (9, frozenset([via.addresses]))):
            graph = NeighborGraph((via,), ((addr(3), cost),))
            self.assertEqual(select_mprs(graph), expected)
            self.assert_properties(graph, expected)

    def test_never_and_multiple_minimum_cost_targets(self):
        graph = NeighborGraph((candidate(2, willingness=0, **{'5': 1}),
                               candidate(3, **{'5': 1, '6': 2}),
                               candidate(4, **{'6': 1})))
        result = select_mprs(graph)
        self.assertEqual(result, frozenset([frozenset([addr(3)]), frozenset([addr(4)])]))
        self.assert_properties(graph, result)

    def test_incoming_and_outgoing_graphs_choose_different_neighbors(self):
        # Local<-B<-D costs 1+8, local<-C<-D costs 1+2.
        # Local->B->D costs 1+1, local->C->D costs 1+9.
        neighbors = [OLSRv2NeighborTuple(frozenset([addr(i)]), True,
                     originator=ip_address(f'10.0.0.{i}'), in_metric=1, out_metric=1,
                     will_flooding=7, will_routing=7) for i in (2, 3)]
        links = [OLSRv2LinkTuple(n.addresses, 6, 6, 12, in_metric=1, out_metric=1)
                 for n in neighbors]
        two_hop = [OLSRv2TwoHopTuple(neighbors[0].addresses, addr(4), 6, 8, 1),
                   OLSRv2TwoHopTuple(neighbors[1].addresses, addr(4), 6, 2, 9)]
        flood = flooding_graph(links, neighbors, two_hop, 0)
        route = routing_graph(neighbors, two_hop, 0)
        self.assertEqual(select_mprs(flood), frozenset([neighbors[0].addresses]))
        self.assertEqual(select_mprs(route), frozenset([neighbors[1].addresses]))
        self.assert_properties(flood, select_mprs(flood))
        self.assert_properties(route, select_mprs(route))

    def test_multiple_interface_two_hop_records_use_minimum_incoming_cost(self):
        neighbor = OLSRv2NeighborTuple(frozenset([addr(2), addr(3)]), True,
                   originator=ip_address('10.0.0.2'), in_metric=4, out_metric=5,
                   will_flooding=7, will_routing=7)
        two_hop = [OLSRv2TwoHopTuple(frozenset([addr(2)]), addr(4), 6, 9, 1),
                   OLSRv2TwoHopTuple(frozenset([addr(3)]), addr(4), 6, 2, 8)]
        graph = routing_graph([neighbor], two_hop, 0)
        self.assertEqual(graph.candidates[0].edges, ((addr(4), 2),))
        self.assert_properties(graph, select_mprs(graph))

    def test_never_neighbors_still_supply_direct_paths(self):
        willing = OLSRv2NeighborTuple(frozenset([addr(2)]), True,
                  originator=ip_address('10.0.0.2'), in_metric=1, out_metric=1,
                  will_flooding=7, will_routing=7)
        never = OLSRv2NeighborTuple(frozenset([addr(3)]), True,
                originator=ip_address('10.0.0.3'), in_metric=1, out_metric=1)
        neighbors = [willing, never]
        links = [OLSRv2LinkTuple(n.addresses, 6, 6, 12, in_metric=1, out_metric=1)
                 for n in neighbors]
        two_hop = [OLSRv2TwoHopTuple(willing.addresses, addr(3), 6, 1, 1)]
        graphs = (flooding_graph(links, neighbors, two_hop, 0),
                  routing_graph(neighbors, two_hop, 0))
        for graph in graphs:
            self.assertEqual([c.addresses for c in graph.candidates], [willing.addresses])
            self.assertEqual(graph.direct, ((addr(3), 1),))
            self.assertEqual(select_mprs(graph), frozenset())
            self.assert_properties(graph, frozenset())

    def test_expired_and_unknown_second_hop_metrics_are_directional(self):
        neighbor = OLSRv2NeighborTuple(frozenset([addr(2)]), True,
                   originator=ip_address('10.0.0.2'), in_metric=1, out_metric=1,
                   will_flooding=7, will_routing=7)
        link = OLSRv2LinkTuple(neighbor.addresses, 6, 6, 12, in_metric=1, out_metric=1)
        two_hop = [OLSRv2TwoHopTuple(neighbor.addresses, addr(4), 1, 1, 1),
                   OLSRv2TwoHopTuple(neighbor.addresses, addr(5), 6, None, 1),
                   OLSRv2TwoHopTuple(neighbor.addresses, addr(6), 6, 1, None),
                   OLSRv2TwoHopTuple(neighbor.addresses, addr(7), 6, None, None)]
        flood = flooding_graph([link], [neighbor], two_hop, 1)
        route = routing_graph([neighbor], two_hop, 1)
        self.assertEqual(flood.candidates[0].edges, ((addr(5), 1),))
        self.assertEqual(route.candidates[0].edges, ((addr(6), 1),))
        for graph in (flood, route):
            self.assertEqual(select_mprs(graph), frozenset([neighbor.addresses]))
            self.assert_properties(graph, select_mprs(graph))

    def test_flooding_selections_union_separate_local_interfaces(self):
        neighbors = [OLSRv2NeighborTuple(frozenset([addr(i)]), True,
                     originator=ip_address(f'10.0.0.{i}'), in_metric=1, out_metric=1,
                     will_flooding=7, will_routing=7) for i in (2, 3)]
        selected = set()
        for neighbor in neighbors:
            link = OLSRv2LinkTuple(neighbor.addresses, 6, 6, 12,
                                  in_metric=1, out_metric=1)
            two_hop = [OLSRv2TwoHopTuple(neighbor.addresses, addr(4), 6, 1, 1)]
            graph = flooding_graph([link], neighbors, two_hop, 0)
            result = select_mprs(graph)
            self.assertEqual(result, frozenset([neighbor.addresses]))
            self.assert_properties(graph, result)
            selected.update(result)
        self.assertEqual(selected, {neighbor.addresses for neighbor in neighbors})

    def test_unknown_originator_cannot_be_selected_even_if_always(self):
        neighbor = OLSRv2NeighborTuple(frozenset([addr(2)]), True,
                   in_metric=1, out_metric=1, will_flooding=15, will_routing=15)
        link = OLSRv2LinkTuple(neighbor.addresses, 6, 6, 12, in_metric=1, out_metric=1)
        two_hop = [OLSRv2TwoHopTuple(neighbor.addresses, addr(4), 6, 1, 1)]
        graphs = (flooding_graph([link], [neighbor], two_hop, 0),
                  routing_graph([neighbor], two_hop, 0))
        for graph in graphs:
            self.assertEqual(graph, NeighborGraph())
            self.assertEqual(select_mprs(graph), frozenset())
