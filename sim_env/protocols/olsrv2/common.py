"""Shared types and protocol records for NHDP and OLSRv2."""
from dataclasses import dataclass
from ipaddress import collapse_addresses

from .config import InterfaceParameters
from .message import IPAddress, LinkStatus, NetworkAddress


type InterfaceId = str | int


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


def is_routable(network: NetworkAddress) -> bool:
    return not (
        network.is_multicast
        or network.is_loopback
        or network.is_link_local
        or network.is_unspecified
    )


def route_rank(route):
    return (
        route.metric,
        route.hops,
        int(route.next_hop),
        int(route.local_address),
        type(route.interface_id).__name__,
        str(route.interface_id)
    )


def seq_newer(value, reference):
    return 0 < ((value - reference) & 0xffff) < 0x8000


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
