"""RFC 5444 packet and OLSRv2 control frame encoding and decoding."""
from collections.abc import Iterable
from ipaddress import IPv4Address, IPv6Address
from struct import pack, unpack
from typing import ClassVar
from zlib import crc32

from cachetools import LRUCache
from scapy.layers.inet import IP, UDP
from scapy.layers.l2 import Ether
from scapy.packet import Raw
from scapy.utils import checksum

from .message import (
    CONTROL_IP,
    CONTROL_MAC,
    CONTROL_PORT,
    ManetMessage,
    ManetPacket,
    _ControlMessage,
    _WIRE_ERRORS,
    _body_flags,
    _require,
)

type _ControlCache = LRUCache[bytes, ManetPacket]
_CONTROL_MAC_BYTES = bytes.fromhex(CONTROL_MAC.replace(':', ''))


def _reserved_fields(packet):
    yield packet, 0x0c
    if packet.flags & 4:
        for tlv in packet.tlv_block.tlvs:
            yield tlv, 0xfc
    for message in packet.messages:
        yield from _body_flags(message.tlv_block, message.address_blocks)


def _transmission_packet(packet: ManetPacket) -> ManetPacket:
    if not any(element.flags & ~mask for element, mask in _reserved_fields(packet)):
        return packet
    outgoing = packet.copy()
    for element, mask in _reserved_fields(outgoing):
        element.flags &= mask
    return outgoing


def _validate_mtu(mtu):
    _require(isinstance(mtu, int) and 68 <= mtu <= 65535, 'invalid IPv4 MTU')


def _source_address(value):
    address = IPv4Address(value)
    _require(
        not (
            address.is_unspecified
            or address.is_multicast
            or address.is_loopback
            or address.is_reserved
            or int(address) == 0xffffffff
        ),
        'invalid control source IPv4 address',
    )
    return address


def _read_frame(payload: bytes, mtu: int) -> tuple[IPv4Address, bytes]:
    _require(isinstance(payload, bytes) and len(payload) >= 64, 'truncated control frame')
    body, fcs = payload[:-4], payload[-4:]
    _require(pack('<I', crc32(body)) == fcs, 'invalid Ethernet FCS')
    _require(
        body[:6] == _CONTROL_MAC_BYTES and body[12:14] == b'\x08\x00',
        'unexpected Ethernet destination or type',
    )
    mac = body[6:12]
    _require(not mac[0] & 1 and any(mac), 'invalid control source MAC')
    ip = body[14:34]
    _require(ip[0] == 0x45, 'unsupported IPv4 version or options')
    length = unpack('!H', ip[2:4])[0]
    _require(29 <= length <= mtu, 'invalid IPv4 length')
    _require(len(body) == max(60, 14 + length), 'invalid Ethernet frame boundary')
    _require(checksum(ip) == 0, 'invalid IPv4 checksum')
    _require(unpack('!H', ip[6:8])[0] & 0xbfff == 0, 'fragmented or reserved IPv4 flags')
    _require(
        ip[8] == 1 and ip[9] == 17 and ip[16:20] == IPv4Address(CONTROL_IP).packed,
        'unexpected IPv4 control destination, protocol or TTL',
    )
    source_ip = _source_address(ip[12:16])
    udp = body[34:14 + length]
    sport, dport, udp_length, udp_checksum = unpack('!4H', udp[:8])
    _require(sport == CONTROL_PORT and dport == CONTROL_PORT, 'unexpected control UDP port')
    _require(udp_length == len(udp), 'invalid UDP length')
    if udp_checksum:
        pseudo = ip[12:20] + pack('!BBH', 0, 17, udp_length)
        _require(checksum(pseudo + udp) == 0, 'invalid UDP checksum')
    return source_ip, udp[8:]


class OLSRv2Codec:
    """Encode MANET packets and bind them to control frames."""

    # Receiver-independent decoding is shared by all units in this process.
    _control_caches: ClassVar[dict[tuple[int, int], _ControlCache]] = {}
    _cache_size: ClassVar[int] = 256

    def __init__(self, *, address_family: int = 4, metric_type: int = 0):
        self._address_family = address_family
        self._metric_type = metric_type
        self._control_cache = self._control_caches.setdefault(
            (address_family, metric_type),
            LRUCache(maxsize=self._cache_size),
        )

    @staticmethod
    def update_message(message: ManetMessage, **fields: int | bytes | IPv4Address | IPv6Address) -> ManetMessage:
        """Apply absolute values to existing header fields on a copy."""
        updated = message.copy()
        for name, value in fields.items():
            _require(
                name in ('originator', 'hop_limit', 'hop_count', 'seq_num')
                and message.getfieldval(name) is not None,
                f'cannot update message header field {name}'
            )
            updated.setfieldval(name, value)
        return updated

    @staticmethod
    def encode_packet(packet: ManetPacket) -> bytes:
        """Validate and clear reserved bits for transmission (RFC 8245 section 5)."""
        _require(isinstance(packet, ManetPacket), 'expected ManetPacket')
        packet.validate()
        return bytes(_transmission_packet(packet))

    @staticmethod
    def decode_packet(data: bytes, *, control_profile: tuple[int, int] | None = None) -> ManetPacket:
        """Reject invalid framing; discard malformed bodies and retain valid messages."""
        _require(isinstance(data, bytes) and bool(data), 'empty or non-byte MANET packet')
        try:
            packet = ManetPacket(data, control_profile=control_profile)
            _require(not packet._wire_remainder, 'trailing MANET data')
            packet.remove_payload()
            return packet
        except _WIRE_ERRORS as error:
            raise ValueError(f'invalid MANET packet: {error}') from error

    def encode_control(
        self,
        messages: Iterable[ManetMessage],
        *,
        source_ip: str | IPv4Address,
        source_mac: str,
        mtu: int,
    ) -> list[tuple[bytes, tuple[ManetMessage, ...]]]:
        """Pack messages into control frames and seed the receive cache."""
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
        header_size = ManetPacket().wire_size
        max_packet_size = mtu - 28  # IPv4 without options and UDP headers.
        size = header_size

        def emit():
            packet = _transmission_packet(ManetPacket(messages=pending))
            frame = bytes(packet.to_control_frame(source_mac=source_mac, source_ip=source_ip))
            data = frame[-size:]  # UDP payload before Ethernet padding and FCS.
            padded = frame.ljust(60, b'\0')
            frames.append((padded + pack('<I', crc32(padded)), tuple(pending)))
            if self._control_cache.maxsize and self._control_cache.get(data) is None:
                self._cache_encoded_packet(data, packet)

        for message in messages:
            _require(isinstance(message, ManetMessage), 'invalid message object')
            message.validate()
            message_size = message.wire_size
            _require(header_size + message_size <= max_packet_size, 'control message exceeds IPv4 MTU')
            if pending and size + message_size > max_packet_size:
                emit()
                pending = []
                size = header_size
            pending.append(message)
            size += message_size
        if pending:
            emit()
        return frames

    def _cache_encoded_packet(self, data: bytes, packet: ManetPacket):
        profile = self._address_family, self._metric_type
        address_size = {4: 4, 6: 16}.get(self._address_family)
        if all(
            isinstance(message, _ControlMessage)
            and message.metric_type == self._metric_type
            and message.address_size == address_size
            for message in packet.messages
        ):
            cached = packet.copy()
            for message in cached.messages:
                message.size = message.wire_size
        else:
            cached = self.decode_packet(data, control_profile=profile)
        cached.messages = tuple(cached.messages)
        self._cache_packet(data, cached)

    def _cache_packet(self, data: bytes, packet: ManetPacket):
        for message in packet.messages:
            if isinstance(message, _ControlMessage):
                message._cache_control_values()
        self._control_cache[data] = packet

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

    def decode_control(
        self,
        payload: bytes,
        *,
        mtu: int,
        copy: bool = True,
    ) -> tuple[IPv4Address, tuple[ManetMessage, ...]]:
        """Decode a control frame. Shared messages must be treated as read-only."""
        _validate_mtu(mtu)
        source, data = _read_frame(payload, mtu)
        packet = self._control_cache.get(data)
        if packet is None:
            packet = self.decode_packet(data, control_profile=(self._address_family, self._metric_type))
            packet.messages = tuple(packet.messages)
            if self._control_cache.maxsize:
                self._cache_packet(data, packet)
        if copy:
            return source, tuple(message.copy() for message in packet.messages)
        return source, packet.messages
