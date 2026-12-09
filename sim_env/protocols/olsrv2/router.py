"""Shortest paths and destination lookup over an OLSRv2 topology."""
from dataclasses import replace
from ipaddress import ip_address, ip_network

import networkx as nx

from .common import NetworkAddress, Route, route_rank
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
        matches = [route for route in self.routes if address in route.destination]
        route = max(matches, key=lambda r: r.destination.prefixlen, default=None)
        if route is not None and any(
            address in prefix and route.destination.prefixlen <= prefix.prefixlen
            for prefix in self._topology.local_attached
        ):
            return None
        return route


def _calculate_routes(topology: Topology) -> tuple[Route, ...]:
    graph = topology._graph
    originator = topology.originator
    owned, local_attached = topology.owned_addresses, topology.local_attached

    def local(destination: NetworkAddress):
        return destination in local_attached or any(destination.subnet_of(address) for address in owned)

    def retain(table, key, route):
        if key not in table or route_rank(route) < route_rank(table[key]):
            table[key] = route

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
            first = min((paths[parent] for parent in parents), key=lambda route: route_rank(route)[2:])
            metric, hops = divmod(distances[target], scale)
            paths[target] = replace(first, destination=ip_network(target), metric=metric, hops=hops)
    backbone = {node for node, degree in graph.out_degree() if node != originator and degree}
    routes = {path.destination: path for path in paths.values()}

    def decorate(route, *, fallback=False):
        destination = route.destination
        if (
            local(destination) or (
                destination.prefixlen == destination.max_prefixlen
                and (
                    destination.network_address in backbone
                    or destination.network_address in paths
                )
            )
        ):
            return
        if fallback and destination in routes:
            return
        retain(routes, destination, route)

    for route in topology.direct_routes:
        decorate(route)
    for item in (*topology.routable, *topology.remote_attached):
        path = paths.get(item.originator)
        if path is not None:
            decorate(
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
            retain(fallback, route.destination, route)
    for route in fallback.values():
        decorate(route, fallback=True)
    return tuple(sorted(routes.values(), key=lambda r: (int(r.destination.network_address), r.destination.prefixlen)))
