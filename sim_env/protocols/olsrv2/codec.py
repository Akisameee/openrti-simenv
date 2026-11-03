"""IPv4 multicast control transport over FCS-bearing Ethernet II frames."""
from ipaddress import IPv4Address
from struct import pack, unpack
from zlib import crc32

from scapy.layers.inet import IP, UDP
from scapy.layers.l2 import Ether
from scapy.packet import Raw
from scapy.utils import checksum

from .wire import ManetPacket, encode_packet

CONTROL_IP = '224.0.0.109'
CONTROL_MAC = '01:00:5e:00:00:6d'
CONTROL_PORT = 269


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _validate_mtu(mtu):
    _require(isinstance(mtu, int) and 68 <= mtu <= 65535, 'invalid IPv4 MTU')


def _source_address(value):
    address = IPv4Address(value)
    _require(not (address.is_unspecified or address.is_multicast or address.is_loopback
                  or address.is_reserved or int(address) == 0xffffffff),
             'invalid control source IPv4 address')
    return address


def encode_control(messages, *, source_ip, source_mac, mtu):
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
    size = 1  # RFC 5444 packet header without optional fields.

    def emit():
        data = encode_packet(ManetPacket(messages=pending))
        frame = bytes(Ether(src=source_mac, dst=CONTROL_MAC) /
                      IP(src=source_ip, dst=CONTROL_IP, ttl=1, flags='DF') /
                      UDP(sport=CONTROL_PORT, dport=CONTROL_PORT) / Raw(data))
        frame = frame.ljust(60, b'\0')
        frames.append((frame + pack('<I', crc32(frame)), tuple(pending)))

    for message in messages:
        # Encoding one message also validates it before any frame is returned.
        message_size = len(encode_packet(ManetPacket(messages=[message]))) - 1
        _require(29 + message_size <= mtu, 'control message exceeds IPv4 MTU')
        if pending and 28 + size + message_size > mtu:
            emit()
            pending = []
            size = 1
        pending.append(message)
        size += message_size
    if pending:
        emit()
    return frames


def decode_frame(payload, *, mtu):
    """Validate physical boundaries and return Ether with raw RFC 5444 UDP data.

    Ethernet padding and FCS are removed before Scapy dissection. Callers use
    ``decode_packet(bytes(frame[UDP].payload))`` once at the component boundary
    to validate RFC 5444; this function validates only Ethernet/IP/UDP.
    """
    _validate_mtu(mtu)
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
    _source_address(ip[12:16])
    udp = body[34:14 + length]
    sport, dport, udp_length, udp_checksum = unpack('!4H', udp[:8])
    _require(sport == CONTROL_PORT and dport == CONTROL_PORT, 'unexpected control UDP port')
    _require(udp_length == len(udp), 'invalid UDP length')
    if udp_checksum:
        pseudo = ip[12:20] + pack('!BBH', 0, 17, udp_length)
        _require(checksum(pseudo + udp) == 0, 'invalid UDP checksum')
    # Explicit native layers avoid any process-wide UDP port binding replacing
    # the control payload with an unrelated dissector (e.g. a DNS heuristic).
    frame = Ether(body[:14])
    ip_layer = IP(ip)
    udp_layer = UDP(udp[:8])
    frame.remove_payload()
    ip_layer.remove_payload()
    udp_layer.remove_payload()
    return frame / ip_layer / udp_layer / Raw(udp[8:])
