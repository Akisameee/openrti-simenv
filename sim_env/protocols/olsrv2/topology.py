"""One OLSRv2 node's HELLO, MPR, TC and topology state."""
from dataclasses import replace
from ipaddress import ip_address, ip_network
from itertools import chain
from math import inf, isfinite
from types import MappingProxyType
from typing import Iterable

import networkx as nx

from .common import (
    IPAddress,
    InterfaceId,
    LinkStatus,
    LocalIf,
    MetricKind,
    NetworkAddress,
    OLSRv2LinkTuple,
    OLSRv2NeighborTuple,
    OLSRv2TwoHopTuple,
    AdvertisingRouter,
    AttachedNetworkTuple,
    Route,
    TCReception,
    TopologyTuple,
    _address_key,
    _fully_owned,
    _overlaps,
    is_routable,
    seq_newer,
)
from .config import InterfaceParameters, TCParameters
from .message import (
    HelloAddress,
    HelloMessage,
    LinkMetricValue,
    TCAddress,
    TCMessage,
)
from .neighborhood import LocalInterface, Neighborhood


def _willingness(value):
    if not isinstance(value, int) or not 0 <= value <= 15:
        raise ValueError('willingness must be in 0..15')
    return value


class Topology:
    """Maintain HELLO, MPR, TC and topology state for one node.

    A returned TC forwarding action commits duplicate suppression. The
    caller enqueues that action on the listed interfaces.
    """

    def __init__(
        self,
        *,
        originator,
        address_family=4,
        metric_type=0,
        default_in_metric=1,
        will_flooding=7,
        will_routing=7,
        n_hold_time=6.0,
        i_hold_time=6.0,
        tc_parameters=None
    ):
        if address_family not in (4, 6):
            raise ValueError('NHDP requires IPv4 or IPv6')
        self.address_family = address_family
        self._now = -inf
        self.neighborhood = Neighborhood(
            n_hold_time=n_hold_time, i_hold_time=i_hold_time, default_in_metric=default_in_metric
        )
        self._originator = ip_address(originator)
        if self._originator.version != address_family:
            raise ValueError('originator address family differs from instance')
        if not isinstance(metric_type, int) or not 0 <= metric_type <= 255:
            raise ValueError('metric type must be in 0..255')
        self._metric_type = metric_type
        self._will_flooding = _willingness(will_flooding)
        self._will_routing = _willingness(will_routing)

        self.tc_parameters = tc_parameters if tc_parameters is not None else TCParameters()
        if not isinstance(self.tc_parameters, TCParameters):
            raise ValueError('expected TCParameters')
        self.graph = nx.DiGraph()
        self.graph.add_node(self.originator)
        self._advertising = {}
        self._routable = {}
        self._remote_attached = {}
        self._received = {}
        self._processed = {}
        self._forwarded = {}
        self._local_attached = {}
        self._advertised = ()
        self._ansn = 0
        self._message_sequence = 0
        self._last_tc = -inf
        self._last_nonempty_tc = -inf
        self._direct_routes = ()
        self._route_input = None
        self._routing_revision = 0

    # Local interfaces and addresses

    @property
    def interfaces(self):
        return self.neighborhood.interfaces

    @property
    def n_hold_time(self):
        return self.neighborhood.n_hold_time

    @property
    def i_hold_time(self):
        return self.neighborhood.i_hold_time

    def _address(self, address) -> NetworkAddress:
        value = ip_network(address, strict=False)
        if value.version != self.address_family:
            raise ValueError('address family differs from NHDP instance')
        return value

    def _owned_addresses(self, now):
        return self.neighborhood.local_addresses | {ip_network(self.originator)} | {
            addr
            for addr, end in self.removed_addresses.items()
            if end > now
        }

    def add_interface(
        self,
        interface_id: InterfaceId,
        addresses: Iterable,
        *,
        now: float,
        manet=True,
        parameters: InterfaceParameters | None = None
    ):
        if interface_id in self.interfaces:
            raise ValueError('interface already exists')
        addresses = frozenset(self._address(addr) for addr in addresses)
        if not addresses:
            raise ValueError('interface needs at least one address')
        parameters = parameters if parameters is not None else InterfaceParameters()
        if not isinstance(parameters, InterfaceParameters):
            raise ValueError('expected InterfaceParameters')
        self._check_local_overlap(addresses, manet)
        self.expire(now)
        interface = LocalInterface(interface_id, addresses, manet, parameters)
        self.neighborhood.add_interface(interface, now)
        self._local_changed(now)

    def _check_local_overlap(self, addresses, manet, except_id=None):
        for interface_id, interface in self.interfaces.items():
            if interface_id == except_id:
                continue
            for address in addresses:
                for existing in interface.addresses:
                    # Shared MANET addresses need an external non-interference
                    # guarantee (RFC 6130 section 6), which this core cannot infer.
                    if address.overlaps(existing) and (
                        address != existing or (manet and interface.manet)
                    ):
                        raise ValueError('overlapping local interface addresses')
        if any(prefix.subnet_of(address) for prefix in self._local_attached for address in addresses):
            raise ValueError('interface address contains a locally attached network')

    def remove_interface(self, interface_id: InterfaceId, *, now: float):
        self.expire(now)
        self.neighborhood.remove_interface(interface_id, now)
        self._received.pop(interface_id, None)
        self._local_changed(now)

    def add_address(self, interface_id: InterfaceId, address, *, now: float):
        interface = self.interfaces[interface_id]
        address = self._address(address)
        self._check_local_overlap([address], interface.manet, except_id=interface_id)
        self.expire(now)
        self.neighborhood.add_address(interface, address, now)
        self._local_changed(now)

    def remove_address(self, interface_id: InterfaceId, address, *, now: float):
        interface = self.interfaces[interface_id]
        address = self._address(address)
        if address not in interface.addresses:
            raise ValueError('address not assigned to interface')
        if len(interface.addresses) == 1:
            self.remove_interface(interface_id, now=now)
            return
        self.expire(now)
        self.neighborhood.remove_address(interface, address, now)
        self._local_changed(now)

    # HELLO and MPR

    @property
    def neighbors(self) -> tuple[OLSRv2NeighborTuple, ...]:
        return tuple(self.neighborhood.neighbors)

    def links(self, interface_id: InterfaceId) -> tuple[OLSRv2LinkTuple, ...]:
        return tuple(self.neighborhood.manet_interface(interface_id).links)

    def two_hop(self, interface_id: InterfaceId) -> tuple[OLSRv2TwoHopTuple, ...]:
        return tuple(
            item
            for link in self.neighborhood.manet_interface(interface_id).links
            for item in link.two_hop.values()
        )

    @property
    def lost_neighbors(self):
        return self.neighborhood.lost_neighbors

    @property
    def removed_addresses(self):
        return self.neighborhood.removed_addresses

    @property
    def originator(self):
        return self._originator

    @property
    def metric_type(self):
        return self._metric_type

    @property
    def will_flooding(self):
        return self._will_flooding

    @property
    def will_routing(self):
        return self._will_routing

    def set_willingness(self, *, flooding, routing, now):
        flooding, routing = _willingness(flooding), _willingness(routing)
        self.expire(now)
        if (flooding, routing) != (self.will_flooding, self.will_routing):
            self._will_flooding, self._will_routing = flooding, routing
            for interface in self.interfaces.values():
                if interface.manet:
                    interface.hello_revision += 1

    def set_incoming_metric(self, interface_id, neighbor_address, value, *, now):
        interface = self.neighborhood.manet_interface(interface_id)
        self._check_time(now)
        value = LinkMetricValue.quantize(value)
        link = interface.link_by_address.get(self._address(neighbor_address))
        if link is None or link.expires <= now:
            raise ValueError('incoming metric requires one existing link')
        self.expire(now)
        if value != link.in_metric:
            self.neighborhood.set_incoming_metric(link, value, now)
            self._neighborhood_changed(now)

    def flooding_mprs(self, interface_id=None):
        return self.neighborhood.flooding_mprs(interface_id)

    def routing_mprs(self):
        return frozenset(n.originator for n in self.neighborhood.neighbors if n.routing_mpr)

    def hello_revision(self, interface_id: InterfaceId) -> int:
        """Version of this interface's advertised addresses, metrics, MPRs and willingness."""
        return self.neighborhood.manet_interface(interface_id).hello_revision

    def prepare_hello(self, interface_id: InterfaceId, *, now: float, periodic=True) -> HelloMessage:
        interface = self.neighborhood.manet_interface(interface_id)
        self.expire(now)
        params = interface.parameters
        return HelloMessage.from_entries(
            originator=self.originator,
            validity=params.h_hold_time,
            interval=params.hello_interval if periodic else None,
            willingness=(self.will_flooding, self.will_routing),
            metric_type=self.metric_type,
            entries=interface.hello_entries,
        )

    def receive_hello(
        self,
        hello: HelloMessage,
        *,
        interface_id: InterfaceId,
        source_address,
        now: float,
        incoming_metric=None
    ) -> bool:
        """Apply a decoded HELLO after checking the local receiving context."""
        interface = self.neighborhood.manet_interface(interface_id)
        self._check_time(now)
        metric = None if incoming_metric is None else LinkMetricValue.quantize(incoming_metric)
        try:
            if hello.address_family != self.address_family:
                return False
            validity = hello.validity
            if not isfinite(now + validity):
                return False
            willingness = hello.willingness
            entries = hello.read_addresses(self.metric_type)
            sending, addresses, originator = self._resolve_hello(entries, hello.originator, source_address, now)
            # RFC 7181 §15.3.1 includes different addresses on this receiving interface.
            for kind in MetricKind:
                values = {
                    entry.metrics[kind]
                    for address in interface.addresses
                    if (entry := entries.get(address)) is not None and kind in entry.metrics
                }
                if len(values) > 1:
                    return False
        except ValueError:
            return False
        self.expire(now)
        if self.neighborhood.apply_hello(
            interface, entries, sending, addresses, originator, now,
            validity=validity, willingness=willingness, incoming_metric=metric,
            owned=self.owned_addresses, local_attached=self._local_attached,
        ):
            self._neighborhood_changed(now)
        return True

    def _resolve_hello(
        self,
        entries: dict[NetworkAddress, HelloAddress],
        originator: IPAddress | None,
        source_address,
        now: float,
    ) -> tuple[frozenset[NetworkAddress], frozenset[NetworkAddress], IPAddress | None]:
        source = ip_address(source_address)
        if source.version != self.address_family:
            raise ValueError('incorrect source address family')

        addresses, sending = set(), set()
        for address, entry in entries.items():
            if entry.local_if is not None:
                addresses.add(address)
                if entry.local_if == LocalIf.THIS_IF:
                    sending.add(address)
        owned = self._owned_addresses(now)
        if any(_overlaps(address, owned) for address in addresses):
            raise ValueError('remote interface overlaps a local address')

        if originator is None:
            if not addresses:
                originator = source
            elif len(addresses) == 1:
                address = next(iter(addresses))
                if address.prefixlen == address.max_prefixlen:
                    originator = address.network_address

        if not sending:
            source_network = ip_network(source)
            if _overlaps(source_network, owned):
                raise ValueError('source overlaps a local address')
            sending.add(source_network)
            addresses.add(source_network)
        identities = addresses
        if originator is not None:
            identity = ip_network(originator)
            if _overlaps(identity, owned):
                raise ValueError('remote originator overlaps local ownership')
            if any(
                originator in address and (entry.link_status is not None or entry.neighbor_status is not None)
                for address, entry in entries.items()
            ):
                raise ValueError('neighbor status overlaps message originator')
            identities = identities | {identity}
        if any(prefix.subnet_of(address) for prefix in self._local_attached for address in identities):
            raise ValueError('HELLO identity contains a locally attached network')
        return frozenset(sending), frozenset(addresses), originator

    # Expiration and updates after local state changes

    def _check_time(self, now):
        if not isfinite(now) or now < self._now:
            raise ValueError('NHDP time must be finite and monotonic')

    @property
    def next_expiry(self) -> float | None:
        times = chain(
            self.neighborhood.deadlines(),
            self._processed.values(),
            self._forwarded.values(),
            *(values.values() for values in self._received.values()),
            (self._next_tc_expiry(), self._last_nonempty_tc + self.tc_parameters.advertisement_hold_time),
        )
        return min((t for t in times if t is not None and t > self._now), default=None)

    def expire(self, now: float):
        """Apply deadlines in chronological order, even if the caller jumps ahead."""
        self._check_time(now)
        if now == self._now:
            return
        while (deadline := self.next_expiry) is not None and deadline <= now:
            self._now = deadline
            changed = self.neighborhood.expire(deadline)
            self._expire_tc(deadline)
            for records in (self._processed, self._forwarded, *self._received.values()):
                for key, end in tuple(records.items()):
                    if end <= deadline:
                        del records[key]
            if changed:
                self._neighborhood_changed(deadline)
            else:
                self._refresh_routing(deadline)
        self._now = now

    def _local_changed(self, now):
        self._purge_owned_tc(self.owned_addresses, local_attached=self._local_attached)
        self._neighborhood_changed(now)

    def _neighborhood_changed(self, now):
        self.neighborhood.refresh_mprs(now)
        self.neighborhood.refresh_hellos(now)
        self._sync_advertised()
        self._refresh_routing(now)

    # TC generation and reception

    @property
    def ansn(self):
        return self._ansn

    @property
    def advertised_addresses(self):
        return self._advertised

    @property
    def processed_messages(self):
        return MappingProxyType(self._processed)

    @property
    def forwarded_messages(self):
        return MappingProxyType(self._forwarded)

    @property
    def received_messages(self):
        return MappingProxyType({key: MappingProxyType(value) for key, value in self._received.items()})

    @property
    def tc_required(self):
        return bool(self.neighborhood.manet_interfaces) and (
            bool(self._advertised)
            or self._now < self._last_nonempty_tc + self.tc_parameters.advertisement_hold_time
        )

    def set_attached_network(self, address, *, metric, hops=1, now):
        address = self._address(address)
        cost = LinkMetricValue.quantize(metric)
        self._check_time(now)
        if not isinstance(hops, int) or not 0 <= hops <= 255:
            raise ValueError('gateway distance must be in 0..255')
        if not is_routable(address) or self.originator == address.network_address and address.prefixlen == address.max_prefixlen:
            raise ValueError('invalid attached network')
        self.expire(now)
        interfaces = self.owned_addresses | self.neighborhood.neighbor_by_address.keys()
        if any(address.subnet_of(local) for local in interfaces):
            raise ValueError('attached network is contained in a known interface address')
        if any(ip_network(n.originator) == address for n in self.neighborhood.neighbors if n.originator is not None):
            raise ValueError('attached network equals a neighbor originator')
        self._local_attached[address] = TCAddress(address, metric=cost, gateway_hops=hops)
        self.neighborhood.purge_owned((), (address,))
        self._local_changed(now)

    def remove_attached_network(self, address, *, now):
        address = self._address(address)
        if address not in self._local_attached:
            raise ValueError('attached network not configured')
        self.expire(now)
        del self._local_attached[address]
        self._local_changed(now)

    @property
    def next_tc_time(self) -> float:
        """Earliest generation time allowed by TC_MIN_INTERVAL."""
        return self._last_tc + self.tc_parameters.min_interval

    def prepare_tc(self, *, now: float) -> TCMessage | None:
        """Snapshot one complete TC when a new advertisement is due."""
        self.expire(now)
        if not self.tc_required or now < self.next_tc_time:
            return None
        return TCMessage.from_entries(
            originator=self.originator,
            seq_num=self._message_sequence,
            hop_limit=self.tc_parameters.hop_limit,
            validity=self.tc_parameters.hold_time,
            interval=self.tc_parameters.interval,
            ansn=self.ansn,
            metric_type=self.metric_type,
            entries=self._advertised,
        )

    def record_tc_generated(self, tc: TCMessage, *, now: float):
        """Advance TC generation state after message validation."""
        self._message_sequence = (tc.seq_num + 1) & 0xffff
        self._last_tc = now
        if tc.address_blocks:
            self._last_nonempty_tc = now

    def receive_tc(self, received: TCMessage, *, interface_id, source_address, now: float) -> TCReception:
        """Validate before mutation; process once and independently consider flooding."""
        interface = self.neighborhood.manet_interface(interface_id)
        self._check_time(now)
        source = ip_address(source_address)
        if source.version != self.address_family:
            raise ValueError('source address family differs from instance')
        try:
            if received.address_family != self.address_family:
                return TCReception()
            originator = received.originator
            validity = received.validity
            ansn = received.ansn
            complete = received.complete
            entries = received.read_addresses(self.metric_type)
        except ValueError:
            return TCReception()
        if (
            _overlaps(ip_network(originator), self._owned_addresses(now), self._local_attached)
            or not isfinite(now + validity)
            or any(entry.roles & 2 and not is_routable(entry.address) for entry in entries)
        ):
            return TCReception()
        self.expire(now)
        links = tuple(interface.symmetric_links(source, now))
        if not links:
            return TCReception()
        signature = (received.message_type, originator, received.seq_num)
        processed = signature not in self._processed
        if processed:
            self._processed[signature] = now + self.tc_parameters.processed_hold_time
            self._apply_tc(
                originator, ansn, entries,
                validity=validity, complete=complete,
                now=now,
                owned=self._owned_addresses(now),
                local_attached=self._local_attached,
            )
            self._refresh_routing(now)
        if received.can_forward:
            seen = self._received.setdefault(interface_id, {})
            if signature not in seen:
                seen[signature] = now + self.tc_parameters.received_hold_time
                if signature not in self._forwarded and any(l.flooding_mpr_selector for l in links):
                    self._forwarded[signature] = now + self.tc_parameters.forwarded_hold_time
                    return TCReception(True, processed, self.neighborhood.manet_interfaces)
        return TCReception(True, processed)

    def _sync_advertised(self):
        addresses = {}
        for neighbor in self.neighborhood.neighbors:
            if (
                not neighbor.symmetric
                or not neighbor.routing_mpr_selector
                or neighbor.originator is None
                or neighbor.out_metric is None
            ):
                continue
            originator = ip_network(neighbor.originator)
            addresses[originator] = TCAddress(originator, roles=1, metric=neighbor.out_metric)
            for address in neighbor.addresses:
                if is_routable(address):
                    roles = 3 if address == originator else 2
                    addresses[address] = TCAddress(address, roles=roles, metric=neighbor.out_metric)
        addresses.update(self._local_attached)
        advertised = tuple(sorted(addresses.values(), key=lambda item: _address_key(item.address)))
        if advertised != self._advertised:
            self._advertised = advertised
            self._ansn = (self._ansn + 1) & 0xffff

    # Routing graph and terminal destinations

    def routing_graph_data(self) -> dict:
        """Return a detached JSON-ready node-link snapshot of the routing graph."""
        data = nx.node_link_data(self.graph, edges='edges')
        data['graph'] = data['graph'].copy()
        for node in data['nodes']:
            node['id'] = str(node['id'])
        for edge in data['edges']:
            for key in ('source', 'target', 'local_address', 'next_hop'):
                if key in edge:
                    edge[key] = str(edge[key])
        return data

    @property
    def routing_revision(self) -> int:
        return self._routing_revision

    @property
    def owned_addresses(self) -> frozenset[NetworkAddress]:
        return self._owned_addresses(self._now)

    @property
    def local_attached(self) -> tuple[NetworkAddress, ...]:
        return tuple(self._local_attached)

    @property
    def direct_routes(self) -> tuple[Route, ...]:
        return self._direct_routes

    def two_hop_destinations(self) -> Iterable[tuple[IPAddress, NetworkAddress, int]]:
        for neighbor in self.neighborhood.neighbors:
            if not neighbor.symmetric or not neighbor.will_routing or neighbor.originator is None:
                continue
            for link in neighbor.links:
                for item in link.two_hop.values():
                    if item.out_metric is not None and is_routable(item.address):
                        yield neighbor.originator, item.address, item.out_metric

    def _refresh_routing(self, now):
        owned = self._owned_addresses(now)
        local_inputs = (
            frozenset(
                (key, iface.addresses, link.neighbor_addresses, link.out_metric)
                for key, iface in self.interfaces.items()
                for link in iface.links
                if link.status(now) == LinkStatus.SYMMETRIC
            ),
            frozenset(
                (n.addresses, n.originator)
                for n in self.neighborhood.neighbors
                if n.symmetric
            ),
            frozenset(self.two_hop_destinations()),
            owned,
            frozenset(self._local_attached),
        )
        inputs = (local_inputs, self._tc_route_input)
        if inputs == self._route_input:
            return
        if self._route_input is None or local_inputs != self._route_input[0]:
            self._sync_first_hops(now, owned)
        self.graph.remove_nodes_from(set(nx.isolates(self.graph)) - {self.originator})
        self._route_input = inputs
        self._routing_revision += 1

    def _sync_first_hops(self, now, owned):
        first_hops, direct = {}, []
        for neighbor in self.neighborhood.neighbors:
            if not neighbor.symmetric:
                continue
            options = []
            for link in neighbor.links:
                if link.status(now) != LinkStatus.SYMMETRIC or link.out_metric is None:
                    continue
                interface = link.interface
                local = min(interface.addresses, key=_address_key).network_address
                remote = min(
                    link.neighbor_addresses,
                    key=lambda address: (
                        address.network_address != neighbor.originator,
                        *_address_key(address),
                    )
                ).network_address
                options.append(Route(ip_network(remote), remote, interface.interface_id, local, link.out_metric, 1))
            if not options:
                continue
            first = min(options, key=lambda route: route.rank)
            target = neighbor.originator
            if target is not None and not _overlaps(ip_network(target), owned, self._local_attached):
                if target not in first_hops or first.rank < first_hops[target].rank:
                    first_hops[target] = first
            direct.extend(replace(first, destination=address) for address in neighbor.addresses)

        originator = self.originator
        self.graph.remove_edges_from(
            [
                (originator, target)
                for target in self.graph[originator]
                if target not in first_hops
            ]
        )
        for target, route in first_hops.items():
            self.graph.add_edge(
                originator,
                target,
                metric=route.metric,
                interface_id=route.interface_id,
                local_address=route.local_address,
                next_hop=route.next_hop
            )
        self._direct_routes = tuple(direct)

    # Remote TC information

    @property
    def advertising(self):
        return tuple(self._advertising.values())

    @property
    def routable(self):
        return tuple(self._routable.values())

    @property
    def remote_attached(self):
        return tuple(self._remote_attached.values())

    def _remote_edges(self):
        return (
            (source, target, data)
            for source, target, data in self.graph.edges(data=True)
            if source != self._originator
        )

    @property
    def _tc_route_input(self):
        return (
            frozenset((source, target, data['metric']) for source, target, data in self._remote_edges()),
            frozenset((item.originator, item.destination, item.metric) for item in self._routable.values()),
            frozenset(
                (item.originator, item.destination, item.metric, item.hops)
                for item in self._remote_attached.values()
            ),
        )

    def _next_tc_expiry(self):
        records = chain(self._advertising.values(), self._routable.values(), self._remote_attached.values())
        return min(
            chain(
                (item.expires for item in records),
                (data['expires'] for _, _, data in self._remote_edges())
            ),
            default=None
        )

    def _apply_tc(
        self,
        originator: IPAddress,
        ansn: int | None,
        entries: list[TCAddress],
        *,
        validity: float,
        complete: bool,
        now: float,
        owned,
        local_attached,
    ) -> bool:
        if ansn is None or originator == self._originator:
            return False
        previous = self._advertising.get(originator)
        if previous and ansn != previous.seq_num and not seq_newer(ansn, previous.seq_num):
            return False
        end = now + validity
        self._advertising[originator] = AdvertisingRouter(originator, ansn, end)
        owned = tuple(owned)
        local_attached = tuple(local_attached)
        for item in entries:
            neighbor_address = item.roles and not _overlaps(item.address, owned, local_attached)
            if neighbor_address and item.roles & 1:
                edge = (originator, item.address.network_address)
                if item.metric is None:
                    self.graph.remove_edges_from([edge])
                else:
                    self.graph.add_edge(*edge, metric=item.metric, seq_num=ansn, expires=end)
            for group, enabled in (
                (self._routable, neighbor_address and item.roles & 2),
                (self._remote_attached, item.gateway_hops is not None and not _fully_owned(item.address, owned, local_attached)),
            ):
                if not enabled:
                    continue
                key = originator, item.address
                if item.metric is None:
                    group.pop(key, None)
                else:
                    args = (originator, item.address, item.metric, ansn, end)
                    group[key] = (
                        AttachedNetworkTuple(*args, item.gateway_hops) if group is self._remote_attached
                        else TopologyTuple(*args)
                    )
        if complete:
            self.graph.remove_edges_from(
                [
                    (originator, target)
                    for target, data in self.graph.succ.get(originator, {}).items()
                    if seq_newer(ansn, data['seq_num'])
                ]
            )
            for group in (self._routable, self._remote_attached):
                for key, item in tuple(group.items()):
                    if item.originator == originator and seq_newer(ansn, item.seq_num):
                        del group[key]
        return True

    def _expire_tc(self, now):
        for key, item in tuple(self._advertising.items()):
            if item.expires <= now:
                del self._advertising[key]
        self.graph.remove_edges_from(
            [
                (source, target)
                for source, target, data in self._remote_edges()
                if data['expires'] <= now or source not in self._advertising
            ]
        )
        for group in (self._routable, self._remote_attached):
            for key, item in tuple(group.items()):
                if item.expires <= now or item.originator not in self._advertising:
                    del group[key]

    def _purge_owned_tc(self, owned, *, local_attached=()):
        owned = tuple(owned)
        local_attached = tuple(local_attached)
        for key in tuple(self._advertising):
            if _overlaps(ip_network(key), owned, local_attached):
                del self._advertising[key]
        self.graph.remove_edges_from(
            [
                (source, target)
                for source, target, _ in self._remote_edges()
                if source not in self._advertising or _overlaps(ip_network(target), owned, local_attached)
            ]
        )
        for group in (self._routable, self._remote_attached):
            for key, item in tuple(group.items()):
                network = ip_network(item.destination)
                local = (
                    _fully_owned(network, owned, local_attached) if group is self._remote_attached
                    else _overlaps(network, owned, local_attached)
                )
                if local or item.originator not in self._advertising:
                    del group[key]
