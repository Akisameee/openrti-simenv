"""Shared types and protocol records for NHDP and OLSRv2."""
from collections.abc import Mapping
from dataclasses import dataclass, fields
from enum import IntEnum
from ipaddress import IPv4Address, IPv6Address, IPv4Network, IPv6Network, collapse_addresses
from math import isfinite

from .message import LocalIf, MetricKind, decode_time, encode_time


type NetworkAddress = IPv4Network | IPv6Network
type IPAddress = IPv4Address | IPv6Address
type InterfaceId = str | int


class LinkStatus(IntEnum):
    LOST = 0
    SYMMETRIC = 1
    HEARD = 2
    PENDING = -1  # Local state only; never advertised in HELLO.


@dataclass(frozen=True, slots=True)
class InterfaceParameters:
    """RFC 6130 section 15 defaults, without optional link-quality filtering."""
    hello_interval: float = 2.0
    hello_min_interval: float = 0.5
    refresh_interval: float = 2.0
    h_hold_time: float = 6.0
    l_hold_time: float = 6.0

    def __post_init__(self):
        if any(not isfinite(getattr(self, field.name)) or getattr(self, field.name) < 0
               for field in fields(self)):
            raise ValueError('NHDP intervals must be finite and nonnegative')
        if not 0 < self.hello_interval <= self.refresh_interval <= self.h_hold_time:
            raise ValueError('require 0 < HELLO_INTERVAL <= REFRESH_INTERVAL <= H_HOLD_TIME')
        if self.hello_min_interval > self.hello_interval:
            raise ValueError('HELLO_MIN_INTERVAL exceeds HELLO_INTERVAL')
        for value in (self.hello_interval, self.h_hold_time):
            if decode_time(encode_time(value)) != value:
                raise ValueError('advertised NHDP times must be representable under RFC 5497')


@dataclass(frozen=True, slots=True)
class LocalInterface:
    addresses: frozenset[NetworkAddress]
    manet: bool
    parameters: InterfaceParameters


@dataclass(frozen=True, slots=True)
class LinkTuple:
    neighbor_addresses: frozenset[NetworkAddress]
    heard_until: float
    symmetric_until: float
    expires: float
    quality: float = 1.0
    pending: bool = False
    lost: bool = False

    def status(self, now: float) -> LinkStatus:
        if self.pending:
            return LinkStatus.PENDING
        if self.lost:
            return LinkStatus.LOST
        if now < self.symmetric_until:
            return LinkStatus.SYMMETRIC
        if now < self.heard_until:
            return LinkStatus.HEARD
        return LinkStatus.LOST


@dataclass(frozen=True, slots=True)
class NeighborTuple:
    addresses: frozenset[NetworkAddress]
    symmetric: bool = False


@dataclass(frozen=True, slots=True)
class TwoHopTuple:
    neighbor_addresses: frozenset[NetworkAddress]
    address: NetworkAddress
    expires: float


@dataclass(frozen=True, slots=True)
class OLSRv2LinkTuple(LinkTuple):
    in_metric: int | None = None
    out_metric: int | None = None
    flooding_mpr_selector: bool = False


@dataclass(frozen=True, slots=True)
class OLSRv2NeighborTuple(NeighborTuple):
    originator: IPAddress | None = None
    in_metric: int | None = None
    out_metric: int | None = None
    will_flooding: int = 0
    will_routing: int = 0
    flooding_mpr: bool = False
    routing_mpr: bool = False
    routing_mpr_selector: bool = False


@dataclass(frozen=True, slots=True)
class OLSRv2TwoHopTuple(TwoHopTuple):
    in_metric: int | None = None
    out_metric: int | None = None


@dataclass(frozen=True, slots=True)
class HelloAddress:
    address: NetworkAddress
    local_if: LocalIf | None
    link_status: LinkStatus | None
    neighbor_status: LinkStatus | None
    metrics: tuple[tuple[MetricKind, int], ...]
    mpr: tuple[bool, bool] | None


@dataclass(frozen=True, slots=True)
class HelloAdvertisement:
    originator: IPAddress
    validity: float
    interval: float | None
    willingness: tuple[int, int]
    metric_type: int
    addresses: tuple[HelloAddress, ...]


@dataclass(frozen=True, slots=True)
class ParsedHello:
    validity: float
    sending: frozenset[NetworkAddress]
    addresses: frozenset[NetworkAddress]
    attributes: Mapping[NetworkAddress, Mapping[int, int]]
    originator: IPAddress | None
    willingness: tuple[int, int] | None
    metrics: Mapping[NetworkAddress, Mapping[MetricKind, int]]
    mprs: Mapping[NetworkAddress, int]
    included: frozenset[NetworkAddress]


@dataclass(frozen=True, slots=True)
class TCAddress:
    address: NetworkAddress
    roles: int = 0
    metric: int | None = None
    gateway_hops: int | None = None


@dataclass(frozen=True, slots=True)
class TCAdvertisement:
    originator: IPAddress
    seq_num: int
    ansn: int
    addresses: tuple[TCAddress, ...]
    validity: float = 15.0
    interval: float = 5.0
    hop_limit: int = 255
    metric_type: int = 0


@dataclass(frozen=True, slots=True)
class ParsedTC:
    originator: IPAddress
    seq_num: int
    ansn: int | None
    complete: bool
    validity: float
    addresses: tuple[TCAddress, ...]
    hop_limit: int | None = None
    hop_count: int | None = None


@dataclass(frozen=True, slots=True)
class TCReception:
    accepted: bool = False
    processed: bool = False
    interfaces: tuple[InterfaceId, ...] = ()


@dataclass(frozen=True, slots=True)
class AdvertisingRouter:
    originator: IPAddress
    seq_num: int
    expires: float


@dataclass(frozen=True, slots=True)
class TopologyTuple:
    originator: IPAddress
    destination: NetworkAddress
    metric: int
    seq_num: int
    expires: float


@dataclass(frozen=True, slots=True)
class AttachedNetworkTuple(TopologyTuple):
    hops: int


@dataclass(frozen=True, slots=True)
class Route:
    destination: NetworkAddress
    next_hop: IPAddress
    interface_id: InterfaceId
    local_address: IPAddress
    metric: int
    hops: int


def route_rank(route):
    return (route.metric, route.hops, int(route.next_hop), int(route.local_address),
            type(route.interface_id).__name__, str(route.interface_id))


def seq_newer(value, reference):
    return 0 < ((value - reference) & 0xffff) < 0x8000


def is_routable(network):
    return not (network.is_multicast or network.is_loopback or network.is_link_local or
                network.is_unspecified)


def _overlaps(network, owned, local_attached=()):
    return (any(network.version == item.version and network.overlaps(item) for item in owned)
            or any(network.version == item.version and item.subnet_of(network)
                   for item in local_attached))


def _fully_owned(network, owned, local_attached=()):
    return (network in local_attached or any(network.subnet_of(item)
            for item in collapse_addresses(item for item in owned if item.version == network.version)))
