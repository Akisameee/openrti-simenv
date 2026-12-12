"""OLSRv2 topology control messages and advertised addresses."""
from collections.abc import Iterable
from dataclasses import dataclass
from ipaddress import ip_network
from itertools import chain

from ..common import IPAddress, MetricKind, NetworkAddress
from .address import AddressBlock
from .packet import ManetMessage
from .tlv import (
    ContentSequenceTLV,
    GatewayTLV,
    LinkMetricTLV,
    LinkMetricValue,
    MessageTLVBlock,
    NeighborAddressTypeTLV,
    NeighborAddressTypeValue,
    TLV,
)


@dataclass(frozen=True, slots=True)
class TCAddress:
    address: NetworkAddress
    roles: int = 0
    metric: int | None = None
    gateway_hops: int | None = None

    def tlvs(self, metric_type: int) -> list[TLV]:
        tlvs = []
        if self.roles:
            tlvs.append(
                NeighborAddressTypeTLV(value=NeighborAddressTypeValue(roles=self.roles))
            )
        if self.gateway_hops is not None:
            tlvs.append(GatewayTLV(value=self.gateway_hops))
        if self.metric is not None:
            tlvs.append(
                LinkMetricTLV(
                    type_ext=metric_type,
                    value=LinkMetricValue.from_metric(self.metric, MetricKind.OUT_NEIGHBOR),
                )
            )
        return tlvs


class TCMessage(ManetMessage):
    name = 'OLSRv2 TC'
    message_type = 1
    _require_hop_count = True

    @classmethod
    def from_entries(
        cls,
        *,
        originator: IPAddress,
        seq_num: int,
        hop_limit: int,
        validity: float,
        interval: float | None = None,
        ansn: int,
        complete: bool = True,
        metric_type: int = 0,
        entries: Iterable[TCAddress],
    ) -> 'TCMessage':
        sequence = ContentSequenceTLV(value=ansn, type_ext=None if complete else 1)
        return cls(
            originator=originator,
            seq_num=seq_num,
            hop_limit=hop_limit,
            hop_count=0,
            tlv_block=MessageTLVBlock.from_times(validity, interval, sequence),
            address_blocks=[
                AddressBlock.from_entries({entry.address: entry.tlvs(metric_type)})
                for entry in entries
            ],
        )

    @property
    def ansn(self) -> int | None:
        sequence = self.tlv_block.get_unique(ContentSequenceTLV)
        return sequence.ansn if sequence is not None else None

    @property
    def complete(self) -> bool:
        sequence = self.tlv_block.get_unique(ContentSequenceTLV)
        return sequence is not None and sequence.complete

    @property
    def can_forward(self) -> bool:
        return (
            self.hop_limit is not None
            and self.hop_limit > 1
            and (self.hop_count is None or self.hop_count < 255)
        )

    def forwarded(self) -> 'TCMessage':
        if not self.can_forward:
            raise ValueError('TC cannot be forwarded')
        message = self.copy()
        message.hop_limit -= 1
        if message.hop_count is not None:
            message.hop_count += 1
        return message

    def read_addresses(self, metric_type: int) -> list[TCAddress]:
        originator = self.originator
        if originator is None or self.seq_num is None:
            raise ValueError('TC requires originator and sequence number')
        ansn = self.ansn
        roles, metrics, gateways = {}, {}, {}
        for address, tlv, value in self.iter_address_tlvs():
            if isinstance(tlv, NeighborAddressTypeTLV):
                roles[address] = roles.get(address, 0) | value.roles
            elif isinstance(tlv, GatewayTLV):
                gateways.setdefault(address, []).append(value)
            elif (
                isinstance(tlv, LinkMetricTLV)
                and (tlv.type_ext or 0) == metric_type
                and value.kinds & MetricKind.OUT_NEIGHBOR
            ):
                metrics.setdefault(address, []).append(value.metric)

        entries = []
        originator_network = ip_network(originator)
        for address in dict.fromkeys(chain(roles, gateways)):
            role, costs, hops = roles.get(address, 0), metrics.get(address, ()), gateways.get(address, ())
            if ansn is None or len(costs) > 1 or len(hops) > 1 or (address in roles and hops):
                raise ValueError('inconsistent advertised TC address')
            if (
                (role & 1 and address.prefixlen != address.max_prefixlen)
                or address == originator_network
                or (role and originator in address)
            ):
                raise ValueError('invalid advertised TC address')
            entries.append(TCAddress(address, role, costs[0] if costs else None, hops[0] if hops else None))
        return entries
