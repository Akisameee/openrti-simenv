"""TC message construction and semantic validation (RFC 7181 section 16)."""
from dataclasses import dataclass
from ipaddress import ip_address, ip_network

from .information import IPAddress, NetworkAddress, is_routable, _overlaps
from .wire import (
    AddressBlock, GatewayValue, LinkMetricValue, MetricKind, NeighborAddressTypeValue,
    TCMessage, TLV, TLVBlock, _require, _uint, decode_time_value, encode_time,
)


@dataclass(frozen=True, slots=True)
class TCAddress:
    address: NetworkAddress
    roles: int = 0
    metric: int | None = None
    gateway_hops: int | None = None


@dataclass(frozen=True, slots=True)
class ParsedTC:
    originator: IPAddress
    seq_num: int
    ansn: int | None
    complete: bool
    validity: float
    addresses: tuple[TCAddress, ...]


def read_tc(message, *, address_family, metric_type, owned, local_attached=()):
    """Validate the entire message before returning any topology information."""
    message.validate()
    _uint(metric_type, 8, 'metric type')
    _require(message.message_type == 1 and address_family in (4, 6) and
             message.address_size == (4 if address_family == 4 else 16),
             'invalid TC type or address family')
    _require(message.originator is not None and message.seq_num is not None,
             'TC requires originator and sequence number')
    originator = ip_address(message.originator)
    owned = tuple(owned)
    local_attached = tuple(local_attached)
    _require(not _overlaps(ip_network(originator), owned, local_attached), 'locally owned TC originator')
    times = {}
    sequences = []
    for tlv in message.tlv_block.tlvs:
        extension = tlv.type_ext or 0
        if tlv.type in (0, 1) and extension == 0:
            _require(tlv.type not in times, 'duplicate TC time TLV')
            _require(len(tlv.value) == 1 or message.hop_count is not None,
                     'hop-dependent TC time requires hop count')
            times[tlv.type] = decode_time_value(tlv.value, min(255, (message.hop_count or 0) + 1))
        elif tlv.type == 8 and extension in (0, 1):
            _require(len(tlv.value) >= 2, 'short TC content sequence number')
            sequences.append((int.from_bytes(tlv.value[:2], 'big'), extension == 0))
    _require(1 in times and len(sequences) <= 1, 'missing validity or duplicate content sequence')
    addresses_in_order = {}
    roles, metrics, gateways = {}, {}, {}
    for block in message.address_blocks:
        networks = tuple(ip_network((ip_address(raw), prefix), strict=False)
                         for raw, prefix in zip(block.addresses, block.prefix_lengths))
        addresses_in_order.update(dict.fromkeys(networks))
        for tlv in block.tlv_block.tlvs:
            extension = tlv.type_ext or 0
            for index, raw in tlv.iter_values(block.num_addr):
                network = networks[index]
                if tlv.type == 9 and extension == 0:
                    roles[network] = roles.get(network, 0) | NeighborAddressTypeValue.from_value(raw).roles
                elif tlv.type == 10 and extension == 0:
                    gateways.setdefault(network, []).append(GatewayValue.from_value(raw).hops)
                elif tlv.type == 7 and extension == metric_type:
                    metric = LinkMetricValue.from_value(raw)
                    if metric.kinds & MetricKind.OUT_NEIGHBOR:
                        metrics.setdefault(network, []).append(metric.metric)
    addresses = []
    for network in addresses_in_order:
        if network not in roles and network not in gateways:
            continue
        costs, hops = metrics.get(network, []), gateways.get(network, [])
        role = roles.get(network, 0)
        _require(sequences and len(costs) <= 1 and len(hops) <= 1 and not (network in roles and hops),
                 'inconsistent advertised TC address')
        _require(not (role & 1) or network.prefixlen == network.max_prefixlen,
                 'nonmaximal originator prefix')
        _require(not (role & 2) or is_routable(network), 'nonroutable advertised address')
        _require(network != ip_network(originator) and not (role and originator in network),
                 'TC advertises its originator')
        addresses.append(TCAddress(network, role, costs[0] if costs else None, hops[0] if hops else None))
    ansn, complete = sequences[0] if sequences else (None, False)
    return ParsedTC(originator, message.seq_num, ansn, complete, times[1], tuple(addresses))


def build_tc(*, originator, seq_num, ansn, addresses, validity=15, interval=5,
             hop_limit=255, metric_type=0):
    _uint(ansn, 16, 'ANSN')
    _uint(metric_type, 8, 'metric type')
    blocks = []
    for item in addresses:
        _require(item.address.version == originator.version, 'mixed TC address families')
        _uint(item.roles, 2, 'neighbor address roles')
        _require(item.gateway_hops is None or not item.roles, 'gateway with neighbor roles')
        tlvs = []
        if item.roles:
            tlvs.append(TLV(type=9, value=bytes(NeighborAddressTypeValue(roles=item.roles))))
        if item.gateway_hops is not None:
            tlvs.append(TLV(type=10, value=bytes(GatewayValue(hops=item.gateway_hops))))
        if item.metric is not None:
            tlvs.append(TLV(type=7, type_ext=metric_type, value=bytes(
                LinkMetricValue.from_metric(item.metric, MetricKind.OUT_NEIGHBOR))))
        blocks.append(AddressBlock.from_addresses([item.address.network_address.packed],
                      prefix_lengths=[item.address.prefixlen], tlvs=tlvs))
    message = TCMessage(originator=originator.packed, address_length=len(originator.packed) - 1,
                        seq_num=seq_num, hop_limit=hop_limit, hop_count=0,
                        tlv_block=TLVBlock(tlvs=[TLV(type=1, value=bytes([encode_time(validity)])),
                            TLV(type=0, value=bytes([encode_time(interval)])),
                            TLV(type=8, value=ansn.to_bytes(2, 'big'))]), address_blocks=blocks)
    read_tc(message, address_family=originator.version, metric_type=metric_type, owned=())
    return message
