"""Shared types, time codes and protocol records for NHDP and OLSRv2."""
from bisect import bisect_left
from dataclasses import dataclass, field
from enum import IntEnum, IntFlag
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network, collapse_addresses
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .topology.neighborhood import LocalInterface


type InterfaceId = str | int
type NetworkAddress = IPv4Network | IPv6Network
type IPAddress = IPv4Address | IPv6Address


class LocalIf(IntEnum):
    THIS_IF = 0
    OTHER_IF = 1


class LinkStatus(IntEnum):
    LOST = 0
    SYMMETRIC = 1
    HEARD = 2


class MetricKind(IntFlag):
    IN_LINK = 8
    OUT_LINK = 4
    IN_NEIGHBOR = 2
    OUT_NEIGHBOR = 1


# RFC 5497 time codes using the OLSRv2 scale of 1/1024 s.
_SECONDS_BY_CODE = tuple(
    (1 + mantissa / 8) * (1 << exponent) / 1024
    for exponent in range(32)
    for mantissa in range(8)
)


def encode_time(seconds: int | float) -> int:
    """Return the smallest time code representing at least this duration."""
    if type(seconds) not in (int, float):
        raise TypeError('time value must be an int or float in seconds')
    if not 0 <= seconds <= _SECONDS_BY_CODE[-1]:
        raise ValueError('time value outside RFC 5497 range')
    return bisect_left(_SECONDS_BY_CODE, seconds)


def decode_time(code: int) -> float:
    if not isinstance(code, int) or not 0 <= code <= 255:
        raise ValueError('time code must fit in one byte')
    return _SECONDS_BY_CODE[code]


def is_time_representable(seconds: int | float) -> bool:
    return type(seconds) in (int, float) and seconds in _SECONDS_BY_CODE


@dataclass(slots=True, eq=False)
class LinkTuple:
    neighbor_addresses: frozenset[NetworkAddress]
    heard_until: float
    symmetric_until: float
    expires: float
    quality: float = 1.0
    pending: bool = False
    lost: bool = False

    def status(self, now: float) -> LinkStatus | None:
        if self.pending:
            return None
        if self.lost:
            return LinkStatus.LOST
        if now < self.symmetric_until:
            return LinkStatus.SYMMETRIC
        if now < self.heard_until:
            return LinkStatus.HEARD
        return LinkStatus.LOST


@dataclass(slots=True, eq=False)
class NeighborTuple:
    addresses: frozenset[NetworkAddress]
    symmetric: bool = False


@dataclass(slots=True, eq=False)
class TwoHopTuple:
    address: NetworkAddress
    expires: float


@dataclass(slots=True, eq=False)
class OLSRv2LinkTuple(LinkTuple):
    interface: 'LocalInterface' = field(kw_only=True, repr=False)
    neighbor: 'OLSRv2NeighborTuple | None' = field(default=None, init=False, repr=False)
    two_hop: dict[NetworkAddress, 'OLSRv2TwoHopTuple'] = field(default_factory=dict, init=False)
    in_metric: int | None = None
    out_metric: int | None = None
    flooding_mpr_selector: bool = False


@dataclass(slots=True, eq=False)
class OLSRv2NeighborTuple(NeighborTuple):
    links: set[OLSRv2LinkTuple] = field(default_factory=set, init=False, repr=False)
    originator: IPAddress | None = None
    in_metric: int | None = None
    out_metric: int | None = None
    will_flooding: int = 0
    will_routing: int = 0
    flooding_mpr: bool = False
    routing_mpr: bool = False
    routing_mpr_selector: bool = False


@dataclass(slots=True, eq=False)
class OLSRv2TwoHopTuple(TwoHopTuple):
    link: OLSRv2LinkTuple = field(kw_only=True, repr=False)
    in_metric: int | None = None
    out_metric: int | None = None

    @property
    def neighbor_addresses(self) -> frozenset[NetworkAddress]:
        return self.link.neighbor_addresses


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

    @property
    def next_hop_rank(self) -> tuple[int, int, str, str]:
        return (
            int(self.next_hop),
            int(self.local_address),
            type(self.interface_id).__name__,
            str(self.interface_id),
        )

    @property
    def rank(self) -> tuple[int, int, int, int, str, str]:
        return self.metric, self.hops, *self.next_hop_rank


def is_routable(network: NetworkAddress) -> bool:
    return not (
        network.is_multicast
        or network.is_loopback
        or network.is_link_local
        or network.is_unspecified
    )


def seq_newer(value, reference):
    return 0 < ((value - reference) & 0xffff) < 0x8000


def _address_key(address):
    return int(address.network_address), address.prefixlen


def _overlaps(network, owned, local_attached=()):
    return (
        any(network.version == item.version and network.overlaps(item) for item in owned)
        or any(
            network.version == item.version and item.subnet_of(network)
            for item in local_attached
        )
    )


def _fully_owned(network, owned, local_attached=()):
    return (
        network in local_attached or any(
            network.subnet_of(item)
            for item in collapse_addresses(item for item in owned if item.version == network.version)
        )
    )
