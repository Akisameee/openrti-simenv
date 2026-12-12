"""Shortest paths and destination lookup over an OLSRv2 topology."""
from dataclasses import replace
from ipaddress import ip_address, ip_network
from itertools import chain

import networkx as nx

from .common import IPAddress, NetworkAddress, Route
from .topology import Topology


class OLSRv2Router:
    """Cache selected routes from a topology maintained by the control plane."""

    def __init__(self, topology: Topology):
        self._topology = topology
        self._routes: tuple[Route, ...] = ()
        self._routing_revision = -1

    @property
    def routes(self) -> tuple[Route, ...]:
        revision = self._topology.routing_revision
        if revision != self._routing_revision:
            self._routes = _calculate_routes(self._topology)
            self._routing_revision = revision
        return self._routes

    def lookup_route(self, destination) -> Route | None:
        address = ip_address(destination)
        if address.version != self._topology.address_family:
            raise ValueError('destination address family differs from instance')
        if any(address in prefix for prefix in self._topology.owned_addresses):
            return None
        route = max(
            (route for route in self.routes if address in route.destination),
            key=lambda route: route.destination.prefixlen,
            default=None,
        )
        if route is not None and any(
            address in prefix and route.destination.prefixlen <= prefix.prefixlen
            for prefix in self._topology.local_attached
        ):
            return None
        return route


def _shortest_paths(topology: Topology) -> dict[IPAddress, Route]:
    graph = topology.graph
    originator = topology.originator
    # A shortest path has fewer than len(graph) hops. Encode metric first, hops second.
    scale = len(graph)
    predecessors, distances = nx.dijkstra_predecessor_and_distance(
        graph,
        originator,
        weight=lambda _, __, edge: edge['metric'] * scale + 1,
    )
    paths = {}
    for target in sorted(distances.keys() - {originator}, key=distances.__getitem__):
        parents = predecessors[target]
        if originator in parents:
            edge = graph[originator][target]
            paths[target] = Route(
                ip_network(target),
                edge['next_hop'],
                edge['interface_id'],
                edge['local_address'],
                edge['metric'],
                1
            )
        else:
            # The candidate paths to this target tie on metric and hops.
            first = min((paths[parent] for parent in parents), key=lambda route: route.next_hop_rank)
            metric, hops = divmod(distances[target], scale)
            paths[target] = replace(first, destination=ip_network(target), metric=metric, hops=hops)
    return paths


def _calculate_routes(topology: Topology) -> tuple[Route, ...]:
    paths = _shortest_paths(topology)
    backbone = {
        node
        for node, degree in topology.graph.out_degree()
        if node != topology.originator and degree
    }
    routes = {path.destination: path for path in paths.values()}
    owned, local_attached = topology.owned_addresses, topology.local_attached

    def retain(table: dict[NetworkAddress, Route], route: Route) -> None:
        current = table.get(route.destination)
        if current is None or route.rank < current.rank:
            table[route.destination] = route

    def add_terminal(route: Route) -> None:
        destination = route.destination
        if destination in local_attached or any(destination.subnet_of(address) for address in owned):
            return
        if (
            destination.prefixlen == destination.max_prefixlen
            and (destination.network_address in backbone or destination.network_address in paths)
        ):
            return
        retain(routes, route)

    for route in topology.direct_routes:
        add_terminal(route)
    for item in chain(topology.routable, topology.remote_attached):
        path = paths.get(item.originator)
        if path is not None:
            add_terminal(
                replace(
                    path,
                    destination=item.destination,
                    metric=path.metric + item.metric,
                    hops=path.hops + getattr(item, 'hops', 1)
                )
            )

    fallback = {}
    for neighbor, destination, metric in topology.two_hop_destinations():
        path = paths.get(neighbor)
        if path is not None:
            route = replace(path, destination=destination, metric=path.metric + metric, hops=path.hops + 1)
            retain(fallback, route)
    for route in fallback.values():
        if route.destination not in routes:
            add_terminal(route)
    return tuple(sorted(routes.values(), key=lambda r: (int(r.destination.network_address), r.destination.prefixlen)))
