"""NHDP HELLO address associations and OLSRv2 extensions."""
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import batched

from ..common import IPAddress, LinkStatus, LocalIf, MetricKind, NetworkAddress
from .address import AddressBlock
from .packet import ManetMessage
from .tlv import (
    LinkMetricTLV,
    LinkMetricValue,
    LinkStatusTLV,
    LocalIfTLV,
    MessageTLVBlock,
    MPRTLV,
    MPRValue,
    MPRWillingTLV,
    MPRWillingValue,
    OtherNeighborTLV,
    TLV,
)


@dataclass(frozen=True, slots=True)
class HelloAddress:
    local_if: int | None
    link_status: int | None
    neighbor_status: int | None
    metrics: Mapping[MetricKind, int]
    mpr: tuple[bool, bool] | None

    def tlvs(self, metric_type: int) -> list[TLV]:
        tlvs = []
        for tlv_type, value in (
            (LocalIfTLV, self.local_if),
            (LinkStatusTLV, self.link_status),
            (OtherNeighborTLV, self.neighbor_status),
        ):
            if value is not None:
                tlvs.append(tlv_type(value=value))
        if self.mpr is not None:
            flooding, routing = self.mpr
            tlvs.append(
                MPRTLV(value=MPRValue(flooding=int(flooding), routing=int(routing)))
            )
        combined = {}
        for kind, metric in self.metrics.items():
            combined[metric] = combined.get(metric, 0) | kind
        for metric, kinds in sorted(combined.items()):
            tlvs.append(
                LinkMetricTLV(
                    type_ext=metric_type,
                    value=LinkMetricValue.from_metric(metric, kinds),
                )
            )
        return tlvs


class HelloMessage(ManetMessage):
    name = 'NHDP HELLO'
    message_type = 0

    @classmethod
    def from_entries(
        cls,
        *,
        originator: IPAddress,
        validity: float,
        interval: float | None = None,
        willingness: tuple[int, int] | None = None,
        metric_type: int = 0,
        entries: Mapping[NetworkAddress, HelloAddress],
    ) -> 'HelloMessage':
        willing = None
        if willingness is not None:
            flooding, routing = willingness
            willing = MPRWillingTLV(value=MPRWillingValue(flooding=flooding, routing=routing))
        blocks = []
        for group in batched(entries.items(), 255):
            addresses = {
                address: entry.tlvs(metric_type)
                for address, entry in group
            }
            blocks.append(AddressBlock.from_entries(addresses))
        return cls(
            originator=originator,
            tlv_block=MessageTLVBlock.from_times(validity, interval, willing),
            address_blocks=blocks,
        )

    @property
    def willingness(self) -> tuple[int, int] | None:
        tlv = self.tlv_block.get_unique(MPRWillingTLV)
        return tlv.willingness if tlv is not None else None

    def read_addresses(self, metric_type: int) -> dict[NetworkAddress, HelloAddress]:
        if self.hop_limit not in (None, 1) or self.hop_count not in (None, 0):
            raise ValueError('HELLO must not be forwarded')
        allowed = {
            LocalIfTLV: {LocalIf.THIS_IF, LocalIf.OTHER_IF},
            LinkStatusTLV: {LinkStatus.LOST, LinkStatus.SYMMETRIC, LinkStatus.HEARD},
            OtherNeighborTLV: {LinkStatus.LOST, LinkStatus.SYMMETRIC},
        }
        attributes, metrics, mprs = {}, {}, {}
        for block in self.address_blocks:
            # A partial HELLO may omit an address entirely. An explicit address
            # without IN_LINK instead withdraws its previous outgoing metric.
            networks = block.networks
            for address in networks:
                attributes.setdefault(address, {})
            for address, tlv, value in block.iter_tlvs(networks):
                kind = type(tlv)
                if kind in allowed and value in allowed[kind]:
                    values = attributes[address]
                    if values.setdefault(kind, value) != value:
                        raise ValueError('conflicting HELLO address attributes')
                elif isinstance(tlv, LinkMetricTLV) and (tlv.type_ext or 0) == metric_type:
                    metrics.setdefault(address, []).append(value)
                elif isinstance(tlv, MPRTLV):
                    flooding, routing = mprs.get(address, (False, False))
                    mprs[address] = (flooding or bool(value.flooding), routing or bool(value.routing))

        # Status, metric and MPR TLVs can refer to the same address in different blocks.
        for address, mpr in mprs.items():
            if any(mpr) and attributes.get(address, {}).get(LinkStatusTLV) != LinkStatus.SYMMETRIC:
                raise ValueError('MPR requires symmetric link association')

        entries = {}
        for address, values in attributes.items():
            if LocalIfTLV in values and len(values) != 1:
                raise ValueError('invalid remote local address')
            by_kind = {}
            for value in metrics.get(address, ()):
                metric = value.metric
                for kind in MetricKind:
                    if kind & value.kinds and by_kind.setdefault(kind, metric) != metric:
                        raise ValueError('conflicting directional metrics')
            entries[address] = HelloAddress(
                values.get(LocalIfTLV), values.get(LinkStatusTLV),
                values.get(OtherNeighborTLV), by_kind, mprs.get(address),
            )
        return entries
