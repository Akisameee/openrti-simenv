"""RFC 5444 packet and OLSRv2 control message formats."""
from bisect import bisect_left
from collections.abc import Iterator
from enum import IntEnum, IntFlag
from ipaddress import IPv4Address, IPv4Network, IPv6Network, ip_address, ip_network
from struct import pack
from typing import ClassVar

from scapy.fields import (
    BitField,
    ByteField,
    ConditionalField,
    Field,
    FieldLenField,
    FieldListField,
    MultipleTypeField,
    PacketField,
    PacketLenField,
    PacketListField,
    ShortField,
    StrLenField,
)
from scapy.layers.inet import IP, UDP
from scapy.layers.l2 import Ether
from scapy.packet import Packet, Raw, bind_layers


class TimeCodeField(Field[float, int]):
    """One RFC 5497 time code using the OLSRv2 scale of 1/1024 s."""

    _seconds_by_code = tuple(
        (1 + mantissa / 8) * (1 << exponent) / 1024
        for exponent in range(32)
        for mantissa in range(8)
    )

    def __init__(self, name: str, default: float | None) -> None:
        super().__init__(name, default, '!B')

    @classmethod
    def encode(cls, seconds: int | float) -> int:
        """Return the smallest time code representing at least this duration."""
        if type(seconds) not in (int, float):
            raise TypeError('time value must be an int or float in seconds')
        if not 0 <= seconds <= cls._seconds_by_code[-1]:
            raise ValueError('time value outside RFC 5497 range')
        return bisect_left(cls._seconds_by_code, seconds)

    @classmethod
    def decode(cls, code: int) -> float:
        if not isinstance(code, int) or not 0 <= code <= 255:
            raise ValueError('time code must fit in one byte')
        return cls._seconds_by_code[code]

    @classmethod
    def is_representable(cls, seconds: int | float) -> bool:
        return type(seconds) in (int, float) and seconds in cls._seconds_by_code

    def i2m(self, pkt: Packet | None, value: int | float | None) -> int:
        if value is None:
            raise TypeError('time value in seconds is required')
        return self.encode(value)

    def m2i(self, pkt: Packet | None, value: int) -> float:
        return self.decode(value)


class MessageTLV(IntEnum):
    INTERVAL_TIME = 0
    VALIDITY_TIME = 1


class AddressTLV(IntEnum):
    LOCAL_IF = 2
    LINK_STATUS = 3
    OTHER_NEIGHB = 4


class OLSRMessageTLV(IntEnum):
    MPR_WILLING = 7
    CONTENT_SEQUENCE = 8


class OLSRAddressTLV(IntEnum):
    LINK_METRIC = 7
    MPR = 8
    NEIGHBOR_ADDRESS_TYPE = 9
    GATEWAY = 10


class LocalIf(IntEnum):
    THIS_IF = 0
    OTHER_IF = 1


class LinkStatus(IntEnum):
    LOST = 0
    SYMMETRIC = 1
    HEARD = 2


class MetricKind(IntFlag):
    IN_LINK = 8
    OUT_LINK = 4
    IN_NEIGHBOR = 2
    OUT_NEIGHBOR = 1


class MPRWillingValue(Packet):
    fields_desc = [BitField('flooding', 0, 4), BitField('routing', 0, 4)]


class ContentSequenceValue(Packet):
    fields_desc = [ShortField('ansn', 0)]


class LinkMetricValue(Packet):
    fields_desc = [
        BitField('kinds', 0, 4),
        BitField('exponent', 0, 4),
        ByteField('mantissa', 0),
    ]

    @staticmethod
    def _encode_metric(metric: int) -> tuple[int, int]:
        if not isinstance(metric, int) or not 1 <= metric <= 16776960:
            raise ValueError('invalid metric')
        exponent = max(0, (metric + 255).bit_length() - 9)
        scale = 1 << exponent
        return exponent, (metric + 256 + scale - 1) // scale - 257

    @classmethod
    def from_metric(cls, metric: int, kinds: MetricKind) -> 'LinkMetricValue':
        exponent, mantissa = cls._encode_metric(metric)
        return cls(kinds=kinds, exponent=exponent, mantissa=mantissa)

    @classmethod
    def quantize(cls, metric: int) -> int:
        exponent, mantissa = cls._encode_metric(metric)
        return cls._decode_metric(exponent, mantissa)

    @staticmethod
    def _decode_metric(exponent: int, mantissa: int) -> int:
        return ((257 + mantissa) << exponent) - 256

    @property
    def metric(self) -> int:
        return self._decode_metric(self.exponent, self.mantissa)


class MPRValue(Packet):
    fields_desc = [
        BitField('reserved', 0, 6),
        BitField('routing', 0, 1),
        BitField('flooding', 0, 1),
    ]


class NeighborAddressTypeValue(Packet):
    fields_desc = [BitField('reserved', 0, 6), BitField('roles', 0, 2)]


class GatewayValue(Packet):
    fields_desc = [ByteField('hops', 0)]


class _CheckedBytesField(StrLenField):
    def getfield(self, pkt: Packet, data: bytes) -> tuple[bytes, bytes]:
        length = self.length_from(pkt)
        if not 0 <= length <= len(data):
            raise ValueError(f'invalid length for {self.name}')
        return super().getfield(pkt, data)


class _CheckedPacketLenField(PacketLenField):
    def getfield(self, pkt: Packet, data: bytes) -> tuple[bytes, Packet | None]:
        if self.length_from(pkt) > len(data):
            raise ValueError(f'truncated {self.name} TLV')
        return super().getfield(pkt, data)


class _TLVValueField(ConditionalField):
    """Decode standard-width values and retain raw multi-value or other widths."""

    __slots__ = ('single', 'width')

    def __init__(self, single: Field, width: int) -> None:
        self.single = single
        self.width = width
        super().__init__(
            MultipleTypeField(
                [
                    (
                        single,
                        (
                            lambda p: p._has_single_value(width),
                            lambda p, value: p._has_single_value(width) and not isinstance(value, bytes),
                        ),
                    ),
                ],
                _CheckedBytesField('value', b'', length_from=lambda p: p.length),
            ),
            lambda p: p.flags & 0x10,
        )

    def unpack(self, tlv: Packet, value: bytes):
        # RFC 7188 normalizes known fixed-width values without altering their wire bytes.
        return self.single.getfield(tlv, value[:self.width].ljust(self.width, b'\0'))[1]


class TLVHeader(Packet):
    """Shared RFC 5444 TLV header."""

    fields_desc = [
        ByteField('type', 0),
        ByteField('flags', 0),
        ConditionalField(ByteField('type_ext', 0), lambda p: p.flags & 0x80),
        ConditionalField(ByteField('index_start', 0), lambda p: p.flags & 0x60),
        ConditionalField(ByteField('index_stop', 0), lambda p: p.flags & 0x20),
        ConditionalField(
            MultipleTypeField(
                [
                    (FieldLenField('length', None, length_of='value', fmt='!H'), lambda p: p.flags & 0x08),
                ],
                FieldLenField('length', None, length_of='value', fmt='!B'),
            ),
            lambda p: p.flags & 0x10,
        ),
    ]

    def _has_single_value(self, size: int) -> bool:
        return not self.flags & 0x04 and self.length in (None, size)

    def extract_padding(self, data: bytes) -> tuple[bytes, bytes]:
        return b'', data


class TLV(TLVHeader):
    fields_desc = [
        TLVHeader,
        ConditionalField(_CheckedBytesField('value', b'', length_from=lambda p: p.length), lambda p: p.flags & 0x10),
    ]

    def __init__(self, _pkt: bytes = b'', **fields) -> None:
        if not _pkt and 'flags' not in fields:
            flags = 0x80 if fields.get('type_ext') is not None else 0
            if fields.get('index_stop') is not None:
                flags |= 0x20
            elif fields.get('index_start') is not None:
                flags |= 0x40
            value = fields.get('value')
            if value is not None:
                flags |= 0x18 if isinstance(value, bytes) and len(value) > 255 else 0x10
            fields['flags'] = flags
        super().__init__(_pkt, **fields)

    def _decode_value(self, value):
        if isinstance(value, bytes):
            field = self.get_field('value')
            if isinstance(field, _TLVValueField):
                return field.unpack(self, value)
        return value


class _TimeTLV(TLV):
    fields_desc = [TLVHeader, _TLVValueField(TimeCodeField('value', None), 1)]

    def seconds_at(self, hop_count: int | None, *, require_hop_count: bool = False) -> float:
        value = self.value
        if value is None:
            raise ValueError('missing time TLV value')
        if not isinstance(value, bytes):
            return value
        if (
            not value
            or len(value) % 2 == 0
            or (require_hop_count and hop_count is None and len(value) > 1)
        ):
            raise ValueError('invalid hop-dependent time TLV')
        thresholds = value[1::2]
        if 255 in thresholds or any(a >= b for a, b in zip(thresholds, thresholds[1:])):
            raise ValueError('invalid time TLV hop thresholds')
        distance = 255 if hop_count is None else min(255, hop_count + 1)
        for index, threshold in enumerate(thresholds):
            if distance <= threshold:
                return TimeCodeField.decode(value[2 * index])
        return TimeCodeField.decode(value[-1])


class ValidityTimeTLV(_TimeTLV):
    type = MessageTLV.VALIDITY_TIME


class IntervalTimeTLV(_TimeTLV):
    type = MessageTLV.INTERVAL_TIME


class MPRWillingTLV(TLV):
    type = OLSRMessageTLV.MPR_WILLING
    fields_desc = [
        TLVHeader,
        _TLVValueField(_CheckedPacketLenField('value', None, MPRWillingValue, length_from=lambda _: 1), 1),
    ]

    @property
    def willingness(self) -> tuple[int, int]:
        value = self.value
        value = self._decode_value(value if value is not None else b'')
        return value.flooding, value.routing


class ContentSequenceTLV(TLV):
    type = OLSRMessageTLV.CONTENT_SEQUENCE
    fields_desc = [TLVHeader, _TLVValueField(ShortField('value', 0), 2)]

    @property
    def ansn(self) -> int:
        value = self.value
        if value is None or (isinstance(value, bytes) and len(value) < 2):
            raise ValueError('invalid TC content sequence number')
        return self._decode_value(value)

    @property
    def complete(self) -> bool:
        return not self.type_ext


class _ByteValueTLV(TLV):
    fields_desc = [TLVHeader, _TLVValueField(ByteField('value', 0), 1)]


class LocalIfTLV(_ByteValueTLV):
    type = AddressTLV.LOCAL_IF


class LinkStatusTLV(_ByteValueTLV):
    type = AddressTLV.LINK_STATUS


class OtherNeighborTLV(_ByteValueTLV):
    type = AddressTLV.OTHER_NEIGHB


class GatewayTLV(_ByteValueTLV):
    type = OLSRAddressTLV.GATEWAY


class LinkMetricTLV(TLV):
    type = OLSRAddressTLV.LINK_METRIC
    fields_desc = [
        TLVHeader,
        _TLVValueField(_CheckedPacketLenField('value', None, LinkMetricValue, length_from=lambda _: 2), 2),
    ]


class MPRTLV(TLV):
    type = OLSRAddressTLV.MPR
    fields_desc = [
        TLVHeader,
        _TLVValueField(_CheckedPacketLenField('value', None, MPRValue, length_from=lambda _: 1), 1),
    ]


class NeighborAddressTypeTLV(TLV):
    type = OLSRAddressTLV.NEIGHBOR_ADDRESS_TYPE
    fields_desc = [
        TLVHeader,
        _TLVValueField(_CheckedPacketLenField('value', None, NeighborAddressTypeValue, length_from=lambda _: 1), 1),
    ]


def _decode_tlv(data: bytes, *, _parent: 'TLVBlock') -> TLV:
    kind, flags = data[:2]
    extension = data[2] if flags & 0x80 else 0
    types = _parent.tlv_types
    cls = types.get((kind, extension)) or types.get((kind, None), TLV)
    return cls(data, _parent=_parent)


class TLVBlock(Packet):
    tlv_types: ClassVar[dict[tuple[int, int | None], type[TLV]]] = {}
    fields_desc = [
        FieldLenField('length', None, length_of='tlvs', fmt='!H'),
        PacketListField('tlvs', [], _decode_tlv, length_from=lambda p: p.length, max_count=0xffff // 2),
    ]

    def post_dissect(self, data: bytes) -> bytes:
        if self.length > len(self.original) - 2 or any(isinstance(tlv, Raw) for tlv in self.tlvs):
            raise ValueError('invalid TLV block')
        return data

    def extract_padding(self, data: bytes) -> tuple[bytes, bytes]:
        return b'', data


class MessageTLVBlock(TLVBlock):
    tlv_types = {
        (MessageTLV.INTERVAL_TIME, 0): IntervalTimeTLV,
        (MessageTLV.VALIDITY_TIME, 0): ValidityTimeTLV,
        (OLSRMessageTLV.MPR_WILLING, 0): MPRWillingTLV,
        (OLSRMessageTLV.CONTENT_SEQUENCE, 0): ContentSequenceTLV,
        (OLSRMessageTLV.CONTENT_SEQUENCE, 1): ContentSequenceTLV,
    }


class AddressTLVBlock(TLVBlock):
    tlv_types = {
        (AddressTLV.LOCAL_IF, 0): LocalIfTLV,
        (AddressTLV.LINK_STATUS, 0): LinkStatusTLV,
        (AddressTLV.OTHER_NEIGHB, 0): OtherNeighborTLV,
        (OLSRAddressTLV.LINK_METRIC, None): LinkMetricTLV,  # The extension selects the metric type.
        (OLSRAddressTLV.MPR, 0): MPRTLV,
        (OLSRAddressTLV.NEIGHBOR_ADDRESS_TYPE, 0): NeighborAddressTypeTLV,
        (OLSRAddressTLV.GATEWAY, 0): GatewayTLV,
    }


class AddressBlock(Packet):
    """An address list with shared head, tail and address TLVs."""
    fields_desc = [
        ByteField('num_addr', 0),
        ByteField('flags', 0),
        ConditionalField(ByteField('head_length', 0), lambda p: p.flags & 0x80),
        ConditionalField(
            _CheckedBytesField('head', b'', length_from=lambda p: p.head_length),
            lambda p: p.flags & 0x80,
        ),
        ConditionalField(ByteField('tail_length', 0), lambda p: p.flags & 0x60),
        ConditionalField(
            _CheckedBytesField('tail', b'', length_from=lambda p: p.tail_length),
            lambda p: p.flags & 0x40,
        ),
        _CheckedBytesField('mids', b'', length_from=lambda p: p.num_addr * p.mid_size),
        FieldListField(
            'prefixes',
            [],
            ByteField('prefix', 0),
            count_from=lambda p: 1 if p.flags & 0x10 else p.num_addr if p.flags & 0x08 else 0,
        ),
        PacketField('tlv_block', AddressTLVBlock(), AddressTLVBlock),
    ]

    @property
    def address_size(self) -> int:
        return self.parent.address_size if self.parent is not None else 4

    @property
    def mid_size(self) -> int:
        return self.address_size - (self.head_length or 0) - (self.tail_length or 0)

    @property
    def addresses(self) -> tuple[bytes, ...]:
        head = self.head or b''
        tail = b'\0' * self.tail_length if self.flags & 0x20 else self.tail or b''
        width = self.mid_size
        return tuple(
            head + self.mids[index * width:(index + 1) * width] + tail
            for index in range(self.num_addr)
        )

    @property
    def prefix_lengths(self) -> tuple[int, ...]:
        if self.flags & 0x10:
            return (self.prefixes[0],) * self.num_addr
        if self.flags & 0x08:
            return tuple(self.prefixes)
        return (8 * self.address_size,) * self.num_addr

    def iter_tlvs(self) -> Iterator[tuple[IPv4Network | IPv6Network, TLV, int | Packet | bytes]]:
        """Yield each addressed network, its TLV and the value for that address."""
        if self.flags & 0x60 == 0x60 or self.flags & 0x18 == 0x18:
            raise ValueError('invalid address block flags')
        addresses = [
            ip_network((ip_address(raw), prefix), strict=False)
            for raw, prefix in zip(self.addresses, self.prefix_lengths)
        ]
        for tlv in self.tlv_block.tlvs:
            if tlv.flags & 0x60 == 0x60 or tlv.flags & 0x18 == 0x08:
                raise ValueError('invalid address TLV flags')
            start, stop = 0, len(addresses) - 1
            if tlv.flags & 0x60:
                start = tlv.index_start
                stop = tlv.index_stop if tlv.flags & 0x20 else start
            if not 0 <= start <= stop < len(addresses):
                raise ValueError('TLV index outside address block')
            selected = addresses[start:stop + 1]
            value = tlv.value if tlv.flags & 0x10 else b''
            if tlv.flags & 0x04:
                if tlv.flags & 0x50 != 0x10 or len(value) % len(selected):
                    raise ValueError('invalid multivalue address TLV')
                width = len(value) // len(selected)
                for offset, address in enumerate(selected):
                    yield address, tlv, tlv._decode_value(value[offset * width:(offset + 1) * width])
            else:
                decoded = tlv._decode_value(value)
                for address in selected:
                    yield address, tlv, decoded

    def post_dissect(self, data: bytes) -> bytes:
        if not self.num_addr or not self.tlv_block.original:
            raise ValueError('incomplete address block')
        return data

    def extract_padding(self, data: bytes) -> tuple[bytes, bytes]:
        return b'', data


class ManetMessage(Packet):
    """Shared RFC 5444 header and body used by each message type."""
    fields_desc = [
        ByteField('message_type', 0),
        BitField('flags', 0, 4),
        BitField('address_length', 3, 4),
        ShortField('size', None),
        ConditionalField(
            _CheckedBytesField('originator', b'', length_from=lambda p: p.address_size),
            lambda p: p.flags & 0x08,
        ),
        ConditionalField(ByteField('hop_limit', 0), lambda p: p.flags & 0x04),
        ConditionalField(ByteField('hop_count', 0), lambda p: p.flags & 0x02),
        ConditionalField(ShortField('seq_num', 0), lambda p: p.flags & 0x01),
        PacketField('tlv_block', MessageTLVBlock(), MessageTLVBlock),
        PacketListField('address_blocks', [], AddressBlock, max_count=0xffff // 4),
    ]

    @classmethod
    def dispatch_hook(cls, _pkt: bytes = b'', **kwargs) -> type['ManetMessage']:
        return _MESSAGE_TYPES.get(_pkt[0], cls) if _pkt else cls

    @property
    def address_size(self) -> int:
        return self.address_length + 1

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


class HelloMessage(ManetMessage):
    name = 'NHDP HELLO'
    message_type = 0


class TCMessage(ManetMessage):
    name = 'OLSRv2 TC'
    message_type = 1


_MESSAGE_TYPES = {0: HelloMessage, 1: TCMessage}


class ManetPacket(Packet):
    fields_desc = [
        BitField('version', 0, 4),
        BitField('flags', 0, 4),
        ConditionalField(ShortField('seq_num', 0), lambda p: p.flags & 0x08),
        ConditionalField(PacketField('tlv_block', TLVBlock(), TLVBlock), lambda p: p.flags & 0x04),
        PacketListField('messages', [], ManetMessage, max_count=0xffff // 6),
    ]


class ControlFrame(Ether):
    """Ethernet / IPv4 / UDP / ManetPacket."""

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
            cls(src=source_mac, dst=destination_mac, type=0x0800) /
            IP(src=str(source_ip), dst=str(destination_ip), ttl=1, flags='DF') /
            UDP(sport=control_port, dport=control_port) /
            packet
        )


bind_layers(UDP, ManetPacket, dport=269)
