"""NHDP information tuples and parameters (RFC 6130 sections 5–8)."""
from dataclasses import dataclass, fields
from enum import IntEnum
from ipaddress import IPv4Address, IPv6Address, IPv4Network, IPv6Network
from math import isfinite

from .wire import decode_time, encode_time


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
