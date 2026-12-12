"""MTU packetization, wire encoding and shared control frame cache."""
from collections.abc import Iterable, Iterator
from functools import lru_cache
from ipaddress import IPv4Address
import logging
from struct import error as StructError, pack
from zlib import crc32

from scapy.fields import RawVal
from scapy.layers.inet import IP, UDP, in4_chksum
from scapy.utils import checksum

from .config import OLSRv2Config
from .message import ControlFrame, ManetMessage, ManetPacket


logger = logging.getLogger(__name__)


def encode_message(message: ManetMessage) -> bytes:
    return bytes(message)


def decode_message(data: bytes) -> ManetMessage:
    try:
        message = ManetMessage(data)
    except StructError as error:
        raise ValueError('truncated MANET message') from error
    if message.size != len(data):
        raise ValueError('expected exactly one MANET message')
    return message


def _groups(
    messages: Iterable[ManetMessage],
    mtu: int,
) -> Iterator[bytes]:
    capacity = mtu - (20 + 8 + 1)  # IPv4, UDP and MANET headers.
    group = bytearray()
    for message in messages:
        try:
            raw = encode_message(message)
        except (ValueError, StructError) as error:
            logger.error('[olsrv2] DROP encode_control %s', error)
            continue
        if len(raw) > capacity:
            logger.error('[olsrv2] DROP message size=%d exceeds IPv4 MTU %d', len(raw), mtu)
            continue
        if len(group) + len(raw) > capacity:
            yield bytes(group)
            group.clear()
        group.extend(raw)
    if group:
        yield bytes(group)


def encode_frames(
    messages: Iterable[ManetMessage],
    *,
    mtu: int,
    source_ip: IPv4Address,
    source_mac: str,
    config: OLSRv2Config,
) -> Iterator[bytes]:
    """Packetize local messages and forwarded TCs, encoding each message once."""
    for group in _groups(messages, mtu):
        packet = ManetPacket(messages=RawVal(group))
        frame = ControlFrame.from_packet(
            packet,
            source_ip=source_ip,
            source_mac=source_mac,
            destination_mac=config.control_mac,
            destination_ip=config.control_ip,
            control_port=config.control_port,
        )
        try:
            data = encode_frame(frame)
        except (ValueError, StructError) as error:
            logger.error('[olsrv2] DROP encode_control %s', error)
            continue
        yield data


def encode_frame(frame: ControlFrame) -> bytes:
    body = bytes(frame).ljust(60, b'\0')
    return body + pack('<I', crc32(body))


@lru_cache(maxsize=256)
def decode_frame(data: bytes) -> ControlFrame:
    """Return a shared, read-only frame. Copy a message before forwarding."""
    try:
        frame = ControlFrame(data)
    except StructError as error:
        raise ValueError('truncated control frame') from error
    _validate_frame(frame)
    return frame


def _validate_frame(frame: ControlFrame) -> None:
    data = frame.original
    if len(data) < 64:
        raise ValueError('truncated control frame')
    body, fcs = data[:-4], data[-4:]
    if pack('<I', crc32(body)) != fcs:
        raise ValueError('invalid Ethernet FCS')

    ip = frame.payload
    if (
        not isinstance(ip, IP)
        or not isinstance(ip.payload, UDP)
        or not isinstance(ip.payload.payload, ManetPacket)
    ):
        raise ValueError('expected an IPv4/UDP MANET frame')
    udp, packet = ip.payload, ip.payload.payload
    if packet.version != 0 or any(not isinstance(message, ManetMessage) for message in packet.messages):
        raise ValueError('invalid MANET packet')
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
