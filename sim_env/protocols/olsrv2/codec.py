"""RFC 5444 packet and OLSRv2 control frame encoding and decoding."""
from ipaddress import IPv4Address, IPv6Address
from struct import pack
from typing import ClassVar
from zlib import crc32

from cachetools import LRUCache
from scapy.layers.inet import UDP, in4_chksum
from scapy.packet import Raw
from scapy.utils import checksum

from .message import (
    ControlFrame,
    ManetMessage,
    ManetPacket,
    _ControlMessage,
    _WIRE_ERRORS,
    _require,
)

type _ControlCache = LRUCache[bytes, ManetPacket]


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
    def encode_message(message: ManetMessage) -> bytes:
        return bytes(message.for_transmission())

    def decode_message(self, data: bytes) -> ManetMessage:
        return ManetMessage.from_bytes(data, control_profile=(self._address_family, self._metric_type))

    def encode_frame(self, frame: ControlFrame) -> bytes:
        """Serialize one frame, append Ethernet padding and FCS, and seed the cache."""
        original = frame.manet
        packet = original.for_transmission()
        if packet is not original or any(
            value is not None for value in (frame.ip.len, frame.ip.chksum, frame.udp.len, frame.udp.chksum)
        ):
            frame = frame.copy()
            if packet is not original:
                frame.udp.remove_payload()
                frame.udp.add_payload(packet)
            frame.ip.len = frame.ip.chksum = None
            frame.udp.len = frame.udp.chksum = None

        body = bytes(frame)
        data = body[-packet.wire_size:]  # UDP payload before Ethernet padding and FCS.
        if self._control_cache.maxsize and self._control_cache.get(data) is None:
            self._cache_encoded_packet(data, packet)
        body = body.ljust(60, b'\0')
        return body + pack('<I', crc32(body))

    def decode_frame(self, payload: bytes, *, copy: bool = True) -> ControlFrame:
        """Decode the Scapy layers and attach the decoded MANET packet."""
        try:
            frame = ControlFrame(payload, stop_dissection_after=UDP)
            udp = frame.udp
            data = udp[Raw].load
        except _WIRE_ERRORS as error:
            raise ValueError(f'invalid control frame: {error}') from error

        packet = self._control_cache.get(data)
        if packet is None:
            packet = ManetPacket.from_bytes(data, control_profile=(self._address_family, self._metric_type))
            packet.messages = tuple(packet.messages)
            if self._control_cache.maxsize:
                self._cache_packet(data, packet)
        udp.remove_payload()
        udp.add_payload(packet.copy(share_messages=not copy))
        return frame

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
            cached.underlayer = None
            for message in cached.messages:
                message.size = message.wire_size
        else:
            cached = ManetPacket.from_bytes(data, control_profile=profile)
        cached.messages = tuple(cached.messages)
        self._cache_packet(data, cached)

    def _cache_packet(self, data: bytes, packet: ManetPacket):
        for message in packet.messages:
            if isinstance(message, _ControlMessage):
                message._cache_control_values()
        self._control_cache[data] = packet

    @staticmethod
    def validate_frame(frame: ControlFrame) -> None:
        """Check the original wire lengths and checksums of a decoded frame."""
        payload = frame.original
        _require(len(payload) >= 64, 'truncated control frame')
        body, fcs = payload[:-4], payload[-4:]
        _require(pack('<I', crc32(body)) == fcs, 'invalid Ethernet FCS')
        ip, udp = frame.ip, frame.udp
        _require(frame.type == 0x0800 and ip.proto == 17, 'unexpected control frame layers')
        _require(ip.version == 4 and ip.ihl == 5, 'unsupported IPv4 version or options')
        _require(ip.frag == 0 and int(ip.flags) in (0, 2), 'fragmented or reserved IPv4 flags')
        header_size = ip.ihl * 4
        _require(ip.len >= header_size + 8 + 1, 'invalid IPv4 length')
        _require(len(body) == max(60, 14 + ip.len), 'invalid Ethernet frame boundary')
        _require(checksum(ip.original[:header_size]) == 0, 'invalid IPv4 checksum')
        _require(udp.len == ip.len - header_size, 'invalid UDP length')
        if udp.chksum:
            _require(in4_chksum(ip.proto, ip, udp.original) == 0, 'invalid UDP checksum')
