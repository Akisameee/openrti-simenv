"""TC duplicate suppression and topology information learned from other routers."""
from dataclasses import dataclass, field
from ipaddress import ip_network
from math import inf
from types import MappingProxyType

import networkx as nx

from ..common import (
    AdvertisingRouter,
    AttachedNetworkTuple,
    IPAddress,
    InterfaceId,
    NetworkAddress,
    TopologyTuple,
    _fully_owned,
    _overlaps,
    seq_newer,
)
from ..config import TCParameters
from ..message import TCAddress
from .expiry import Deadlines, HoldTimes


class DuplicateRecords:
    """Processing and forwarding are node-wide, reception is per MANET interface."""

    def __init__(self, parameters: TCParameters):
        self._parameters = parameters
        self._processed = HoldTimes()
        self._forwarded = HoldTimes()
        self._received: dict[InterfaceId, HoldTimes] = {}
        self.processed = MappingProxyType(self._processed)
        self.forwarded = MappingProxyType(self._forwarded)

    @property
    def received(self):
        return MappingProxyType({key: MappingProxyType(table) for key, table in self._received.items()})

    def remove_interface(self, interface_id):
        self._received.pop(interface_id, None)

    def process(self, signature, now) -> bool:
        return self._processed.remember(signature, now + self._parameters.processed_hold_time)

    def forward(self, signature, interface_id, selected, now) -> bool:
        if interface_id not in self._received:
            self._received[interface_id] = HoldTimes()
        seen = self._received[interface_id]
        # Even a non-selector consumes the first reception on this interface.
        if not seen.remember(signature, now + self._parameters.received_hold_time):
            return False
        return selected and self._forwarded.remember(signature, now + self._parameters.forwarded_hold_time)

    @property
    def next_expiry(self) -> float:
        return min(
            self._processed.next_expiry,
            self._forwarded.next_expiry,
            *(table.next_expiry for table in self._received.values()),
        )

    def expire(self, now):
        self._processed.expire(now)
        self._forwarded.expire(now)
        for table in self._received.values():
            table.expire(now)


@dataclass(slots=True)
class _Advertisement:
    router: AdvertisingRouter
    routable: dict[NetworkAddress, TopologyTuple] = field(default_factory=dict)
    attached: dict[NetworkAddress, AttachedNetworkTuple] = field(default_factory=dict)


class TCInformation:
    """Group remote addresses by originator. The graph owns the corresponding edges."""

    def __init__(self, graph: nx.DiGraph):
        self._graph = graph
        self._routers: dict[IPAddress, _Advertisement] = {}
        self._deadlines = Deadlines[IPAddress]()

    @property
    def advertising(self):
        return tuple(group.router for group in self._routers.values())

    @property
    def routable(self):
        return tuple(item for group in self._routers.values() for item in group.routable.values())

    @property
    def attached(self):
        return tuple(item for group in self._routers.values() for item in group.attached.values())

    @property
    def next_expiry(self) -> float:
        return self._deadlines.next_expiry

    def _remove_edge(self, originator, target):
        self._graph.remove_edge(originator, target)
        for node in (originator, target):
            if not self._graph.degree[node]:
                self._graph.remove_node(node)

    def apply(
        self,
        originator: IPAddress,
        ansn: int | None,
        entries: list[TCAddress],
        *,
        expires: float,
        complete: bool,
        owned,
        local_attached,
    ) -> bool:
        """Apply one validated TC. Return whether the effective routing inputs changed."""
        if ansn is None:
            return False
        group = self._routers.get(originator)
        router = AdvertisingRouter(originator, ansn, expires)
        if group is None:
            group = self._routers[originator] = _Advertisement(router)
        else:
            previous = group.router.seq_num
            if ansn != previous and not seq_newer(ansn, previous):
                return False
            group.router = router

        changed = False
        for item in entries:
            address = item.address
            neighbor = item.roles and not _overlaps(address, owned, local_attached)
            if neighbor and item.roles & 1:
                target = address.network_address
                edge = self._graph.get_edge_data(originator, target)
                if item.metric is None:
                    if edge is not None:
                        self._remove_edge(originator, target)
                        changed = True
                else:
                    changed |= edge is None or edge['metric'] != item.metric
                    self._graph.add_edge(originator, target, metric=item.metric, seq_num=ansn, expires=expires)

            if neighbor and item.roles & 2:
                table = group.routable
            elif item.gateway_hops is not None and not _fully_owned(address, owned, local_attached):
                table = group.attached
            else:
                continue
            if item.metric is None:
                changed |= table.pop(address, None) is not None
                continue
            old = table.get(address)
            changed |= old is None or old.metric != item.metric
            if item.gateway_hops is None:
                table[address] = TopologyTuple(originator, address, item.metric, ansn, expires)
            else:
                changed |= old is None or old.hops != item.gateway_hops
                table[address] = AttachedNetworkTuple(originator, address, item.metric, ansn, expires, item.gateway_hops)

        changed |= self._refresh(group, complete=complete)
        return changed

    def _refresh(self, group, *, complete=False, now=-inf):
        """Prune and find the next deadline in a single pass over this originator."""
        router = group.router
        deadline = router.expires
        changed = False
        # Complete TCs retain fragments already received with the same ANSN.
        for target, data in tuple(self._graph.succ.get(router.originator, {}).items()):
            if data['expires'] <= now or (complete and seq_newer(router.seq_num, data['seq_num'])):
                self._remove_edge(router.originator, target)
                changed = True
            elif data['expires'] < deadline:
                deadline = data['expires']
        for table in (group.routable, group.attached):
            for address, item in tuple(table.items()):
                if item.expires <= now or (complete and seq_newer(router.seq_num, item.seq_num)):
                    del table[address]
                    changed = True
                elif item.expires < deadline:
                    deadline = item.expires
        self._deadlines.set(router.originator, deadline)
        return changed

    def _remove_router(self, originator):
        group = self._routers.pop(originator)
        self._deadlines.discard(originator)
        targets = tuple(self._graph.succ.get(originator, ()))
        for target in targets:
            self._remove_edge(originator, target)
        return bool(targets or group.routable or group.attached)

    def expire(self, now) -> bool:
        """Expire the groups scheduled for this exact deadline, in Topology clock order."""
        changed = False
        for originator in self._deadlines.due(now):
            group = self._routers[originator]
            if group.router.expires <= now:
                changed |= self._remove_router(originator)
            else:
                changed |= self._refresh(group, now=now)
        return changed

    def purge_owned(self, owned, local_attached):
        for originator, group in tuple(self._routers.items()):
            if _overlaps(ip_network(originator), owned, local_attached):
                self._remove_router(originator)
                continue
            changed = False
            for target in tuple(self._graph.succ.get(originator, ())):
                if _overlaps(ip_network(target), owned, local_attached):
                    self._remove_edge(originator, target)
                    changed = True
            for address in tuple(group.routable):
                if _overlaps(address, owned, local_attached):
                    del group.routable[address]
                    changed = True
            for address in tuple(group.attached):
                if _fully_owned(address, owned, local_attached):
                    del group.attached[address]
                    changed = True
            if changed:
                self._refresh(group)
