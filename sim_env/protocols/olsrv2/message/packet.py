"""MANET messages, packets and Ethernet control frames."""
from collections.abc import Iterator
from ipaddress import IPv4Address
from socket import IPPROTO_UDP
from struct import pack
from typing import ClassVar

from scapy.data import ETH_P_IP
from scapy.fields import BitField, ByteField, ConditionalField, PacketField, PacketListField, ShortField
from scapy.layers.inet import IP, UDP
from scapy.layers.l2 import Ether
from scapy.packet import Packet, Raw

from ..common import NetworkAddress
from .address import AddressBlock, OriginatorField
from .tlv import MessageTLVBlock, TLV, TLVBlock


class ManetMessage(Packet):
    """Shared RFC 5444 header and body used by each message type."""
    _variants: ClassVar[dict[int, type['ManetMessage']]] = {}
    _require_hop_count: ClassVar[bool] = False
    fields_desc = [
        ByteField('message_type', 0),
        BitField('flags', 0, 4),
        BitField('address_length', 3, 4),
        ShortField('size', None),
        ConditionalField(
            OriginatorField('originator', None, length_from=lambda p: p.address_size),
            lambda p: p.flags & 0x08,
        ),
        ConditionalField(ByteField('hop_limit', 0), lambda p: p.flags & 0x04),
        ConditionalField(ByteField('hop_count', 0), lambda p: p.flags & 0x02),
        ConditionalField(ShortField('seq_num', 0), lambda p: p.flags & 0x01),
        PacketField('tlv_block', MessageTLVBlock(), MessageTLVBlock),
        PacketListField('address_blocks', [], AddressBlock, max_count=0xffff // 4),
    ]

    def __init__(self, _pkt: bytes = b'', **fields) -> None:
        if not _pkt and 'flags' not in fields:
            fields['flags'] = sum(
                flag
                for name, flag in (('originator', 8), ('hop_limit', 4), ('hop_count', 2), ('seq_num', 1))
                if fields.get(name) is not None
            )
        super().__init__(_pkt, **fields)
        if not _pkt and fields.get('originator') is not None:
            size = len(self.getfieldval('originator'))
            if 'address_length' not in fields:
                self.address_length = size - 1
            if not 1 <= size <= 16 or self.address_size != size:
                raise ValueError('originator size differs from message address size')

    @classmethod
    def register_variant(cls) -> None:
        cls._variants[cls.message_type.default] = cls

    @classmethod
    def dispatch_hook(cls, _pkt: bytes = b'', **kwargs) -> type['ManetMessage']:
        return cls._variants.get(_pkt[0], cls) if _pkt else cls

    @property
    def address_size(self) -> int:
        return self.address_length + 1

    @property
    def address_family(self) -> int:
        if self.address_size == 4:
            return 4
        if self.address_size == 16:
            return 6
        raise ValueError('unsupported IP address size')

    @property
    def validity(self) -> float:
        return self.tlv_block.times_at(self.hop_count, require_hop_count=self._require_hop_count)[0]

    @property
    def interval(self) -> float | None:
        return self.tlv_block.times_at(self.hop_count, require_hop_count=self._require_hop_count)[1]

    def iter_address_tlvs(self) -> Iterator[tuple[NetworkAddress, TLV, int | Packet | bytes]]:
        for block in self.address_blocks:
            yield from block.iter_tlvs()

    def do_dissect(self, data: bytes) -> bytes:
        # Keep the following messages outside the bounds of the nested fields.
        size = int.from_bytes(data[2:4], 'big')
        if not 6 <= size <= len(data):
            raise ValueError('invalid MANET message size')
        remainder = super().do_dissect(data[:size])
        if (
            remainder
            or not self.tlv_block.original
            or any(isinstance(block, Raw) for block in self.address_blocks)
        ):
            raise ValueError('invalid MANET message body')
        return data[size:]

    def extract_padding(self, data: bytes) -> tuple[bytes, bytes]:
        return b'', data

    def post_build(self, data: bytes, payload: bytes) -> bytes:
        if self.size is None:
            data = data[:2] + pack('!H', len(data)) + data[4:]
        return data + payload


class ManetPacket(Packet):
    fields_desc = [
        BitField('version', 0, 4),
        BitField('flags', 0, 4),
        ConditionalField(ShortField('seq_num', 0), lambda p: p.flags & 0x08),
        ConditionalField(PacketField('tlv_block', TLVBlock(), TLVBlock), lambda p: p.flags & 0x04),
        PacketListField('messages', [], ManetMessage, max_count=0xffff // 6),
    ]


class _ControlUDP(UDP):
    match_subclass = True

    def guess_payload_class(self, payload: bytes) -> type[Packet]:
        # The receiving interface checks the team's ports after frame decoding.
        return ManetPacket


class _ControlIP(IP):
    match_subclass = True

    def guess_payload_class(self, payload: bytes) -> type[Packet]:
        return _ControlUDP if self.proto == IPPROTO_UDP and not self.frag else Raw


class ControlFrame(Ether):
    """Ethernet / IPv4 / UDP / ManetPacket."""

    def guess_payload_class(self, payload: bytes) -> type[Packet]:
        return _ControlIP if self.type == ETH_P_IP else Raw

    @classmethod
    def from_packet(
        cls,
        packet: ManetPacket,
        *,
        source_mac: str,
        source_ip: str | IPv4Address,
        destination_mac: str,
        destination_ip: IPv4Address,
        control_port: int,
    ) -> 'ControlFrame':
        return (
            cls(src=source_mac, dst=destination_mac, type=ETH_P_IP) /
            IP(src=str(source_ip), dst=str(destination_ip), ttl=1, flags='DF') /
            UDP(sport=control_port, dport=control_port) /
            packet
        )
