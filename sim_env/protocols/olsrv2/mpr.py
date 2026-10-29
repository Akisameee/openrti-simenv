"""Local neighbor graphs and deterministic RFC 7181 Appendix B selection."""
from dataclasses import dataclass

from .information import LinkStatus, NetworkAddress


def address_key(address):
    return int(address.network_address), address.prefixlen


def _candidate_key(candidate):
    return tuple(sorted(map(address_key, candidate.addresses)))


@dataclass(frozen=True, slots=True)
class Candidate:
    addresses: frozenset[NetworkAddress]
    willingness: int
    metric: int
    edges: tuple[tuple[NetworkAddress, int], ...] = ()


@dataclass(frozen=True, slots=True)
class NeighborGraph:
    candidates: tuple[Candidate, ...] = ()
    direct: tuple[tuple[NetworkAddress, int], ...] = ()


def _graph(candidates, direct):
    targets = {address for candidate in candidates for address, _ in candidate.edges}
    return NeighborGraph(tuple(sorted(candidates, key=_candidate_key)),
                         tuple(sorted(((a, m) for a, m in direct.items() if a in targets),
                                      key=lambda item: address_key(item[0]))))


def _minimum(values, key, metric):
    values[key] = min(values.get(key, metric), metric)


def flooding_graph(links, neighbors, two_hop, now):
    """RFC 7181 §18.4: one graph per local interface, outgoing costs."""
    candidates, direct = [], {}
    for link in links:
        if link.status(now) != LinkStatus.SYMMETRIC or link.out_metric is None:
            continue
        neighbor = next((n for n in neighbors if link.neighbor_addresses <= n.addresses), None)
        if neighbor is None:
            continue
        for address in neighbor.addresses:
            _minimum(direct, address, link.out_metric)
        if not neighbor.will_flooding or neighbor.originator is None:
            continue
        edges = {}
        for item in two_hop:
            if (item.neighbor_addresses == link.neighbor_addresses
                    and item.expires > now and item.out_metric is not None):
                _minimum(edges, item.address, item.out_metric)
        candidates.append(Candidate(link.neighbor_addresses, neighbor.will_flooding,
                                    link.out_metric, tuple(sorted(edges.items(), key=lambda x: address_key(x[0])))))
    return _graph(candidates, direct)


def routing_graph(neighbors, two_hop, now):
    """RFC 7181 §18.5 with the documented incoming second-hop correction.

    Barry et al., Formalising OLSR (2020), §5 identifies N2_out_metric in
    that paragraph as a directional error; OONF also uses the incoming cost.
    """
    candidates, direct = [], {}
    for neighbor in neighbors:
        if not neighbor.symmetric or neighbor.in_metric is None:
            continue
        for address in neighbor.addresses:
            _minimum(direct, address, neighbor.in_metric)
        if not neighbor.will_routing or neighbor.originator is None:
            continue
        edges = {}
        for item in two_hop:
            if (item.neighbor_addresses <= neighbor.addresses
                    and item.expires > now and item.in_metric is not None):
                _minimum(edges, item.address, item.in_metric)
        candidates.append(Candidate(neighbor.addresses, neighbor.will_routing,
                                    neighbor.in_metric, tuple(sorted(edges.items(), key=lambda x: address_key(x[0])))))
    return _graph(candidates, direct)


def select_mprs(graph: NeighborGraph) -> frozenset[frozenset[NetworkAddress]]:
    """Appendix B without optional pruning; stable address order breaks ties."""
    candidates = sorted((c for c in graph.candidates if c.willingness > 0), key=_candidate_key)
    direct = dict(graph.direct)
    paths = {}
    for candidate in candidates:
        for target, metric in candidate.edges:
            paths.setdefault(target, {})[candidate.addresses] = candidate.metric + metric
    required = {target: costs for target, costs in paths.items()
                if target not in direct or min(costs.values()) < direct[target]}
    best = {target: {key for key, cost in costs.items() if cost == min(costs.values())}
            for target, costs in required.items()}
    selected = {c.addresses for c in candidates if c.willingness == 15}
    for costs in required.values():
        if len(costs) == 1:
            selected.update(costs)
    degree = {c.addresses: sum(c.addresses in options for options in best.values()) for c in candidates}
    uncovered = {target for target, options in best.items() if not options & selected}
    while uncovered:
        reach = {c.addresses: sum(c.addresses in best[target] for target in uncovered) for c in candidates}
        eligible = [c for c in candidates if reach[c.addresses]]
        chosen = max(eligible, key=lambda c: (c.willingness, reach[c.addresses], degree[c.addresses]))
        selected.add(chosen.addresses)
        uncovered = {target for target in uncovered if chosen.addresses not in best[target]}
    return frozenset(selected)
