"""Scapy encoding, decoding, and integrity checks for OLSRv2 control traffic."""
from struct import error as StructError, pack
from typing import ClassVar
from zlib import crc32

from cachetools import LRUCache
from scapy.layers.inet import IP, UDP, in4_chksum
from scapy.utils import checksum

from .message import ControlFrame, ManetMessage, ManetPacket


class OLSRv2Codec:
    _frames_cache: ClassVar[LRUCache[bytes, ControlFrame]] = LRUCache(maxsize=256)

    @staticmethod
    def encode_message(message: ManetMessage) -> bytes:
        return bytes(message)

    @staticmethod
    def decode_message(data: bytes) -> ManetMessage:
        try:
            message = ManetMessage(data)
        except StructError as error:
            raise ValueError('truncated MANET message') from error
        if message.size != len(data):
            raise ValueError('expected exactly one MANET message')
        return message

    @classmethod
    def encode_frame(cls, frame: ControlFrame) -> bytes:
        """Serialize a newly built frame, append Ethernet padding and FCS, and cache it."""
        body = bytes(frame).ljust(60, b'\0')
        data = body + pack('<I', crc32(body))
        cls.decode_frame(data)
        return data

    @classmethod
    def decode_frame(cls, data: bytes) -> ControlFrame:
        """Return the shared decoded frame. Copy any layer before modifying it."""
        cached = cls._frames_cache.get(data)
        if cached is not None:
            return cached

        try:
            frame = ControlFrame(data)
        except StructError as error:
            raise ValueError('truncated control frame') from error
        ip = frame.payload
        if (
            not isinstance(ip, IP)
            or not isinstance(ip.payload, UDP)
            or not isinstance(ip.payload.payload, ManetPacket)
        ):
            raise ValueError('expected an IPv4/UDP MANET frame')

        packet = ip.payload.payload
        if packet.version != 0 or any(not isinstance(message, ManetMessage) for message in packet.messages):
            raise ValueError('invalid MANET packet')

        cls._frames_cache[data] = frame
        return frame

    @staticmethod
    def validate_frame(frame: ControlFrame) -> None:
        """Check wire lengths and checksums on a frame returned by decode_frame."""
        data = frame.original
        if len(data) < 64:
            raise ValueError('truncated control frame')
        body, fcs = data[:-4], data[-4:]
        if pack('<I', crc32(body)) != fcs:
            raise ValueError('invalid Ethernet FCS')

        ip, udp = frame[IP], frame[UDP]
        if ip.version != 4 or ip.ihl != 5:
            raise ValueError('unsupported IPv4 version or options')
        if ip.frag or int(ip.flags) not in (0, 2):
            raise ValueError('fragmented or reserved IPv4 flags')
        if ip.len < 29 or len(body) != max(60, 14 + ip.len):
            raise ValueError('invalid IPv4 length or Ethernet frame boundary')
        if udp.len != ip.len - 20:
            raise ValueError('invalid UDP length')
        if checksum(ip.original[:20]) != 0:
            raise ValueError('invalid IPv4 checksum')
        if udp.chksum and in4_chksum(ip.proto, ip, udp.original) != 0:
            raise ValueError('invalid UDP checksum')
