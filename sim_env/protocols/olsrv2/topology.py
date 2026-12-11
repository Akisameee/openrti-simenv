"""One OLSRv2 node's HELLO, MPR, TC and topology state."""
from dataclasses import dataclass, replace
from ipaddress import ip_address, ip_network
from itertools import chain
from math import inf, isfinite
from os.path import commonprefix
from types import MappingProxyType
from typing import Iterable, Mapping

import networkx as nx

from .common import (
    IPAddress,
    InterfaceId,
    InterfaceParameters,
    LinkStatus,
    LocalInterface,
    NetworkAddress,
    OLSRv2LinkTuple,
    OLSRv2NeighborTuple,
    OLSRv2TwoHopTuple,
    AdvertisingRouter,
    AttachedNetworkTuple,
    Route,
    TCReception,
    TopologyTuple,
    _fully_owned,
    _overlaps,
    is_routable,
    route_rank,
    seq_newer,
)
from .message import (
    AddressBlock,
    AddressTLV,
    AddressTLVBlock,
    AddressTLVPacket,
    HelloMessage,
    LinkMetricValue,
    LocalIf,
    ManetMessage,
    MessageTLV,
    MessageTLVBlock,
    MessageTLVPacket,
    MetricKind,
    MPRValue,
    MPRWillingValue,
    NeighborAddressTypeValue,
    OLSRAddressTLV,
    OLSRMessageTLV,
    TCMessage,
    TimeCodeField,
)


def _overlap(left, right):
    return any(a.overlaps(b) for a in left for b in right)


def _metric_fields(value: int) -> tuple[int, int]:
    if not isinstance(value, int) or not 1 <= value <= 16776960:
        raise ValueError('invalid metric')
    exponent = max(0, (value + 255).bit_length() - 9)
    scale = 1 << exponent
    return exponent, (value + 256 + scale - 1) // scale - 257


def _metric_value(exponent: int, mantissa: int) -> int:
    return ((257 + mantissa) << exponent) - 256


def _metric(value):
    return _metric_value(*_metric_fields(value))


def _read_metric(value: LinkMetricValue | bytes) -> tuple[int, int]:
    if isinstance(value, bytes):
        value = LinkMetricValue(value[:2].ljust(2, b'\0'))
    return value.kinds, _metric_value(value.exponent, value.mantissa)


def _time_tlvs(validity: float, interval: float | None) -> list[MessageTLVPacket]:
    tlvs = [MessageTLVPacket(type=MessageTLV.VALIDITY_TIME, flags=0x10, value=validity)]
    if interval is not None:
        tlvs.append(MessageTLVPacket(type=MessageTLV.INTERVAL_TIME, flags=0x10, value=interval))
    return tlvs


def _read_message_tlvs(message: HelloMessage | TCMessage) -> tuple[float, MessageTLVPacket | None]:
    is_tc = isinstance(message, TCMessage)
    extra_type = OLSRMessageTLV.CONTENT_SEQUENCE if is_tc else OLSRMessageTLV.MPR_WILLING
    times, extra = {}, None
    for tlv in message.tlv_block.tlvs:
        if tlv.flags & 0x64 or tlv.flags & 0x18 == 0x08:
            raise ValueError('invalid message TLV flags')
        extension = tlv.type_ext or 0
        if tlv.type in (MessageTLV.VALIDITY_TIME, MessageTLV.INTERVAL_TIME) and extension == 0:
            if tlv.type in times:
                raise ValueError('duplicate control message time TLV')
            value = tlv.value
            if isinstance(value, bytes):
                if not value or len(value) % 2 == 0 or (len(value) > 1 and is_tc and message.hop_count is None):
                    raise ValueError('invalid hop-dependent time TLV')
                thresholds = value[1::2]
                if 255 in thresholds or any(a >= b for a, b in zip(thresholds, thresholds[1:])):
                    raise ValueError('invalid time TLV hop thresholds')
                distance = 255 if message.hop_count is None else min(255, message.hop_count + 1)
                index = next((i for i, limit in enumerate(thresholds) if distance <= limit), len(thresholds))
                value = TimeCodeField.decode(value[2 * index])
            if value is None:
                raise ValueError('missing time TLV value')
            times[tlv.type] = value
        elif tlv.type == extra_type and (extension == 0 or (is_tc and extension == 1)):
            if extra is not None:
                raise ValueError('duplicate control message TLV')
            extra = tlv
    if MessageTLV.VALIDITY_TIME not in times:
        raise ValueError('missing validity time')
    return times[MessageTLV.VALIDITY_TIME], extra


def _address_block(addresses: list[NetworkAddress], tlvs: list[AddressTLVPacket]) -> AddressBlock:
    packed = [address.network_address.packed for address in addresses]
    head = commonprefix(packed) if len(packed) > 1 else b''
    prefixes = [address.prefixlen for address in addresses]
    flags = 0x80 if head else 0
    if all(prefix == addresses[0].max_prefixlen for prefix in prefixes):
        prefixes = []
    elif min(prefixes) == max(prefixes):
        flags |= 0x10
        prefixes = prefixes[:1]
    else:
        flags |= 0x08
    return AddressBlock(
        num_addr=len(addresses),
        flags=flags,
        head_length=len(head),
        head=head,
        mids=b''.join(raw[len(head):] for raw in packed),
        prefixes=prefixes,
        tlv_block=AddressTLVBlock(tlvs=tlvs),
    )


def _address_block_tlvs(message: ManetMessage):
    for block in message.address_blocks:
        if block.flags & 0x60 == 0x60 or block.flags & 0x18 == 0x18:
            raise ValueError('invalid address block flags')
        addresses = [
            ip_network((ip_address(raw), prefix), strict=False)
            for raw, prefix in zip(block.addresses, block.prefix_lengths)
        ]
        for tlv in block.tlv_block.tlvs:
            if tlv.flags & 0x60 == 0x60 or tlv.flags & 0x18 == 0x08:
                raise ValueError('invalid address TLV flags')
            start, stop = 0, len(addresses) - 1
            if tlv.flags & 0x60:
                start = tlv.index_start
                stop = tlv.index_stop if tlv.flags & 0x20 else start
            if not 0 <= start <= stop < len(addresses):
                raise ValueError('TLV index outside address block')
            value = tlv.value if tlv.flags & 0x10 else b''
            extension = tlv.type_ext or 0
            if tlv.flags & 0x04:
                count = stop - start + 1
                if tlv.flags & 0x50 != 0x10 or len(value) % count:
                    raise ValueError('invalid multivalue address TLV')
                width = len(value) // count
                for offset, address in enumerate(addresses[start:stop + 1]):
                    yield address, tlv.type, extension, value[offset * width:(offset + 1) * width]
            else:
                for address in addresses[start:stop + 1]:
                    yield address, tlv.type, extension, value


def _tlv_byte(value: int | bytes) -> int:
    # RFC 7188 ignores excess octets and zero-extends short values.
    if isinstance(value, bytes):
        return value[0] if value else 0
    return value


def _willingness(value):
    if not isinstance(value, int) or not 0 <= value <= 15:
        raise ValueError('willingness must be in 0..15')
    return value


@dataclass(frozen=True, slots=True)
class TCParameters:
    interval: float = 5.0
    min_interval: float = 1.25
    hold_time: float = 15.0
    advertisement_hold_time: float = 15.0
    received_hold_time: float = 30.0
    processed_hold_time: float = 30.0
    forwarded_hold_time: float = 30.0
    hop_limit: int = 255

    def __post_init__(self):
        times = (
            self.interval,
            self.hold_time,
            self.received_hold_time,
            self.processed_hold_time,
            self.forwarded_hold_time
        )
        if any(not isfinite(t) or t <= 0 for t in times):
            raise ValueError('TC intervals must be finite and positive')
        if (
            not isfinite(self.min_interval)
            or not 0 <= self.min_interval <= self.interval <= self.hold_time
        ):
            raise ValueError('require TC_MIN_INTERVAL <= TC_INTERVAL <= T_HOLD_TIME')
        if not isfinite(self.advertisement_hold_time) or self.advertisement_hold_time < 0:
            raise ValueError('A_HOLD_TIME must be finite and nonnegative')
        if not isinstance(self.hop_limit, int) or not 1 <= self.hop_limit <= 255:
            raise ValueError('TC hop limit must be in 1..255')
        if not all(TimeCodeField.is_representable(t) for t in (self.interval, self.hold_time)):
            raise ValueError('advertised TC times must be representable')


@dataclass(frozen=True, slots=True)
class _HelloAddress:
    local_if: int | None
    link_status: int | None
    neighbor_status: int | None
    metrics: Mapping[MetricKind, int]
    mpr: tuple[bool, bool] | None


@dataclass(frozen=True, slots=True)
class _TCAddress:
    address: NetworkAddress
    roles: int = 0
    metric: int | None = None
    gateway_hops: int | None = None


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
        if any(not isfinite(value) or value < 0 for value in (n_hold_time, i_hold_time)):
            raise ValueError('NHDP hold times must be finite and nonnegative')
        self.address_family = address_family
        self.n_hold_time = n_hold_time
        self.i_hold_time = i_hold_time
        self._now = -inf
        self._interfaces: dict[InterfaceId, LocalInterface] = {}
        self._links: dict[InterfaceId, list[OLSRv2LinkTuple]] = {}
        self._two_hop: dict[InterfaceId, list[OLSRv2TwoHopTuple]] = {}
        self._neighbors: list[OLSRv2NeighborTuple] = []
        self._lost: dict[NetworkAddress, float] = {}
        self._removed: dict[NetworkAddress, float] = {}

        self._originator = ip_address(originator)
        if self._originator.version != address_family:
            raise ValueError('originator address family differs from instance')
        if not isinstance(metric_type, int) or not 0 <= metric_type <= 255:
            raise ValueError('metric type must be in 0..255')
        self._metric_type = metric_type
        self._default_in_metric = _metric(default_in_metric)
        self._will_flooding = _willingness(will_flooding)
        self._will_routing = _willingness(will_routing)
        self._flooding_inputs = {}
        self._flooding_selection = {}
        self._routing_input = None
        self._routing_selection = frozenset()

        self.tc_parameters = tc_parameters if tc_parameters is not None else TCParameters()
        if not isinstance(self.tc_parameters, TCParameters):
            raise ValueError('expected TCParameters')
        self._graph = nx.DiGraph()
        self._graph.add_node(self.originator)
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
        return MappingProxyType(self._interfaces)

    def _address(self, address) -> NetworkAddress:
        value = ip_network(address, strict=False)
        if value.version != self.address_family:
            raise ValueError('address family differs from NHDP instance')
        return value

    def _local_addresses(self):
        return frozenset(addr for iface in self._interfaces.values() for addr in iface.addresses)

    def _owned_addresses(self, now):
        return self._local_addresses() | {ip_network(self.originator)} | {
            addr
            for addr, end in self._removed.items()
            if end > now
        }

    def _manet_interface(self, interface_id):
        interface = self._interfaces[interface_id]
        if not interface.manet:
            raise ValueError('HELLO requires a MANET interface')
        return interface

    def add_interface(
        self,
        interface_id: InterfaceId,
        addresses: Iterable,
        *,
        now: float,
        manet=True,
        parameters: InterfaceParameters | None = None
    ):
        if interface_id in self._interfaces:
            raise ValueError('interface already exists')
        addresses = frozenset(self._address(addr) for addr in addresses)
        if not addresses:
            raise ValueError('interface needs at least one address')
        parameters = parameters if parameters is not None else InterfaceParameters()
        if not isinstance(parameters, InterfaceParameters):
            raise ValueError('expected InterfaceParameters')
        self._check_local_overlap(addresses, manet)
        self.expire(now)
        self._interfaces[interface_id] = LocalInterface(addresses, manet, parameters)
        if manet:
            self._links[interface_id] = []
            self._two_hop[interface_id] = []
        self._added_addresses(addresses, now)

    def _check_local_overlap(self, addresses, manet, except_id=None):
        for interface_id, interface in self._interfaces.items():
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
        interface = self._interfaces[interface_id]
        self.expire(now)
        del self._interfaces[interface_id]
        self._links.pop(interface_id, None)
        self._two_hop.pop(interface_id, None)
        for address in interface.addresses - self._local_addresses():
            if self.i_hold_time:
                self._removed[address] = now + self.i_hold_time
        self._reconcile_state(now)

    def add_address(self, interface_id: InterfaceId, address, *, now: float):
        interface = self._interfaces[interface_id]
        address = self._address(address)
        self._check_local_overlap([address], interface.manet, except_id=interface_id)
        self.expire(now)
        self._interfaces[interface_id] = replace(interface, addresses=interface.addresses | {address})
        self._added_addresses((address,), now)

    def remove_address(self, interface_id: InterfaceId, address, *, now: float):
        interface = self._interfaces[interface_id]
        address = self._address(address)
        if address not in interface.addresses:
            raise ValueError('address not assigned to interface')
        if len(interface.addresses) == 1:
            self.remove_interface(interface_id, now=now)
            return
        self.expire(now)
        self._interfaces[interface_id] = replace(interface, addresses=interface.addresses - {address})
        if address not in self._local_addresses() and self.i_hold_time:
            self._removed[address] = now + self.i_hold_time
        self._reconcile_state(now)

    def _added_addresses(self, addresses, now):
        # RFC 6130 section 9.3: remove the conflicting remote router, not only
        # the overlapping address, including links on its other interfaces.
        conflicts = [
            n
            for n in self._neighbors
            if _overlap(n.addresses, addresses)
            or (n.originator is not None and any(n.originator in address for address in addresses))
        ]
        removed = frozenset(addr for n in conflicts for addr in n.addresses)
        for address in addresses:
            self._removed.pop(address, None)
        for interface_id, links in self._links.items():
            self._links[interface_id] = [
                link
                for link in links
                if not (
                    link.neighbor_addresses & removed or _overlap(link.neighbor_addresses, addresses)
                )
            ]
        self._reconcile_state(now, added_addresses=addresses)

    # HELLO and MPR

    @property
    def neighbors(self) -> tuple[OLSRv2NeighborTuple, ...]:
        return tuple(self._neighbors)

    def links(self, interface_id: InterfaceId) -> tuple[OLSRv2LinkTuple, ...]:
        return tuple(self._links[interface_id])

    def two_hop(self, interface_id: InterfaceId) -> tuple[OLSRv2TwoHopTuple, ...]:
        return tuple(self._two_hop[interface_id])

    @property
    def lost_neighbors(self):
        return MappingProxyType(self._lost)

    @property
    def removed_addresses(self):
        return MappingProxyType(self._removed)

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
        self._will_flooding, self._will_routing = flooding, routing

    def set_incoming_metric(self, interface_id, neighbor_address, value, *, now):
        self._manet_interface(interface_id)
        self._check_time(now)
        value = _metric(value)
        address = self._address(neighbor_address)
        matches = [
            link
            for link in self._links[interface_id]
            if address in link.neighbor_addresses and link.expires > now
        ]
        if len(matches) != 1:
            raise ValueError('incoming metric requires one existing link')
        self.expire(now)
        self._links[interface_id] = [
            replace(link, in_metric=value)
            if address in link.neighbor_addresses else link
            for link in self._links[interface_id]
        ]
        self._reconcile_state(now)

    def flooding_mprs(self, interface_id=None):
        if interface_id is None:
            selected = frozenset(s for values in self._flooding_selection.values() for s in values)
        else:
            self._manet_interface(interface_id)
            selected = self._flooding_selection.get(interface_id, frozenset())
        return frozenset(
            n.originator
            for n in self._neighbors
            if n.originator is not None
            and any(s <= n.addresses for s in selected)
        )

    def routing_mprs(self):
        return frozenset(
            n.originator
            for n in self._neighbors
            if n.originator is not None and n.addresses in self._routing_selection
        )

    def prepare_hello(self, interface_id: InterfaceId, *, now: float, periodic=True) -> HelloMessage:
        interface = self._manet_interface(interface_id)
        self.expire(now)
        local_interfaces = {
            address: LocalIf.THIS_IF if address in interface.addresses else LocalIf.OTHER_IF
            for address in self._local_addresses()
        }
        link_statuses, link_metrics = {}, {}
        symmetric_links = set()
        for link in self._links[interface_id]:
            if link.pending:
                continue
            status = link.status(now)
            for address in link.neighbor_addresses:
                link_statuses[address] = status
                if status in (LinkStatus.HEARD, LinkStatus.SYMMETRIC) and link.in_metric is not None:
                    link_metrics.setdefault(address, {})[MetricKind.IN_LINK] = link.in_metric
                if status == LinkStatus.SYMMETRIC:
                    symmetric_links.add(address)
                    if link.out_metric is not None:
                        link_metrics.setdefault(address, {})[MetricKind.OUT_LINK] = link.out_metric

        neighbors = {}
        for neighbor in self._neighbors:
            if neighbor.symmetric:
                for address in neighbor.addresses:
                    neighbors.setdefault(address, neighbor)

        addresses = local_interfaces.keys() | link_statuses.keys() | neighbors.keys() | self._lost.keys()
        entries = {}
        for address in sorted(addresses, key=_address_key):
            local_if = local_interfaces.get(address)
            link_status = link_statuses.get(address)
            neighbor_status = None
            metrics = link_metrics.get(address, {})
            mpr = None
            neighbor = neighbors.get(address)
            if neighbor is not None:
                if link_status != LinkStatus.SYMMETRIC:
                    neighbor_status = LinkStatus.SYMMETRIC
                if neighbor.in_metric is not None:
                    metrics[MetricKind.IN_NEIGHBOR] = neighbor.in_metric
                if neighbor.out_metric is not None:
                    metrics[MetricKind.OUT_NEIGHBOR] = neighbor.out_metric
                if address in symmetric_links and (neighbor.flooding_mpr or neighbor.routing_mpr):
                    mpr = (neighbor.flooding_mpr, neighbor.routing_mpr)
            elif local_if is None and link_status is None:
                neighbor_status = LinkStatus.LOST
            entries[address] = _HelloAddress(local_if, link_status, neighbor_status, metrics, mpr)

        params = interface.parameters
        message_tlvs = _time_tlvs(params.h_hold_time, params.hello_interval if periodic else None)
        message_tlvs.append(
            MessageTLVPacket(
                type=OLSRMessageTLV.MPR_WILLING, flags=0x10,
                value=MPRWillingValue(flooding=self.will_flooding, routing=self.will_routing),
            )
        )
        return HelloMessage(
            flags=0x08,
            address_length=len(self.originator.packed) - 1,
            originator=self.originator.packed,
            tlv_block=MessageTLVBlock(tlvs=message_tlvs),
            address_blocks=self._hello_address_blocks(entries),
        )

    def _hello_address_blocks(self, entries: dict[NetworkAddress, _HelloAddress]) -> list[AddressBlock]:
        addresses = list(entries)
        blocks = []
        for offset in range(0, len(addresses), 255):
            group = addresses[offset:offset + 255]
            tlvs = []
            for index, address in enumerate(group):
                entry = entries[address]
                for kind, value in (
                    (AddressTLV.LOCAL_IF, entry.local_if),
                    (AddressTLV.LINK_STATUS, entry.link_status),
                    (AddressTLV.OTHER_NEIGHB, entry.neighbor_status),
                ):
                    if value is not None:
                        tlvs.append(AddressTLVPacket(type=kind, flags=0x50, index_start=index, value=value))
                if entry.mpr is not None:
                    flooding, routing = entry.mpr
                    tlvs.append(
                        AddressTLVPacket(
                            type=OLSRAddressTLV.MPR, flags=0x50, index_start=index,
                            value=MPRValue(flooding=int(flooding), routing=int(routing)),
                        )
                    )
                combined = {}
                for kind, metric in entry.metrics.items():
                    combined[metric] = combined.get(metric, 0) | kind
                for metric, kinds in sorted(combined.items()):
                    exponent, mantissa = _metric_fields(metric)
                    tlvs.append(
                        AddressTLVPacket(
                            type=OLSRAddressTLV.LINK_METRIC, flags=0xd0,
                            type_ext=self.metric_type, index_start=index,
                            value=LinkMetricValue(kinds=kinds, exponent=exponent, mantissa=mantissa),
                        )
                    )
            blocks.append(_address_block(group, tlvs))
        return blocks

    def _read_hello_addresses(self, hello: HelloMessage) -> dict[NetworkAddress, _HelloAddress]:
        allowed = {
            AddressTLV.LOCAL_IF: {LocalIf.THIS_IF, LocalIf.OTHER_IF},
            AddressTLV.LINK_STATUS: {LinkStatus.LOST, LinkStatus.SYMMETRIC, LinkStatus.HEARD},
            AddressTLV.OTHER_NEIGHB: {LinkStatus.LOST, LinkStatus.SYMMETRIC},
        }
        attributes, metrics, mprs = {}, {}, {}
        for address, kind, extension, value in _address_block_tlvs(hello):
            if extension == 0 and kind in allowed:
                status = _tlv_byte(value)
                if status in allowed[kind]:
                    values = attributes.setdefault(address, {})
                    if values.setdefault(kind, status) != status:
                        raise ValueError('conflicting HELLO address attributes')
            elif kind == OLSRAddressTLV.LINK_METRIC and extension == self.metric_type:
                metrics.setdefault(address, []).append(value)
            elif kind == OLSRAddressTLV.MPR and extension == 0:
                if isinstance(value, bytes):
                    value = MPRValue(value[:1].ljust(1, b'\0'))
                flooding, routing = mprs.get(address, (False, False))
                mprs[address] = (flooding or bool(value.flooding), routing or bool(value.routing))

        # Status, metric and MPR TLVs can refer to the same address in different blocks.
        for address, mpr in mprs.items():
            if any(mpr) and attributes.get(address, {}).get(AddressTLV.LINK_STATUS) != LinkStatus.SYMMETRIC:
                raise ValueError('MPR requires symmetric link association')

        entries = {}
        for address, values in attributes.items():
            if AddressTLV.LOCAL_IF in values and len(values) != 1:
                raise ValueError('invalid remote local address')
            by_kind = {}
            for value in metrics.get(address, ()):
                kinds, metric = _read_metric(value)
                for kind in MetricKind:
                    if kind & kinds and by_kind.setdefault(kind, metric) != metric:
                        raise ValueError('conflicting directional metrics')
            entries[address] = _HelloAddress(
                values.get(AddressTLV.LOCAL_IF), values.get(AddressTLV.LINK_STATUS),
                values.get(AddressTLV.OTHER_NEIGHB), by_kind, mprs.get(address),
            )
        return entries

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
        interface = self._manet_interface(interface_id)
        self._check_time(now)
        metric = None if incoming_metric is None else _metric(incoming_metric)
        try:
            originator = self._read_originator(hello)
            if hello.hop_limit not in (None, 1) or hello.hop_count not in (None, 0):
                raise ValueError('HELLO must not be forwarded')
            validity, willing_tlv = _read_message_tlvs(hello)
            if not isfinite(now + validity):
                raise ValueError('HELLO validity exceeds clock range')
            willingness = None
            if willing_tlv is not None:
                value = willing_tlv.value
                if value is None or isinstance(value, bytes):
                    value = MPRWillingValue((value or b'')[:1].ljust(1, b'\0'))
                willingness = (value.flooding, value.routing)
            entries = self._read_hello_addresses(hello)
            sending, addresses, originator = self._resolve_hello(entries, originator, source_address, now)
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
        lost_links = self._apply_hello(
            entries, sending, addresses, originator, interface_id, now,
            validity=validity, willingness=willingness, incoming_metric=metric,
        )
        self._reconcile_state(now, lost_links=lost_links)
        return True

    def _read_originator(self, message: ManetMessage) -> IPAddress | None:
        if message.address_size != (4 if self.address_family == 4 else 16):
            raise ValueError('control message address family differs from receiver')
        if message.originator is None:
            return None
        return ip_address(message.originator)

    def _resolve_hello(
        self,
        entries: dict[NetworkAddress, _HelloAddress],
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
        if _overlap(addresses, owned):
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
            if _overlap((source_network,), owned):
                raise ValueError('source overlaps a local address')
            sending.add(source_network)
            addresses.add(source_network)
        identities = addresses
        if originator is not None:
            identity = ip_network(originator)
            if _overlap((identity,), owned):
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

    def _apply_hello(
        self,
        entries,
        sending,
        addresses,
        originator,
        interface_id,
        now,
        *,
        validity,
        willingness,
        incoming_metric,
    ):
        # RFC 7181 §15.3.2: retire a stale, disjoint identity using this originator.
        if willingness is not None and originator is not None:
            stale = [
                n
                for n in self._neighbors
                if n.originator == originator
                and not _overlap(n.addresses, addresses)
            ]
            if stale:
                removed = frozenset(a for n in stale for a in n.addresses)
                for key, links in self._links.items():
                    self._links[key] = [l for l in links if not l.neighbor_addresses & removed]
                self._reconcile_neighbors(now, self._neighbor_links())
                self._prune_two_hop(now)
        interface = self._interfaces[interface_id]
        # Sections 12.3–12.4: reconcile identity using advertised address overlap.
        matches = [n for n in self._neighbors if _overlap(n.addresses, addresses)]
        removed = frozenset(addr for n in matches for addr in n.addresses) - addresses
        lost = frozenset(addr for n in matches if n.symmetric for addr in n.addresses) - addresses
        neighbor = (
            replace(matches[0], addresses=addresses) if len(matches) == 1
            else OLSRv2NeighborTuple(addresses)
        )
        self._neighbors = [n for n in self._neighbors if n not in matches] + [neighbor]
        if self.n_hold_time:
            for address in lost:
                self._lost.setdefault(address, now + self.n_hold_time)
        # Sections 12.5–12.6: retire addresses on every local interface before
        # applying this interface's HELLO. Prune associations whose link vanished.
        lost_links = []
        for key, links in self._links.items():
            lost_links.extend(
                (key, link.neighbor_addresses, addresses)
                for link in links
                if not link.neighbor_addresses - removed
                and link.status(now) == LinkStatus.SYMMETRIC
            )
            self._links[key] = [
                replace(link, neighbor_addresses=link.neighbor_addresses - removed)
                for link in links
                if link.neighbor_addresses - removed
            ]
            self._two_hop[key] = [
                replace(t, neighbor_addresses=t.neighbor_addresses - removed)
                for t in self._two_hop[key]
                if t.neighbor_addresses - removed
            ]
        links = self._links[interface_id]
        matching = [link for link in links if link.neighbor_addresses & sending]
        self._links[interface_id] = [item for item in links if item not in matching]
        if len(matching) == 1:
            link = matching[0]
            # Keep the source-interface identity of retained partial HELLO data
            # equal to its link's address list (RFC 6130 Appendix B).
            self._two_hop[interface_id] = [
                replace(t, neighbor_addresses=sending)
                if t.neighbor_addresses & link.neighbor_addresses else t
                for t in self._two_hop[interface_id]
                if not (t.neighbor_addresses & link.neighbor_addresses and t.address in addresses)
            ]
        else:
            link = OLSRv2LinkTuple(frozenset(), -inf, -inf, now + validity)
            lost_links.extend(
                (interface_id, previous.neighbor_addresses, addresses)
                for previous in matching
                if previous.status(now) == LinkStatus.SYMMETRIC
            )
        reported = {
            entry.link_status
            for address in interface.addresses
            if (entry := entries.get(address)) is not None and entry.link_status is not None
        }
        sym_until, expires = link.symmetric_until, link.expires
        if reported & {LinkStatus.HEARD, LinkStatus.SYMMETRIC}:
            sym_until = now + validity
        elif LinkStatus.LOST in reported and sym_until > now:
            sym_until = -inf
            if link.heard_until > now and not link.pending and not link.lost:
                expires = now + interface.parameters.l_hold_time
        heard_until = max(now + validity, sym_until)
        link = replace(
            link,
            neighbor_addresses=sending,
            heard_until=heard_until,
            symmetric_until=sym_until,
            expires=expires
        )
        if link.pending:
            link = replace(link, expires=max(expires, heard_until))
        elif link.status(now) in (LinkStatus.HEARD, LinkStatus.SYMMETRIC):
            link = replace(link, expires=max(expires, heard_until + interface.parameters.l_hold_time))
        link, updated_neighbor = self._update_hello_link(
            link, neighbor, entries, originator, interface_id, now,
            willingness=willingness, incoming_metric=incoming_metric,
        )
        self._neighbors = [updated_neighbor if item is neighbor else item for item in self._neighbors]
        self._links[interface_id].append(link)
        if (
            len(matching) == 1
            and matching[0].status(now) == LinkStatus.SYMMETRIC
            and link.status(now) != LinkStatus.SYMMETRIC
        ):
            lost_links.append((interface_id, matching[0].neighbor_addresses, addresses))
        # Discard stale source associations before merging this HELLO's two-hop data.
        self._prune_two_hop(now, lost_links=lost_links)
        if link.status(now) == LinkStatus.SYMMETRIC:
            local = self._owned_addresses(now)
            tuples = self._two_hop[interface_id]
            for address, entry in entries.items():
                if address in addresses or _overlap([address], local):
                    continue
                link_status, other_status = entry.link_status, entry.neighbor_status
                symmetric = link_status == LinkStatus.SYMMETRIC or other_status == LinkStatus.SYMMETRIC
                withdrawn = link_status in (LinkStatus.LOST, LinkStatus.HEARD) or other_status == LinkStatus.LOST
                if symmetric or withdrawn:
                    previous = next(
                        (
                            t
                            for t in tuples
                            if t.address == address
                            and t.neighbor_addresses & sending
                        ),
                        None
                    )
                    tuples[:] = [
                        t
                        for t in tuples
                        if not (
                            t.address == address and t.neighbor_addresses & sending
                        )
                    ]
                    if symmetric:
                        item = (
                            replace(previous, neighbor_addresses=sending, expires=now + validity)
                            if previous is not None else OLSRv2TwoHopTuple(sending, address, now + validity)
                        )
                        if willingness is not None and originator is not None:
                            item = replace(
                                item,
                                in_metric=entry.metrics.get(MetricKind.IN_NEIGHBOR),
                                out_metric=entry.metrics.get(MetricKind.OUT_NEIGHBOR)
                            )
                        tuples.append(item)
        return lost_links

    def _update_hello_link(
        self,
        link,
        neighbor,
        entries,
        originator,
        interface_id,
        now,
        *,
        willingness,
        incoming_metric,
    ):
        link = replace(
            link,
            in_metric=(
                incoming_metric if incoming_metric is not None
                else link.in_metric if link.in_metric is not None
                else self._default_in_metric
            )
        )
        if willingness is not None and originator is not None:
            if link.status(now) == LinkStatus.SYMMETRIC:
                out_metric = link.out_metric
                for address in self._interfaces[interface_id].addresses:
                    entry = entries.get(address)
                    if entry is None:
                        continue
                    out_metric = (
                        entry.metrics.get(MetricKind.IN_LINK)
                        if entry.link_status in (LinkStatus.HEARD, LinkStatus.SYMMETRIC) else None
                    )
                    if out_metric is not None:
                        break
                if out_metric != link.out_metric:
                    link = replace(link, out_metric=out_metric)
            flooding_selected = routing_selected = advertised = False
            for address in self._local_addresses_for_mpr():
                entry = entries.get(address)
                if entry is not None:
                    advertised |= entry.link_status == LinkStatus.SYMMETRIC
                    if entry.mpr is not None:
                        flooding_selected |= entry.mpr[0]
                        routing_selected |= entry.mpr[1]
            link = replace(
                link,
                flooding_mpr_selector=(
                    True if flooding_selected else
                    False if advertised else link.flooding_mpr_selector
                )
            )
            neighbor = replace(
                neighbor,
                originator=originator,
                will_flooding=willingness[0],
                will_routing=willingness[1],
                routing_mpr_selector=(
                    True if routing_selected else
                    False if advertised else neighbor.routing_mpr_selector
                )
            )
        # Enforce §17.2 before NHDP retires associations or accepts new 2-hop data.
        if link.out_metric is None and link.status(now) == LinkStatus.SYMMETRIC:
            link = replace(link, symmetric_until=-inf)
        return link, neighbor

    def _local_addresses_for_mpr(self):
        return frozenset(a for iface in self._interfaces.values() if iface.manet for a in iface.addresses)

    # MPR selection

    def _flooding_graph(self, interface_id: InterfaceId, now: float, links) -> _MPRGraph:
        """RFC 7181 §18.4: one graph per local interface, outgoing costs."""
        candidates, direct = [], {}
        for neighbor, link in links:
            if link.status(now) != LinkStatus.SYMMETRIC or link.out_metric is None:
                continue
            for address in neighbor.addresses:
                _minimum(direct, address, link.out_metric)
            if not neighbor.will_flooding or neighbor.originator is None:
                continue
            edges = {}
            for item in self._two_hop[interface_id]:
                if (
                    item.neighbor_addresses == link.neighbor_addresses
                    and item.expires > now
                    and item.out_metric is not None
                ):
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

    def _routing_graph(self, now: float) -> _MPRGraph:
        """RFC 7181 §18.5 with the documented incoming second-hop correction.

        Barry et al., Formalising OLSR (2020), §5 identifies N2_out_metric in
        that paragraph as a directional error; OONF also uses the incoming cost.
        """
        two_hop = [item for values in self._two_hop.values() for item in values]
        candidates, direct = [], {}
        for neighbor in self._neighbors:
            if not neighbor.symmetric or neighbor.in_metric is None:
                continue
            for address in neighbor.addresses:
                _minimum(direct, address, neighbor.in_metric)
            if not neighbor.will_routing or neighbor.originator is None:
                continue
            edges = {}
            for item in two_hop:
                if (
                    item.neighbor_addresses <= neighbor.addresses
                    and item.expires > now
                    and item.in_metric is not None
                ):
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

    def _refresh_mprs(self, now, neighbor_links):
        for key in set(self._flooding_inputs) - self._links.keys():
            del self._flooding_inputs[key]
            del self._flooding_selection[key]
        links_by_interface = {interface_id: [] for interface_id in self._links}
        for neighbor in self._neighbors:
            for interface_id, link in neighbor_links.get(neighbor.addresses, ()):
                links_by_interface[interface_id].append((neighbor, link))
        for key, links in links_by_interface.items():
            graph = self._flooding_graph(key, now, links)
            if graph != self._flooding_inputs.get(key):
                self._flooding_inputs[key] = graph
                self._flooding_selection[key] = _select_mprs(graph)
        graph = self._routing_graph(now)
        if graph != self._routing_input:
            self._routing_input = graph
            self._routing_selection = _select_mprs(graph)
        flooding = [s for values in self._flooding_selection.values() for s in values]
        self._neighbors = [
            replace(
                n,
                flooding_mpr=any(s <= n.addresses for s in flooding),
                routing_mpr=n.addresses in self._routing_selection
            )
            for n in self._neighbors
        ]

    # Expiration and updates after local state changes

    def _check_time(self, now):
        if not isfinite(now) or now < self._now:
            raise ValueError('NHDP time must be finite and monotonic')

    @property
    def next_expiry(self) -> float | None:
        times = list(self._removed.values()) + list(self._lost.values())
        for links in self._links.values():
            for link in links:
                times.extend((link.symmetric_until, link.heard_until, link.expires))
        times.extend(t.expires for tuples in self._two_hop.values() for t in tuples)
        times.append(self._next_tc_expiry())
        times.extend(self._processed.values())
        times.extend(self._forwarded.values())
        times.extend(t for values in self._received.values() for t in values.values())
        times.append(self._last_nonempty_tc + self.tc_parameters.advertisement_hold_time)
        return min((t for t in times if t is not None and t > self._now), default=None)

    def expire(self, now: float):
        """Apply deadlines in chronological order, even if the caller jumps ahead."""
        self._check_time(now)
        while (deadline := self.next_expiry) is not None and deadline <= now:
            self._now = deadline
            for interface_id, links in self._links.items():
                self._links[interface_id] = [link for link in links if link.expires > deadline]
            self._reconcile_state(deadline)
            self._lost = {addr: end for addr, end in self._lost.items() if end > deadline}
            self._removed = {addr: end for addr, end in self._removed.items() if end > deadline}
        self._now = now
        # Removing a recently owned address can make a destination eligible again.
        self._refresh_routing(now)

    def _reconcile_state(self, now, *, lost_links=(), added_addresses=()):
        """Refresh local and remote state after a change to links or addresses."""
        # Attached prefixes may contain MANET identities; only equality or
        # a remote super-prefix constitutes ownership (RFC 7181 section 12.2).
        self._lost = {
            a: end
            for a, end in self._lost.items()
            if not any(prefix.subnet_of(a) for prefix in self._local_attached)
        }
        for key, links in self._links.items():
            self._links[key] = [
                replace(l, flooding_mpr_selector=False)
                if l.flooding_mpr_selector and l.status(now) != LinkStatus.SYMMETRIC
                else l
                for l in links
            ]
        neighbor_links = self._neighbor_links()
        self._reconcile_neighbors(now, neighbor_links, lost_links=lost_links)
        if added_addresses:
            self._lost = {
                addr: end
                for addr, end in self._lost.items()
                if not _overlap((addr,), added_addresses)
            }
        self._prune_two_hop(now, lost_links=lost_links, added_addresses=added_addresses)
        self._refresh_mprs(now, neighbor_links)

        self._expire_tc(now)
        self._purge_owned_tc(self._owned_addresses(now), local_attached=self._local_attached)
        self._processed = {key: time for key, time in self._processed.items() if time > now}
        self._forwarded = {key: time for key, time in self._forwarded.items() if time > now}
        self._received = {
            key: {signature: time for signature, time in values.items() if time > now}
            for key, values in self._received.items()
            if key in self._links
        }
        self._sync_advertised()
        self._refresh_routing(now, neighbor_links=neighbor_links)

    def _neighbor_links(self):
        # HELLO merges neighbor records whose address sets overlap.
        owners = {address: n.addresses for n in self._neighbors for address in n.addresses}
        links_by_neighbor = {}
        for interface_id, links in self._links.items():
            for link in links:
                addresses = owners.get(next(iter(link.neighbor_addresses), None))
                if addresses is not None and link.neighbor_addresses <= addresses:
                    links_by_neighbor.setdefault(addresses, []).append((interface_id, link))
        return links_by_neighbor

    def _reconcile_neighbors(self, now, neighbor_links, *, lost_links=()):
        """Update neighbor state and lost-address records after a link-set update.

        During HELLO merging, lost_links records (local interface, old source
        addresses, resulting neighbor addresses). A merged Neighbor Tuple starts
        non-symmetric, so its flag alone cannot record a discarded symmetric link.
        """
        lost_neighbors = {addresses for _, _, addresses in lost_links}
        neighbors = []
        for neighbor in self._neighbors:
            links = [link for _, link in neighbor_links.get(neighbor.addresses, ())]
            symmetric_links = [link for link in links if link.status(now) == LinkStatus.SYMMETRIC]
            symmetric = bool(symmetric_links)
            if symmetric:
                for address in neighbor.addresses:
                    self._lost.pop(address, None)
            elif (neighbor.symmetric or neighbor.addresses in lost_neighbors) and self.n_hold_time:
                for address in neighbor.addresses:
                    self._lost[address] = now + self.n_hold_time
            if any(link.heard_until > now for link in links):
                incoming = min((l.in_metric for l in symmetric_links if l.in_metric is not None), default=None)
                outgoing = min((l.out_metric for l in symmetric_links if l.out_metric is not None), default=None)
                known_originator = neighbor.originator is not None
                neighbors.append(
                    replace(
                        neighbor,
                        symmetric=symmetric,
                        in_metric=incoming,
                        out_metric=outgoing,
                        will_flooding=neighbor.will_flooding if known_originator else 0,
                        will_routing=neighbor.will_routing if known_originator else 0,
                        routing_mpr_selector=neighbor.routing_mpr_selector and symmetric and known_originator,
                    )
                )
        self._neighbors = neighbors

    def _prune_two_hop(self, now, *, lost_links=(), added_addresses=()):
        lost_sources = {}
        for interface_id, sources, _ in lost_links:
            lost_sources.setdefault(interface_id, set()).update(sources)
        for interface_id, tuples in self._two_hop.items():
            symmetric_sources = {
                link.neighbor_addresses
                for link in self._links[interface_id]
                if link.status(now) == LinkStatus.SYMMETRIC
            }
            removed_sources = lost_sources.get(interface_id, set())
            self._two_hop[interface_id] = [
                t
                for t in tuples
                if t.expires > now
                and t.neighbor_addresses in symmetric_sources
                and not t.neighbor_addresses & removed_sources
                and not (added_addresses and _overlap((t.address,), added_addresses))
                and not any(prefix.subnet_of(t.address) for prefix in self._local_attached)
            ]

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
        return bool(self._links) and (
            bool(self._advertised)
            or self._now < self._last_nonempty_tc + self.tc_parameters.advertisement_hold_time
        )

    def set_attached_network(self, address, *, metric, hops=1, now):
        address = self._address(address)
        cost = _metric(metric)
        self._check_time(now)
        if not isinstance(hops, int) or not 0 <= hops <= 255:
            raise ValueError('gateway distance must be in 0..255')
        if not is_routable(address) or self.originator == address.network_address and address.prefixlen == address.max_prefixlen:
            raise ValueError('invalid attached network')
        interfaces = self._owned_addresses(now) | {a for n in self._neighbors for a in n.addresses}
        if any(address.subnet_of(local) for local in interfaces):
            raise ValueError('attached network is contained in a known interface address')
        if any(ip_network(n.originator) == address for n in self._neighbors if n.originator is not None):
            raise ValueError('attached network equals a neighbor originator')
        self.expire(now)
        self._local_attached[address] = _TCAddress(address, metric=cost, gateway_hops=hops)
        self._reconcile_state(now)

    def remove_attached_network(self, address, *, now):
        address = self._address(address)
        if address not in self._local_attached:
            raise ValueError('attached network not configured')
        self.expire(now)
        del self._local_attached[address]
        self._reconcile_state(now)

    def prepare_tc(self, *, now: float) -> TCMessage | None:
        """Snapshot one complete TC when a new advertisement is due."""
        self.expire(now)
        if not self.tc_required or now < self._last_tc + self.tc_parameters.min_interval:
            return None
        tlvs = _time_tlvs(self.tc_parameters.hold_time, self.tc_parameters.interval)
        tlvs.append(MessageTLVPacket(type=OLSRMessageTLV.CONTENT_SEQUENCE, flags=0x10, value=self.ansn))
        blocks = []
        for entry in self._advertised:
            address_tlvs = []
            if entry.roles:
                address_tlvs.append(
                    AddressTLVPacket(
                        type=OLSRAddressTLV.NEIGHBOR_ADDRESS_TYPE, flags=0x10,
                        value=NeighborAddressTypeValue(roles=entry.roles),
                    )
                )
            if entry.gateway_hops is not None:
                address_tlvs.append(
                    AddressTLVPacket(type=OLSRAddressTLV.GATEWAY, flags=0x10, value=entry.gateway_hops)
                )
            if entry.metric is not None:
                exponent, mantissa = _metric_fields(entry.metric)
                address_tlvs.append(
                    AddressTLVPacket(
                        type=OLSRAddressTLV.LINK_METRIC, flags=0x90, type_ext=self.metric_type,
                        value=LinkMetricValue(kinds=MetricKind.OUT_NEIGHBOR, exponent=exponent, mantissa=mantissa),
                    )
                )
            blocks.append(_address_block([entry.address], address_tlvs))
        return TCMessage(
            flags=0x0f,
            address_length=len(self.originator.packed) - 1,
            originator=self.originator.packed,
            seq_num=self._message_sequence,
            hop_limit=self.tc_parameters.hop_limit,
            hop_count=0,
            tlv_block=MessageTLVBlock(tlvs=tlvs),
            address_blocks=blocks,
        )

    def record_tc_generated(self, tc: TCMessage, *, now: float):
        """Advance TC generation state after message validation."""
        self._message_sequence = (tc.seq_num + 1) & 0xffff
        self._last_tc = now
        if tc.address_blocks:
            self._last_nonempty_tc = now

    def _read_tc_addresses(self, tc: TCMessage, originator: IPAddress, ansn: int | None) -> list[_TCAddress]:
        roles, metrics, gateways = {}, {}, {}
        for address, kind, extension, value in _address_block_tlvs(tc):
            if kind == OLSRAddressTLV.NEIGHBOR_ADDRESS_TYPE and extension == 0:
                bits = _tlv_byte(value) & 0x03 if isinstance(value, bytes) else value.roles
                roles[address] = roles.get(address, 0) | bits
            elif kind == OLSRAddressTLV.GATEWAY and extension == 0:
                gateways.setdefault(address, []).append(_tlv_byte(value))
            elif kind == OLSRAddressTLV.LINK_METRIC and extension == self.metric_type:
                kinds, metric = _read_metric(value)
                if kinds & MetricKind.OUT_NEIGHBOR:
                    metrics.setdefault(address, []).append(metric)

        entries = []
        originator_network = ip_network(originator)
        for address in dict.fromkeys(chain(roles, gateways)):
            role, costs, hops = roles.get(address, 0), metrics.get(address, ()), gateways.get(address, ())
            if ansn is None or len(costs) > 1 or len(hops) > 1 or (address in roles and hops):
                raise ValueError('inconsistent advertised TC address')
            if (
                (role & 1 and address.prefixlen != address.max_prefixlen)
                or (role & 2 and not is_routable(address))
                or address == originator_network
                or (role and originator in address)
            ):
                raise ValueError('invalid advertised TC address')
            entries.append(_TCAddress(address, role, costs[0] if costs else None, hops[0] if hops else None))
        return entries

    def receive_tc(self, received: TCMessage, *, interface_id, source_address, now: float) -> TCReception:
        """Validate before mutation; process once and independently consider flooding."""
        self._manet_interface(interface_id)
        self._check_time(now)
        source = ip_address(source_address)
        if source.version != self.address_family:
            raise ValueError('source address family differs from instance')
        try:
            originator = self._read_originator(received)
            if originator is None or received.seq_num is None:
                raise ValueError('TC requires originator and sequence number')
            validity, sequence = _read_message_tlvs(received)
            ansn, complete = None, False
            if sequence is not None:
                ansn = sequence.value
                if isinstance(ansn, bytes) and len(ansn) >= 2:
                    ansn = int.from_bytes(ansn[:2], 'big')
                if not isinstance(ansn, int):
                    raise ValueError('invalid TC content sequence number')
                complete = not sequence.type_ext
            entries = self._read_tc_addresses(received, originator, ansn)
        except ValueError:
            return TCReception()
        if (
            _overlaps(ip_network(originator), self._owned_addresses(now), self._local_attached)
            or not isfinite(now + validity)
        ):
            return TCReception()
        self.expire(now)
        links = [
            l
            for l in self._links[interface_id]
            if l.status(now) == LinkStatus.SYMMETRIC
            and any(source in address for address in l.neighbor_addresses)
        ]
        if not links:
            return TCReception()
        signature = (1, originator, received.seq_num)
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
        if (
            received.hop_limit is not None
            and received.hop_limit > 1
            and (received.hop_count is None or received.hop_count < 255)
        ):
            seen = self._received.setdefault(interface_id, {})
            if signature not in seen:
                seen[signature] = now + self.tc_parameters.received_hold_time
                if signature not in self._forwarded and any(l.flooding_mpr_selector for l in links):
                    self._forwarded[signature] = now + self.tc_parameters.forwarded_hold_time
                    fields = (('hop_limit', received.hop_limit - 1),)
                    if received.hop_count is not None:
                        fields += (('hop_count', received.hop_count + 1),)
                    return TCReception(True, processed, tuple(self._links), fields)
        return TCReception(True, processed)

    def _sync_advertised(self):
        addresses = {}
        for neighbor in self._neighbors:
            if (
                not neighbor.symmetric
                or not neighbor.routing_mpr_selector
                or neighbor.originator is None
                or neighbor.out_metric is None
            ):
                continue
            originator = ip_network(neighbor.originator)
            addresses[originator] = _TCAddress(originator, roles=1, metric=neighbor.out_metric)
            for address in neighbor.addresses:
                if is_routable(address):
                    roles = 3 if address == originator else 2
                    addresses[address] = _TCAddress(address, roles=roles, metric=neighbor.out_metric)
        addresses.update(self._local_attached)
        advertised = tuple(sorted(addresses.values(), key=lambda item: (int(item.address.network_address), item.address.prefixlen)))
        if advertised != self._advertised:
            self._advertised = advertised
            self._ansn = (self._ansn + 1) & 0xffff

    # Routing graph and terminal destinations

    def routing_graph_data(self) -> dict:
        """Return a detached JSON-ready node-link snapshot of the routing graph."""
        data = nx.node_link_data(self._graph, edges='edges')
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
        for values in self._two_hop.values():
            for item in values:
                metric = item.out_metric
                if item.expires <= self._now or metric is None or not is_routable(item.address):
                    continue
                neighbor = next(
                    (
                        n
                        for n in self._neighbors
                        if n.symmetric
                        and n.will_routing > 0
                        and item.neighbor_addresses <= n.addresses
                    ),
                    None
                )
                if neighbor is not None and neighbor.originator is not None:
                    yield neighbor.originator, item.address, metric

    def _refresh_routing(self, now, *, neighbor_links=None):
        owned = self._owned_addresses(now)
        local_inputs = (
            frozenset((key, iface.addresses, iface.manet) for key, iface in self._interfaces.items()),
            frozenset(
                (key, l.neighbor_addresses, l.status(now), l.out_metric)
                for key, values in self._links.items()
                for l in values
            ),
            frozenset((n.addresses, n.originator, n.symmetric, n.will_routing) for n in self._neighbors),
            frozenset(
                (t.neighbor_addresses, t.address, t.out_metric)
                for values in self._two_hop.values()
                for t in values
                if t.expires > now
            ),
            owned,
            frozenset(self._local_attached),
        )
        inputs = (local_inputs, self._tc_route_input)
        if inputs == self._route_input:
            return
        if self._route_input is None or local_inputs != self._route_input[0]:
            if neighbor_links is None:
                neighbor_links = self._neighbor_links()
            self._sync_first_hops(now, owned, neighbor_links)
        self._graph.remove_nodes_from(set(nx.isolates(self._graph)) - {self.originator})
        self._route_input = inputs
        self._routing_revision += 1

    def _sync_first_hops(self, now, owned, neighbor_links):
        first_hops, direct = {}, []
        for neighbor in self._neighbors:
            if not neighbor.symmetric:
                continue
            options = []
            for interface_id, link in neighbor_links.get(neighbor.addresses, ()):
                if link.status(now) != LinkStatus.SYMMETRIC or link.out_metric is None:
                    continue
                interface = self._interfaces[interface_id]
                local = min(interface.addresses, key=_address_key).network_address
                remote = min(
                    link.neighbor_addresses,
                    key=lambda address: (
                        address.network_address != neighbor.originator,
                        *_address_key(address),
                    )
                ).network_address
                options.append(Route(ip_network(remote), remote, interface_id, local, link.out_metric, 1))
            if not options:
                continue
            first = min(options, key=route_rank)
            target = neighbor.originator
            if target is not None and not _overlaps(ip_network(target), owned, self._local_attached):
                if target not in first_hops or route_rank(first) < route_rank(first_hops[target]):
                    first_hops[target] = first
            direct.extend(replace(first, destination=address) for address in neighbor.addresses)

        originator = self.originator
        self._graph.remove_edges_from(
            [
                (originator, target)
                for target in self._graph[originator]
                if target not in first_hops
            ]
        )
        for target, route in first_hops.items():
            self._graph.add_edge(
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
            for source, target, data in self._graph.edges(data=True)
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
        entries: list[_TCAddress],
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
                    self._graph.remove_edges_from([edge])
                else:
                    self._graph.add_edge(*edge, metric=item.metric, seq_num=ansn, expires=end)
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
            self._graph.remove_edges_from(
                [
                    (originator, target)
                    for target, data in self._graph.succ.get(originator, {}).items()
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
        self._graph.remove_edges_from(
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
        self._graph.remove_edges_from(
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


def _address_key(address):
    return int(address.network_address), address.prefixlen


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
    required = {
        target: costs
        for target, costs in paths.items()
        if target not in direct or min(costs.values()) < direct[target]
    }
    best = {
        target: {key for key, cost in costs.items() if cost == min(costs.values())}
        for target, costs in required.items()
    }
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
