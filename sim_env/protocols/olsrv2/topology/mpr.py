"""Directed neighborhood graphs and deterministic MPR selection."""
from dataclasses import dataclass

from ..common import LinkStatus, NetworkAddress, _address_key


@dataclass(frozen=True, slots=True)
class _MPRCandidate:
    addresses: frozenset[NetworkAddress]
    willingness: int
    metric: int
    edges: tuple[tuple[NetworkAddress, int], ...] = ()


@dataclass(frozen=True, slots=True)
class _MPRGraph:
    candidates: tuple[_MPRCandidate, ...] = ()
    direct: tuple[tuple[NetworkAddress, int], ...] = ()


def _flooding_graph(links, now: float) -> _MPRGraph:
    """RFC 7181 §18.4: one graph per local interface, outgoing costs."""
    candidates, direct = [], {}
    for link in links:
        neighbor = link.neighbor
        if neighbor is None or link.status(now) != LinkStatus.SYMMETRIC or link.out_metric is None:
            continue
        for address in neighbor.addresses:
            _minimum(direct, address, link.out_metric)
        if not neighbor.will_flooding or neighbor.originator is None:
            continue
        edges = {}
        for item in link.two_hop.values():
            if item.expires > now and item.out_metric is not None:
                _minimum(edges, item.address, item.out_metric)
        candidates.append(
            _MPRCandidate(
                link.neighbor_addresses,
                neighbor.will_flooding,
                link.out_metric,
                tuple(sorted(edges.items(), key=lambda item: _address_key(item[0]))),
            )
        )
    return _make_mpr_graph(candidates, direct)


def _routing_graph(neighbors, now: float) -> _MPRGraph:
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
        for link in neighbor.links:
            for item in link.two_hop.values():
                if item.expires > now and item.in_metric is not None:
                    _minimum(edges, item.address, item.in_metric)
        candidates.append(
            _MPRCandidate(
                neighbor.addresses,
                neighbor.will_routing,
                neighbor.in_metric,
                tuple(sorted(edges.items(), key=lambda item: _address_key(item[0]))),
            )
        )
    return _make_mpr_graph(candidates, direct)


def _candidate_key(candidate):
    return tuple(sorted(map(_address_key, candidate.addresses)))


def _make_mpr_graph(candidates, direct):
    targets = {address for candidate in candidates for address, _ in candidate.edges}
    return _MPRGraph(
        tuple(sorted(candidates, key=_candidate_key)),
        tuple(
            sorted(
                ((a, m) for a, m in direct.items() if a in targets),
                key=lambda item: _address_key(item[0])
            )
        )
    )


def _minimum(values, key, metric):
    values[key] = min(values.get(key, metric), metric)


def _select_mprs(graph: _MPRGraph) -> frozenset[frozenset[NetworkAddress]]:
    """Appendix B without optional pruning; stable address order breaks ties."""
    candidates = sorted((c for c in graph.candidates if c.willingness > 0), key=_candidate_key)
    direct = dict(graph.direct)
    paths = {}
    for candidate in candidates:
        for target, metric in candidate.edges:
            paths.setdefault(target, {})[candidate.addresses] = candidate.metric + metric
    best = {}
    for target, costs in paths.items():
        minimum = min(costs.values())
        if target not in direct or minimum < direct[target]:
            best[target] = {key for key, cost in costs.items() if cost == minimum}
    selected = {c.addresses for c in candidates if c.willingness == 15}
    for target in best:
        if len(paths[target]) == 1:
            selected.update(paths[target])
    degree = {c.addresses: sum(c.addresses in options for options in best.values()) for c in candidates}
    uncovered = {target for target, options in best.items() if not options & selected}
    while uncovered:
        reach = {c.addresses: sum(c.addresses in best[target] for target in uncovered) for c in candidates}
        eligible = [c for c in candidates if reach[c.addresses]]
        chosen = max(eligible, key=lambda c: (c.willingness, reach[c.addresses], degree[c.addresses]))
        selected.add(chosen.addresses)
        uncovered = {target for target in uncovered if chosen.addresses not in best[target]}
    return frozenset(selected)
