"""RFC 7181 §19 directed backbone paths followed by terminal address edges."""
from dataclasses import dataclass, replace
from heapq import heappop, heappush
from ipaddress import ip_network
from itertools import count

from .information import IPAddress, InterfaceId, LinkStatus, NetworkAddress
from .tc import is_routable


@dataclass(frozen=True, slots=True)
class Route:
    destination: NetworkAddress
    next_hop: IPAddress
    interface_id: InterfaceId
    local_address: IPAddress
    metric: int
    hops: int


def _rank(route):
    return (route.metric, route.hops, int(route.next_hop), int(route.local_address),
            type(route.interface_id).__name__, str(route.interface_id))


def calculate_routes(*, interfaces, links, neighbors, two_hop, routers, routable,
                     attached, owned, now, local_attached=()) -> tuple[Route, ...]:
    """Return immutable routes; costs are outgoing and first hops are interface IPs.

    Address/prefix decorations never form transit edges. Optional two-hop
    routes are added last and never replace any backbone or TC-derived route.
    """
    # Local backbone vertices are covered by paths after eligible links are seeded.
    backbone = {t.originator for t in routers}
    routes, paths, direct = {}, {}, []
    queue, order = [], count()

    def local(destination):
        return destination in local_attached or any(destination.subnet_of(address) for address in owned)

    def retain(table, key, route):
        if key not in table or _rank(route) < _rank(table[key]):
            table[key] = route
            return True
        return False

    for neighbor in neighbors:
        if not neighbor.symmetric:
            continue
        options = []
        for interface_id, values in links.items():
            interface = interfaces[interface_id]
            if not interface.manet:
                continue
            local_address = min(interface.addresses, key=lambda a: (int(a.network_address), a.prefixlen)).network_address
            for link in values:
                if (link.status(now) != LinkStatus.SYMMETRIC or link.out_metric is None
                        or not link.neighbor_addresses <= neighbor.addresses):
                    continue
                remote = min(link.neighbor_addresses, key=lambda a: (
                    a.network_address != neighbor.originator, int(a.network_address), a.prefixlen)).network_address
                options.append(Route(ip_network(remote), remote, interface_id, local_address, link.out_metric, 1))
        if not options:
            continue
        first = min(options, key=_rank)
        if neighbor.originator is not None:
            originator = neighbor.originator
            route = replace(first, destination=ip_network(originator))
            if not local(route.destination) and retain(paths, originator, route):
                heappush(queue, (_rank(route), next(order), originator))
        for address in neighbor.addresses:
            direct.append(replace(first, destination=address))

    edges = {}
    for item in routers:
        edges.setdefault(item.originator, []).append(item)
    while queue:
        rank, _, originator = heappop(queue)
        path = paths[originator]
        if rank != _rank(path):
            continue
        for edge in edges.get(originator, ()):
            destination = ip_network(edge.destination)
            if local(destination):
                continue
            extended = replace(path, destination=destination,
                               metric=path.metric + edge.metric, hops=path.hops + 1)
            if retain(paths, edge.destination, extended):
                heappush(queue, (_rank(extended), next(order), edge.destination))
    for path in paths.values():
        routes[path.destination] = path

    def decorate(route, *, fallback=False):
        destination = route.destination
        if (local(destination) or (destination.prefixlen == destination.max_prefixlen
                                   and (destination.network_address in backbone
                                        or destination.network_address in paths))):
            return
        if fallback and destination in routes:
            return
        retain(routes, destination, route)

    for route in direct:
        decorate(route)
    for item in (*routable, *attached):
        path = paths.get(item.originator)
        if path is not None:
            decorate(replace(path, destination=item.destination,
                             metric=path.metric + item.metric,
                             hops=path.hops + getattr(item, 'hops', 1)))

    fallback = {}
    for item in two_hop:
        if item.expires <= now or item.out_metric is None or not is_routable(item.address):
            continue
        neighbor = next((n for n in neighbors if n.symmetric and n.will_routing > 0
                         and item.neighbor_addresses <= n.addresses), None)
        path = paths.get(neighbor.originator) if neighbor is not None else None
        if path is not None:
            route = replace(path, destination=item.address,
                            metric=path.metric + item.out_metric, hops=path.hops + 1)
            retain(fallback, route.destination, route)
    for route in fallback.values():
        decorate(route, fallback=True)
    return tuple(sorted(routes.values(), key=lambda r: (int(r.destination.network_address), r.destination.prefixlen)))
