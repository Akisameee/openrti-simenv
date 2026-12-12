"""Mutable interface, link and neighbor state for one OLSRv2 node."""
from dataclasses import dataclass, field
from math import inf, isfinite
from types import MappingProxyType

from ..common import (
    IPAddress,
    InterfaceId,
    LinkStatus,
    LocalIf,
    MetricKind,
    NetworkAddress,
    OLSRv2LinkTuple,
    OLSRv2NeighborTuple,
    OLSRv2TwoHopTuple,
    _address_key,
    _overlaps,
)
from ..config import InterfaceParameters
from ..message import HelloAddress, LinkMetricValue
from .expiry import Deadlines, HoldTimes
from .mpr import _flooding_graph, _routing_graph, _select_mprs


@dataclass(slots=True, eq=False)
class LocalInterface:
    interface_id: InterfaceId
    addresses: frozenset[NetworkAddress]
    manet: bool
    parameters: InterfaceParameters
    links: set[OLSRv2LinkTuple] = field(default_factory=set, init=False)
    link_by_address: dict[NetworkAddress, OLSRv2LinkTuple] = field(default_factory=dict, init=False, repr=False)
    hello_revision: int = field(default=0, init=False)
    _hello_entries: dict[NetworkAddress, HelloAddress] = field(default_factory=dict, init=False, repr=False)

    @property
    def hello_entries(self) -> dict[NetworkAddress, HelloAddress]:
        # Keep wire order independent of the order in which neighbors were learned.
        return {address: self._hello_entries[address] for address in sorted(self._hello_entries, key=_address_key)}

    def symmetric_links(self, source: IPAddress, now: float):
        # An interface can advertise network prefixes as well as host addresses.
        for link in self.links:
            if link.status(now) == LinkStatus.SYMMETRIC and any(source in a for a in link.neighbor_addresses):
                yield link


class Neighborhood:
    """Own both ends of each association. Topology advances time before mutations."""

    def __init__(self, *, n_hold_time, i_hold_time, default_in_metric):
        if any(not isfinite(value) or value < 0 for value in (n_hold_time, i_hold_time)):
            raise ValueError('NHDP hold times must be finite and nonnegative')
        self.n_hold_time = n_hold_time
        self.i_hold_time = i_hold_time
        self._default_in_metric = LinkMetricValue.quantize(default_in_metric)
        self._interfaces: dict[InterfaceId, LocalInterface] = {}
        self.interfaces = MappingProxyType(self._interfaces)
        self.neighbors: set[OLSRv2NeighborTuple] = set()
        self.neighbor_by_address: dict[NetworkAddress, OLSRv2NeighborTuple] = {}
        self._by_originator: dict[IPAddress, OLSRv2NeighborTuple] = {}
        self._lost = HoldTimes()
        self._removed = HoldTimes()
        self._link_deadlines = Deadlines[OLSRv2LinkTuple]()
        self.lost_neighbors = MappingProxyType(self._lost)
        self.removed_addresses = MappingProxyType(self._removed)
        self._hello_changes: set[NetworkAddress] = set()
        self._flooding_inputs = {}
        self._flooding_selection = {}
        self._routing_input = None
        self._routing_selection = frozenset()

    @property
    def local_addresses(self):
        return frozenset(a for interface in self._interfaces.values() for a in interface.addresses)

    @property
    def manet_interfaces(self):
        return tuple(key for key, interface in self._interfaces.items() if interface.manet)

    def manet_interface(self, interface_id):
        interface = self._interfaces[interface_id]
        if not interface.manet:
            raise ValueError('HELLO requires a MANET interface')
        return interface

    def add_interface(self, interface, now):
        if interface.manet:
            # The new interface also advertises existing local and remote addresses.
            self._hello_changes.update(self.local_addresses)
            self._hello_changes.update(self.neighbor_by_address)
            self._hello_changes.update(self._lost)
        self._interfaces[interface.interface_id] = interface
        self._added_addresses(interface.addresses, now)

    def remove_interface(self, interface_id, now):
        interface = self._interfaces.pop(interface_id)
        affected = {link.neighbor for link in interface.links if link.neighbor is not None}
        for link in tuple(interface.links):
            self._remove_link(link)
        for neighbor in affected:
            self._refresh_neighbor(neighbor, now)
        self._flooding_inputs.pop(interface_id, None)
        self._flooding_selection.pop(interface_id, None)
        self._removed_addresses(interface.addresses, now)

    def add_address(self, interface, address, now):
        interface.addresses |= {address}
        self._added_addresses((address,), now)

    def remove_address(self, interface, address, now):
        interface.addresses -= {address}
        self._removed_addresses({address}, now)

    def _removed_addresses(self, addresses, now):
        self._hello_changes.update(addresses)
        if self.i_hold_time:
            for address in addresses - self.local_addresses:
                self._removed.refresh(address, now + self.i_hold_time)

    def _added_addresses(self, addresses, now):
        self._hello_changes.update(addresses)
        # A conflict retires the whole remote identity across all interfaces.
        for address in addresses:
            self._removed.pop(address, None)
        for neighbor in tuple(self.neighbors):
            if (
                any(_overlaps(a, addresses) for a in neighbor.addresses)
                or neighbor.originator is not None and any(neighbor.originator in a for a in addresses)
            ):
                self._retire_neighbor(neighbor, now)
        for interface in self._interfaces.values():
            for link in tuple(interface.links):
                if link.neighbor is None and any(_overlaps(a, addresses) for a in link.neighbor_addresses):
                    self._remove_link(link)
        self.purge_owned(addresses, now=now)

    def purge_owned(self, addresses, local_attached=(), *, now):
        for address in tuple(self._lost):
            if _overlaps(address, addresses, local_attached):
                del self._lost[address]
                self._hello_changes.add(address)
        for interface in self._interfaces.values():
            for link in interface.links:
                removed = [a for a in link.two_hop if _overlaps(a, addresses, local_attached)]
                if removed:
                    for address in removed:
                        del link.two_hop[address]
                    self._schedule_link(link, now)

    @staticmethod
    def _associate(link, neighbor):
        if link.neighbor is neighbor:
            return
        if link.neighbor is not None:
            link.neighbor.links.remove(link)
        link.neighbor = neighbor
        if neighbor is not None:
            neighbor.links.add(link)

    def _set_link_addresses(self, link, addresses):
        index = link.interface.link_by_address
        for address in link.neighbor_addresses - addresses:
            del index[address]
            self._hello_changes.add(address)
        for address in addresses - link.neighbor_addresses:
            index[address] = link
        link.neighbor_addresses = addresses

    def _remove_link(self, link):
        self._link_deadlines.discard(link)
        self._hello_changes.update(link.neighbor_addresses)
        self._associate(link, None)
        link.interface.links.remove(link)
        for address in link.neighbor_addresses:
            del link.interface.link_by_address[address]
        link.two_hop.clear()
        link.flooding_mpr_selector = False

    def _unindex_neighbor(self, neighbor):
        self._hello_changes.update(neighbor.addresses)
        self.neighbors.remove(neighbor)
        for address in neighbor.addresses:
            del self.neighbor_by_address[address]
        if neighbor.originator is not None:
            del self._by_originator[neighbor.originator]

    def _retire_neighbor(self, neighbor, now):
        for link in tuple(neighbor.links):
            self._remove_link(link)
        self._refresh_neighbor(neighbor, now)

    def _refresh_neighbor(self, neighbor, now):
        self._hello_changes.update(neighbor.addresses)
        symmetric = [link for link in neighbor.links if link.status(now) == LinkStatus.SYMMETRIC]
        if symmetric:
            for address in neighbor.addresses:
                self._lost.pop(address, None)
        elif neighbor.symmetric and self.n_hold_time:
            for address in neighbor.addresses:
                self._lost.refresh(address, now + self.n_hold_time)
        neighbor.symmetric = bool(symmetric)
        neighbor.in_metric = min((l.in_metric for l in symmetric if l.in_metric is not None), default=None)
        neighbor.out_metric = min((l.out_metric for l in symmetric if l.out_metric is not None), default=None)
        if not symmetric or neighbor.originator is None:
            neighbor.routing_mpr_selector = False
        if not any(link.heard_until > now for link in neighbor.links):
            # LOST links remain on their interfaces until their own hold time ends.
            for link in tuple(neighbor.links):
                self._associate(link, None)
            self._unindex_neighbor(neighbor)

    def set_incoming_metric(self, link, value, now):
        link.in_metric = value
        if link.neighbor is not None:
            self._refresh_neighbor(link.neighbor, now)

    def _resolve_neighbor(self, addresses, originator, now):
        """Match the whole router identity before matching its sending interface."""
        known = self.neighbor_by_address.get(next(iter(addresses)))
        previous = self._by_originator.get(originator)
        if known is not None and known.addresses == addresses and previous in (None, known):
            return known, False

        # Prefixes may overlap without matching a dictionary key.
        matches = {
            n
            for n in self.neighbors
            if any(_overlaps(a, addresses) for a in n.addresses)
        }
        if previous is not None and previous not in matches:
            self._retire_neighbor(previous, now)

        neighbor = next(iter(matches)) if len(matches) == 1 else OLSRv2NeighborTuple(addresses)
        neighbor.symmetric = any(n.symmetric for n in matches)
        for old in matches:
            self._unindex_neighbor(old)
            if old.symmetric and self.n_hold_time:
                for address in old.addresses - addresses:
                    self._lost.setdefault(address, now + self.n_hold_time)
            for link in tuple(old.links):
                retained = link.neighbor_addresses & addresses
                if not retained:
                    self._remove_link(link)
                    continue
                self._set_link_addresses(link, retained)
                self._associate(link, neighbor)
                removed = link.two_hop.keys() & addresses
                if removed:
                    for address in removed:
                        del link.two_hop[address]
                    self._schedule_link(link, now)

        # A neighbor may return on a different interface during L_HOLD_TIME.
        for interface in self._interfaces.values():
            for address in addresses:
                link = interface.link_by_address.get(address)
                if link is not None and link.neighbor is None and link.neighbor_addresses <= addresses:
                    self._associate(link, neighbor)

        neighbor.addresses = addresses
        self.neighbors.add(neighbor)
        for address in addresses:
            self.neighbor_by_address[address] = neighbor
        if neighbor.originator is not None:
            self._by_originator[neighbor.originator] = neighbor
        return neighbor, True

    def _resolve_link(self, interface, neighbor, sending, now, validity):
        matches = {
            interface.link_by_address[address]
            for address in sending
            if address in interface.link_by_address
        }
        if len(matches) == 1:
            link = matches.pop()
            if link.neighbor is neighbor and link.neighbor_addresses == sending:
                return link, False
        else:
            # A merge discards exactly the old links and their two-hop groups.
            for old in matches:
                self._remove_link(old)
            link = OLSRv2LinkTuple(frozenset(), -inf, -inf, now + validity, interface=interface)
            interface.links.add(link)
        self._set_link_addresses(link, sending)
        self._associate(link, neighbor)
        return link, True

    def apply_hello(
        self,
        interface,
        entries,
        sending,
        addresses,
        originator,
        now,
        *,
        validity,
        willingness,
        incoming_metric,
        owned,
        local_attached,
    ) -> bool:
        """Return whether anything beyond the reception deadlines changed."""
        extended = willingness is not None and originator is not None
        neighbor, identity_changed = self._resolve_neighbor(addresses, originator if extended else None, now)
        link, link_changed = self._resolve_link(interface, neighbor, sending, now, validity)
        before = self._hello_state(link, neighbor, now)
        self._update_link(link, entries, now, validity, incoming_metric)
        if extended:
            self._update_extensions(link, neighbor, entries, originator, willingness, now)
        # An OLSRv2 symmetric link needs a known outgoing metric.
        if link.out_metric is None and link.status(now) == LinkStatus.SYMMETRIC:
            link.symmetric_until = -inf
        if link.status(now) == LinkStatus.SYMMETRIC:
            target_changed = self._update_two_hop(
                link, entries, now + validity, extended, owned, local_attached
            )
        else:
            target_changed = bool(link.two_hop)
            link.two_hop.clear()
            link.flooding_mpr_selector = False
        self._schedule_link(link, now)
        if identity_changed or link_changed or before != self._hello_state(link, neighbor, now):
            self._refresh_neighbor(neighbor, now)
            return True
        return target_changed

    @staticmethod
    def _hello_state(link, neighbor, now):
        return (
            link.status(now), link.in_metric, link.out_metric, link.flooding_mpr_selector,
            neighbor.originator, neighbor.will_flooding, neighbor.will_routing, neighbor.routing_mpr_selector,
        )

    def _update_link(self, link, entries, now, validity, incoming_metric):
        interface = link.interface
        reported = {
            entry.link_status
            for address in interface.addresses
            if (entry := entries.get(address)) is not None and entry.link_status is not None
        }
        if reported & {LinkStatus.HEARD, LinkStatus.SYMMETRIC}:
            link.symmetric_until = now + validity
        elif LinkStatus.LOST in reported and link.symmetric_until > now:
            link.symmetric_until = -inf
            if link.heard_until > now and not link.pending and not link.lost:
                link.expires = now + interface.parameters.l_hold_time
        link.heard_until = max(now + validity, link.symmetric_until)
        if link.pending:
            link.expires = max(link.expires, link.heard_until)
        elif link.status(now) in (LinkStatus.HEARD, LinkStatus.SYMMETRIC):
            link.expires = max(link.expires, link.heard_until + interface.parameters.l_hold_time)
        if incoming_metric is not None:
            link.in_metric = incoming_metric
        elif link.in_metric is None:
            link.in_metric = self._default_in_metric

    def _update_extensions(self, link, neighbor, entries, originator, willingness, now):
        if link.status(now) == LinkStatus.SYMMETRIC:
            for address in link.interface.addresses:
                entry = entries.get(address)
                if entry is None:
                    continue
                link.out_metric = (
                    entry.metrics.get(MetricKind.IN_LINK)
                    if entry.link_status in (LinkStatus.HEARD, LinkStatus.SYMMETRIC) else None
                )
                if link.out_metric is not None:
                    break
        flooding = routing = advertised = False
        for interface in self._interfaces.values():
            if not interface.manet:
                continue
            for address in interface.addresses:
                entry = entries.get(address)
                if entry is not None:
                    advertised |= entry.link_status == LinkStatus.SYMMETRIC
                    if entry.mpr is not None:
                        flooding |= entry.mpr[0]
                        routing |= entry.mpr[1]
        if advertised:
            link.flooding_mpr_selector = flooding
            neighbor.routing_mpr_selector = routing
        if neighbor.originator != originator:
            if neighbor.originator is not None:
                del self._by_originator[neighbor.originator]
            neighbor.originator = originator
            self._by_originator[originator] = neighbor
        neighbor.will_flooding, neighbor.will_routing = willingness

    @staticmethod
    def _update_two_hop(link, entries, expires, extended, owned, local_attached):
        changed = False
        for address, entry in entries.items():
            if address in link.neighbor.addresses or _overlaps(address, owned, local_attached):
                continue
            if entry.link_status == LinkStatus.SYMMETRIC or entry.neighbor_status == LinkStatus.SYMMETRIC:
                item = link.two_hop.get(address)
                if item is None:
                    item = OLSRv2TwoHopTuple(address, expires, link=link)
                    link.two_hop[address] = item
                    changed = True
                item.expires = expires
                if extended:
                    incoming = entry.metrics.get(MetricKind.IN_NEIGHBOR)
                    outgoing = entry.metrics.get(MetricKind.OUT_NEIGHBOR)
                    if (incoming, outgoing) != (item.in_metric, item.out_metric):
                        item.in_metric, item.out_metric = incoming, outgoing
                        changed = True
            elif entry.link_status in (LinkStatus.LOST, LinkStatus.HEARD) or entry.neighbor_status == LinkStatus.LOST:
                changed |= link.two_hop.pop(address, None) is not None
        return changed

    def _schedule_link(self, link, now):
        # A partial HELLO leaves unmentioned targets on their original deadlines.
        deadline = link.expires
        if link.heard_until > now:
            deadline = min(deadline, link.heard_until)
        if link.symmetric_until > now:
            deadline = min(deadline, link.symmetric_until)
        for item in link.two_hop.values():
            if item.expires < deadline:
                deadline = item.expires
        self._link_deadlines.set(link, deadline)

    @property
    def next_expiry(self) -> float:
        return min(self._link_deadlines.next_expiry, self._lost.next_expiry, self._removed.next_expiry)

    def expire(self, now):
        """Apply the next deadline. Topology supplies each distinct time in order."""
        while self._lost.next_expiry <= now:
            address, _ = self._lost.popitem(last=False)
            self._hello_changes.add(address)
        ownership_changed = self._removed.next_expiry <= now
        if ownership_changed:
            self._removed.expire(now)
        affected = set()
        links = self._link_deadlines.due(now)
        for link in links:
            if link.neighbor is not None and now in (link.symmetric_until, link.heard_until, link.expires):
                affected.add(link.neighbor)
            if link.expires <= now:
                self._remove_link(link)
                continue
            if link.status(now) != LinkStatus.SYMMETRIC:
                link.flooding_mpr_selector = False
                link.two_hop.clear()
            else:
                for address, item in tuple(link.two_hop.items()):
                    if item.expires <= now:
                        del link.two_hop[address]
            self._schedule_link(link, now)
        for neighbor in affected:
            self._refresh_neighbor(neighbor, now)
        return bool(links), ownership_changed

    def refresh_mprs(self, now):
        for key, interface in self._interfaces.items():
            if not interface.manet:
                continue
            graph = _flooding_graph(interface.links, now)
            if graph != self._flooding_inputs.get(key):
                self._flooding_inputs[key] = graph
                self._flooding_selection[key] = _select_mprs(graph)
        graph = _routing_graph(self.neighbors, now)
        if graph != self._routing_input:
            self._routing_input = graph
            self._routing_selection = _select_mprs(graph)
        for neighbor in self.neighbors:
            flooding = any(
                link.neighbor_addresses in self._flooding_selection[link.interface.interface_id]
                for link in neighbor.links
            )
            routing = neighbor.addresses in self._routing_selection
            if (flooding, routing) != (neighbor.flooding_mpr, neighbor.routing_mpr):
                neighbor.flooding_mpr, neighbor.routing_mpr = flooding, routing
                self._hello_changes.update(neighbor.addresses)

    def flooding_mprs(self, interface_id=None):
        if interface_id is None:
            return frozenset(n.originator for n in self.neighbors if n.flooding_mpr)
        interface = self.manet_interface(interface_id)
        selected = self._flooding_selection.get(interface_id, ())
        return frozenset(
            link.neighbor.originator
            for link in interface.links
            if link.neighbor is not None and link.neighbor_addresses in selected
        )

    def refresh_hellos(self, now):
        """Compare affected addresses after neighbor aggregation and MPR selection."""
        if not self._hello_changes:
            return
        local = self.local_addresses
        for interface in self._interfaces.values():
            if not interface.manet:
                continue
            entries = interface._hello_entries
            changed = False
            for address in self._hello_changes:
                entry = self._hello_entry(interface, address, local, now)
                if entries.get(address) == entry:
                    continue
                if entry is None:
                    del entries[address]
                else:
                    entries[address] = entry
                changed = True
            if changed:
                interface.hello_revision += 1
        self._hello_changes.clear()

    def _hello_entry(self, interface, address, local, now) -> HelloAddress | None:
        local_if = link_status = neighbor_status = mpr = None
        metrics = {}
        if address in local:
            local_if = LocalIf.THIS_IF if address in interface.addresses else LocalIf.OTHER_IF
        link = interface.link_by_address.get(address)
        if link is not None and not link.pending:
            link_status = link.status(now)
            if link_status in (LinkStatus.HEARD, LinkStatus.SYMMETRIC) and link.in_metric is not None:
                metrics[MetricKind.IN_LINK] = link.in_metric
            if link_status == LinkStatus.SYMMETRIC and link.out_metric is not None:
                metrics[MetricKind.OUT_LINK] = link.out_metric
        neighbor = self.neighbor_by_address.get(address)
        if neighbor is not None and neighbor.symmetric:
            if link_status != LinkStatus.SYMMETRIC:
                neighbor_status = LinkStatus.SYMMETRIC
            if neighbor.in_metric is not None:
                metrics[MetricKind.IN_NEIGHBOR] = neighbor.in_metric
            if neighbor.out_metric is not None:
                metrics[MetricKind.OUT_NEIGHBOR] = neighbor.out_metric
            if link_status == LinkStatus.SYMMETRIC and (neighbor.flooding_mpr or neighbor.routing_mpr):
                mpr = (neighbor.flooding_mpr, neighbor.routing_mpr)
        elif local_if is None and link_status is None:
            if address not in self._lost:
                return None
            neighbor_status = LinkStatus.LOST
        return HelloAddress(local_if, link_status, neighbor_status, metrics, mpr)
