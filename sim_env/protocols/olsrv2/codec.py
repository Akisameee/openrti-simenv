"""RFC 5444 packet and OLSRv2 control frame encoding and decoding."""
from collections.abc import Iterable
from ipaddress import IPv4Address, ip_address, ip_network
from struct import pack, unpack
from zlib import crc32

from scapy.layers.inet import IP, UDP
from scapy.layers.l2 import Ether
from scapy.packet import Raw
from scapy.utils import checksum

from .common import HelloAdvertisement, LinkStatus, ParsedHello, ParsedTC, TCAddress, TCAdvertisement, is_routable
from .message import (
    AddressBlock, AddressTLV, GatewayValue, HelloMessage, LinkMetricValue, ManetMessage,
    LocalIf, ManetPacket, MessageTLV, MetricKind, MPRValue, MPRWillingValue, NeighborAddressTypeValue,
    OLSRAddressTLV, OLSRMessageTLV, TCMessage, TLV, TLVBlock, _WIRE_ERRORS, _require, _uint,
    decode_time_value, encode_time,
)

CONTROL_IP = '224.0.0.109'
CONTROL_MAC = '01:00:5e:00:00:6d'
CONTROL_PORT = 269


def _reserved_fields(packet):
    yield packet, 0x0c
    if packet.flags & 4:
        for tlv in packet.tlv_block.tlvs:
            yield tlv, 0xfc
    for message in packet.messages:
        for tlv in message.tlv_block.tlvs:
            yield tlv, 0xfc
        for addresses in message.address_blocks:
            yield addresses, 0xf8
            for tlv in addresses.tlv_block.tlvs:
                yield tlv, 0xfc


def _validate_mtu(mtu):
    _require(isinstance(mtu, int) and 68 <= mtu <= 65535, 'invalid IPv4 MTU')


def _source_address(value):
    address = IPv4Address(value)
    _require(not (address.is_unspecified or address.is_multicast or address.is_loopback
                  or address.is_reserved or int(address) == 0xffffffff),
             'invalid control source IPv4 address')
    return address


def _read_frame(payload: bytes, mtu: int) -> tuple[IPv4Address, bytes]:
    _require(isinstance(payload, bytes) and len(payload) >= 64, 'truncated control frame')
    body, fcs = payload[:-4], payload[-4:]
    _require(pack('<I', crc32(body)) == fcs, 'invalid Ethernet FCS')
    _require(body[:6] == bytes.fromhex('01005e00006d') and body[12:14] == b'\x08\x00',
             'unexpected Ethernet destination or type')
    mac = body[6:12]
    _require(not mac[0] & 1 and any(mac), 'invalid control source MAC')
    ip = body[14:34]
    _require(ip[0] == 0x45, 'unsupported IPv4 version or options')
    length = unpack('!H', ip[2:4])[0]
    _require(29 <= length <= mtu, 'invalid IPv4 length')
    _require(len(body) == max(60, 14 + length), 'invalid Ethernet frame boundary')
    _require(checksum(ip) == 0, 'invalid IPv4 checksum')
    _require(unpack('!H', ip[6:8])[0] & 0xbfff == 0, 'fragmented or reserved IPv4 flags')
    _require(ip[8] == 1 and ip[9] == 17 and ip[16:20] == IPv4Address(CONTROL_IP).packed,
             'unexpected IPv4 control destination, protocol or TTL')
    source_ip = _source_address(ip[12:16])
    udp = body[34:14 + length]
    sport, dport, udp_length, udp_checksum = unpack('!4H', udp[:8])
    _require(sport == CONTROL_PORT and dport == CONTROL_PORT, 'unexpected control UDP port')
    _require(udp_length == len(udp), 'invalid UDP length')
    if udp_checksum:
        pseudo = ip[12:20] + pack('!BBH', 0, 17, udp_length)
        _require(checksum(pseudo + udp) == 0, 'invalid UDP checksum')
    return source_ip, udp[8:]


def _time_tlvs(validity, interval):
    tlvs = [TLV(type=MessageTLV.VALIDITY_TIME, value=bytes([encode_time(validity)]))]
    if interval is not None:
        tlvs.append(TLV(type=MessageTLV.INTERVAL_TIME, value=bytes([encode_time(interval)])))
    return tlvs


def _read_control_tlvs(message, address_family, message_type, extra_type, extra_extensions=(0,)):
    _require(message.message_type == message_type and address_family in (4, 6)
             and message.address_size == (4 if address_family == 4 else 16), 'invalid control message type or address family')
    times = {}
    extra = None
    hop_count = 255 if message.hop_count is None else min(255, message.hop_count + 1)
    for tlv in message.tlv_block.tlvs:
        extension = tlv.type_ext or 0
        if tlv.type in (MessageTLV.VALIDITY_TIME, MessageTLV.INTERVAL_TIME) and extension == 0:
            _require(tlv.type not in times, 'duplicate control message time TLV')
            if message_type == 1 and message.hop_count is None:
                _require(len(tlv.value) == 1, 'hop-dependent TC time requires hop count')
            times[tlv.type] = decode_time_value(tlv.value, hop_count)
        elif tlv.type == extra_type and extension in extra_extensions:
            _require(extra is None, 'duplicate control message TLV')
            extra = tlv
    _require(MessageTLV.VALIDITY_TIME in times, 'missing validity time')
    return times[MessageTLV.VALIDITY_TIME], extra


def _block_networks(block):
    return tuple(ip_network((ip_address(raw), prefix), strict=False)
                 for raw, prefix in zip(block.addresses, block.prefix_lengths))


def _validate_tc_address(network, roles, originator):
    _require(not roles & 1 or network.prefixlen == network.max_prefixlen, 'nonmaximal originator prefix')
    _require(not roles & 2 or is_routable(network), 'nonroutable advertised address')
    _require(network != ip_network(originator) and not (roles and originator in network),
             'TC advertises its originator')


class OLSRv2Codec:
    """Encode MANET packets and bind them to control frames."""

    def build_hello(self, advertisement: HelloAdvertisement) -> HelloMessage:
        flooding, routing = advertisement.willingness
        message_tlvs = _time_tlvs(advertisement.validity, advertisement.interval)
        message_tlvs.append(TLV(type=OLSRMessageTLV.MPR_WILLING,
                                value=bytes(MPRWillingValue(flooding=flooding, routing=routing))))

        blocks = []
        addresses = advertisement.addresses
        # RFC 5444 allows up to 255 addresses per block.
        for offset in range(0, len(addresses), 255):
            group = addresses[offset:offset + 255]
            status_tlvs, olsr_tlvs = [], []
            for index, entry in enumerate(group):
                for kind, value in ((AddressTLV.LOCAL_IF, entry.local_if),
                                    (AddressTLV.LINK_STATUS, entry.link_status),
                                    (AddressTLV.OTHER_NEIGHB, entry.neighbor_status)):
                    if value is not None:
                        status_tlvs.append(TLV(type=kind, index_start=index, value=bytes([value])))
                if entry.mpr is not None:
                    flooding, routing = entry.mpr
                    olsr_tlvs.append(TLV(type=OLSRAddressTLV.MPR, index_start=index,
                                         value=bytes(MPRValue(flooding=int(flooding), routing=int(routing)))))
                # RFC 7181 §13.3.2 allows equal metrics to share a TLV.
                combined = {}
                for kind, value in entry.metrics:
                    combined[value] = combined.get(value, 0) | kind
                for value, kinds in sorted(combined.items()):
                    olsr_tlvs.append(TLV(type=OLSRAddressTLV.LINK_METRIC, type_ext=advertisement.metric_type,
                                         index_start=index, value=bytes(LinkMetricValue.from_metric(value, kinds))))
            blocks.append(AddressBlock.from_addresses(
                [entry.address.network_address.packed for entry in group],
                prefix_lengths=[entry.address.prefixlen for entry in group],
                tlvs=status_tlvs + olsr_tlvs,
            ))

        originator = advertisement.originator.packed
        return HelloMessage(originator=originator, address_length=len(originator) - 1,
                            tlv_block=TLVBlock(tlvs=message_tlvs), address_blocks=blocks)

    def read_hello(self, message: ManetMessage, *, address_family: int, metric_type: int) -> ParsedHello:
        """Interpret HELLO fields after RFC 5444 packet decoding."""
        _require(message.hop_limit in (None, 1) and message.hop_count in (None, 0), 'HELLO must not be forwarded')
        validity, willingness = _read_control_tlvs(message, address_family, 0, OLSRMessageTLV.MPR_WILLING)
        willingness_value = None
        if willingness is not None:
            value = MPRWillingValue.from_value(willingness.value)
            willingness_value = (value.flooding, value.routing)

        allowed = {AddressTLV.LOCAL_IF: {0, 1}, AddressTLV.LINK_STATUS: {0, 1, 2},
                   AddressTLV.OTHER_NEIGHB: {0, 1}}
        attributes, included, extensions = {}, set(), []
        for block in message.address_blocks:
            addresses = _block_networks(block)
            included.update(addresses)
            for tlv in block.tlv_block.tlvs:
                extension = tlv.type_ext or 0
                if tlv.type in allowed and extension == 0:
                    for index, raw in tlv.iter_values(len(addresses)):
                        # RFC 7188 truncates or zero-extends values and ignores unknown codes.
                        value = raw[0] if raw else 0
                        if value in allowed[tlv.type]:
                            values = attributes.setdefault(addresses[index], {})
                            _require(values.setdefault(tlv.type, value) == value, 'conflicting HELLO address attributes')
                elif ((tlv.type == OLSRAddressTLV.LINK_METRIC and extension == metric_type)
                      or (tlv.type == OLSRAddressTLV.MPR and extension == 0)):
                    extensions.append((addresses, tlv))

        local = {address: values for address, values in attributes.items() if AddressTLV.LOCAL_IF in values}
        _require(all(len(values) == 1 for values in local.values()), 'invalid remote local address')
        sending = frozenset(address for address, values in local.items() if values[AddressTLV.LOCAL_IF] == LocalIf.THIS_IF)

        # A status TLV can be in a different block from its metric or MPR TLV.
        metrics, mprs = {}, {}
        for addresses, tlv in extensions:
            for index, raw in tlv.iter_values(len(addresses)):
                address = addresses[index]
                if tlv.type == OLSRAddressTLV.LINK_METRIC:
                    if address not in attributes:
                        continue
                    value = LinkMetricValue.from_value(raw)
                    by_kind = metrics.setdefault(address, {})
                    metric = value.metric
                    for kind in MetricKind:
                        if value.kinds & kind:
                            _require(by_kind.setdefault(kind, metric) == metric, 'conflicting directional metrics')
                else:
                    value = MPRValue.from_value(raw)
                    flags = int(value.flooding) | (int(value.routing) << 1)
                    _require(not flags or attributes.get(address, {}).get(AddressTLV.LINK_STATUS) == LinkStatus.SYMMETRIC,
                             'MPR requires symmetric link association')
                    mprs[address] = mprs.get(address, 0) | flags

        return ParsedHello(
            validity=validity, sending=sending, addresses=frozenset(local),
            attributes=attributes, originator=ip_address(message.originator) if message.originator is not None else None,
            willingness=willingness_value, metrics=metrics, mprs=mprs,
            included=frozenset(included),
        )

    def build_tc(self, advertisement: TCAdvertisement) -> TCMessage:
        """Build a TC from the topology's selected advertisement entries."""
        originator = advertisement.originator
        ansn, metric_type = advertisement.ansn, advertisement.metric_type
        _uint(ansn, 16, 'ANSN')
        _uint(advertisement.seq_num, 16, 'TC message sequence number')
        blocks = []
        for item in advertisement.addresses:
            _require(item.gateway_hops is None or not item.roles, 'gateway with neighbor roles')
            if item.roles or item.gateway_hops is not None:
                _validate_tc_address(item.address, item.roles, originator)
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
        tlvs = _time_tlvs(advertisement.validity, advertisement.interval)
        tlvs.append(TLV(type=8, value=ansn.to_bytes(2, 'big')))
        return TCMessage(originator=originator.packed, address_length=len(originator.packed) - 1,
                         seq_num=advertisement.seq_num, hop_limit=advertisement.hop_limit, hop_count=0,
                         tlv_block=TLVBlock(tlvs=tlvs), address_blocks=blocks)

    @staticmethod
    def read_tc(message: ManetMessage, *, address_family: int, metric_type: int) -> ParsedTC:
        """Interpret TC fields after RFC 5444 packet decoding."""
        validity, sequence = _read_control_tlvs(message, address_family, 1, 8, (0, 1))
        _require(message.originator is not None and message.seq_num is not None,
                 'TC requires originator and sequence number')
        originator = ip_address(message.originator)
        ansn, complete = None, False
        if sequence is not None:
            _require(len(sequence.value) >= 2, 'short TC content sequence number')
            ansn = int.from_bytes(sequence.value[:2], 'big')
            complete = (sequence.type_ext or 0) == 0
        addresses_in_order = {}
        roles, metrics, gateways = {}, {}, {}
        for block in message.address_blocks:
            networks = _block_networks(block)
            addresses_in_order.update(dict.fromkeys(networks))
            for tlv in block.tlv_block.tlvs:
                extension = tlv.type_ext or 0
                if (tlv.type, extension) not in ((9, 0), (10, 0), (7, metric_type)):
                    continue
                for index, raw in tlv.iter_values(block.num_addr):
                    network = networks[index]
                    if tlv.type == 9:
                        roles[network] = roles.get(network, 0) | NeighborAddressTypeValue.from_value(raw).roles
                    elif tlv.type == 10:
                        gateways.setdefault(network, []).append(GatewayValue.from_value(raw).hops)
                    else:
                        metric = LinkMetricValue.from_value(raw)
                        if metric.kinds & MetricKind.OUT_NEIGHBOR:
                            metrics.setdefault(network, []).append(metric.metric)
        addresses = []
        for network in addresses_in_order:
            if network not in roles and network not in gateways:
                continue
            costs, hops = metrics.get(network, []), gateways.get(network, [])
            role = roles.get(network, 0)
            _require(ansn is not None and len(costs) <= 1 and len(hops) <= 1 and not (network in roles and hops),
                     'inconsistent advertised TC address')
            _validate_tc_address(network, role, originator)
            addresses.append(TCAddress(network, role, costs[0] if costs else None, hops[0] if hops else None))
        return ParsedTC(originator, message.seq_num, ansn, complete, validity, tuple(addresses),
                        hop_limit=message.hop_limit, hop_count=message.hop_count)

    @staticmethod
    def forward_tc(message: ManetMessage) -> ManetMessage:
        """Copy a TC selected for forwarding, including its unknown extensions."""
        forwarded = message.copy()
        forwarded.hop_limit -= 1
        if forwarded.hop_count is not None:
            forwarded.hop_count += 1
        return forwarded

    @staticmethod
    def encode_packet(packet: ManetPacket) -> bytes:
        """Validate and clear reserved bits for transmission (RFC 8245 section 5)."""
        _require(isinstance(packet, ManetPacket), 'expected ManetPacket')
        packet.validate()
        if not any(element.flags & ~mask for element, mask in _reserved_fields(packet)):
            return bytes(packet)
        outgoing = packet.copy()
        for element, mask in _reserved_fields(outgoing):
            element.flags &= mask
        return bytes(outgoing)

    @staticmethod
    def decode_packet(data: bytes) -> ManetPacket:
        """Reject invalid framing; discard malformed bodies and retain valid messages."""
        _require(isinstance(data, bytes) and bool(data), 'empty or non-byte MANET packet')
        try:
            packet = ManetPacket(data)
            _require(not packet._wire_remainder, 'trailing MANET data')
            packet.remove_payload()
            return packet
        except _WIRE_ERRORS as error:
            raise ValueError(f'invalid MANET packet: {error}') from error

    def encode_control(
        self, messages: Iterable[ManetMessage], *, source_ip: str | IPv4Address, source_mac: str, mtu: int,
    ) -> list[tuple[bytes, tuple[ManetMessage, ...]]]:
        """Return (frame bytes, contained message tuple) pairs, grouped by MTU.

        Each tuple retains the exact input message objects so the sender can account
        for accepted messages without parsing its own serialized frames.
        """
        _validate_mtu(mtu)
        source_ip = str(_source_address(source_ip))
        try:
            mac = bytes.fromhex(source_mac.replace(':', ''))
        except (ValueError, AttributeError) as error:
            raise ValueError('invalid source MAC') from error
        _require(len(mac) == 6 and not mac[0] & 1 and any(mac), 'invalid source MAC')
        source_mac = ':'.join(f'{octet:02x}' for octet in mac)
        frames = []
        pending = []
        header = b'\x00'  # RFC 5444 packet without optional fields.
        size = len(header)

        def emit():
            data = header + b''.join(encoded for encoded, _ in pending)
            frame = bytes(Ether(src=source_mac, dst=CONTROL_MAC) /
                          IP(src=source_ip, dst=CONTROL_IP, ttl=1, flags='DF') /
                          UDP(sport=CONTROL_PORT, dport=CONTROL_PORT) / Raw(data))
            frame = frame.ljust(60, b'\0')
            frames.append((frame + pack('<I', crc32(frame)), tuple(message for _, message in pending)))

        for message in messages:
            # Size and pack the same validated message bytes.
            encoded = self.encode_packet(ManetPacket(messages=[message]))[len(header):]
            message_size = len(encoded)
            _require(29 + message_size <= mtu, 'control message exceeds IPv4 MTU')
            if pending and 28 + size + message_size > mtu:
                emit()
                pending = []
                size = len(header)
            pending.append((encoded, message))
            size += message_size
        if pending:
            emit()
        return frames

    @staticmethod
    def decode_frame(payload: bytes, *, mtu: int) -> Ether:
        """Validate Ethernet/IP/UDP and return the frame with a raw UDP payload."""
        _validate_mtu(mtu)
        _, data = _read_frame(payload, mtu)
        # Explicit native layers avoid any process-wide UDP port binding replacing
        # the control payload with an unrelated dissector (e.g. a DNS heuristic).
        frame = Ether(payload[:14])
        ip_layer = IP(payload[14:34])
        udp_layer = UDP(payload[34:42])
        frame.remove_payload()
        ip_layer.remove_payload()
        udp_layer.remove_payload()
        return frame / ip_layer / udp_layer / Raw(data)

    def decode_control(self, payload: bytes, *, mtu: int) -> tuple[IPv4Address, tuple[ManetMessage, ...]]:
        """Return the sender IP and decoded MANET messages from one control frame."""
        _validate_mtu(mtu)
        source, data = _read_frame(payload, mtu)
        return source, tuple(self.decode_packet(data).messages)
