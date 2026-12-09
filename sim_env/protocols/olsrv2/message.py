"""Scapy message formats and field representations for RFC 5444 and OLSRv2."""
from collections.abc import Mapping
from dataclasses import dataclass
from enum import IntEnum, IntFlag
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network, ip_address, ip_network
from math import isfinite
from struct import error as StructError
from types import MappingProxyType

from scapy.fields import (
    BitField,
    ByteField,
    ConditionalField,
    Field,
    FieldLenField,
    FieldListField,
    ShortField,
    StrLenField,
)
from scapy.layers.inet import IP, UDP
from scapy.layers.l2 import Ether
from scapy.packet import Packet

CONTROL_IP = '224.0.0.109'
CONTROL_MAC = '01:00:5e:00:00:6d'
CONTROL_PORT = 269

_WIRE_ERRORS = (ValueError, TypeError, AttributeError, IndexError, OverflowError, StructError)


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _uint(value, bits, name):
    _require(isinstance(value, int) and 0 <= value < 1 << bits, f'invalid {name}')


class _BytesField(StrLenField):
    """Scapy string fields normally accept short slices; wire input must not."""

    def getfield(self, pkt, data):
        length = self.length_from(pkt)
        _require(isinstance(length, int) and 0 <= length <= len(data), f'truncated {self.name}')
        return super().getfield(pkt, data)


class _Element(Packet):
    __slots__ = ['_wire_remainder']

    def self_build(self):
        # Scapy's cache tracks immediate fields, so edits deeper in our nested
        # packet fields can leave an ancestor's cached bytes unchanged. Rebuild
        # each element locally as serialization visits it, without a tree walk.
        self.raw_packet_cache = None
        self.raw_packet_cache_fields = None
        return super().self_build()

    def extract_padding(self, data):
        object.__setattr__(self, '_wire_remainder', data)
        return b'', data

    def validate(self):
        _require(not self.payload, 'MANET children belong in fields, not payload layers')


class _ElementField(Field):
    """Nested packet field that propagates decoding errors instead of Raw."""
    __slots__ = ['element_type']
    holds_packets = 1

    def __init__(self, name, element_type):
        super().__init__(name, None, fmt='0s')
        self.element_type = element_type

    def addfield(self, pkt, data, value):
        return data + bytes(value)

    def getfield(self, pkt, data):
        _require(bool(data), f'missing {self.name}')
        value = self.element_type(data)
        remainder = value._wire_remainder
        value.remove_payload()
        return remainder, value

    def i2len(self, pkt, value):
        return value.wire_size


class _ElementsField(Field):
    __slots__ = ['element_type', 'length_from']
    islist = 1
    holds_packets = 1

    def __init__(self, name, element_type, length_from=None):
        super().__init__(name, [], fmt='0s')
        self.element_type = element_type
        self.length_from = length_from

    def addfield(self, pkt, data, values):
        return data + b''.join(bytes(value) for value in values)

    def getfield(self, pkt, data):
        length = len(data) if self.length_from is None else self.length_from(pkt)
        _require(isinstance(length, int) and 0 <= length <= len(data), f'truncated {self.name}')
        remaining, tail = data[:length], data[length:]
        values = []
        while remaining:
            value = self.element_type(remaining, pkt)
            rest = value._wire_remainder
            _require(len(rest) < len(remaining), f'empty {self.name} element')
            value.remove_payload()
            values.append(value)
            remaining = rest
        return tail, values

    def i2len(self, pkt, values):
        return sum(value.wire_size for value in values)


class TLV(_Element):
    """An uninterpreted TLV; omitted type extension is semantically zero."""
    fields_desc = [
        ByteField('type', 0),
        ByteField('flags', 0),
        ConditionalField(ByteField('type_ext', None), lambda p: p.flags & 0x80),
        ConditionalField(ByteField('index_start', None), lambda p: p.flags & 0x60),
        ConditionalField(ByteField('index_stop', None), lambda p: p.flags & 0x20),
        ConditionalField(
            FieldLenField('length16', None, length_of='value', fmt='!H'),
            lambda p: p.flags & 0x18 == 0x18
        ),
        ConditionalField(
            FieldLenField('length8', None, length_of='value', fmt='!B'),
            lambda p: p.flags & 0x18 == 0x10
        ),
        _BytesField(
            'value',
            b'',
            length_from=lambda p: (
                p.length16 if p.flags & 0x08 else p.length8
            ) if p.flags & 0x10 else 0
        ),
    ]

    def __init__(self, _pkt=b'', *, multivalue=False, **kwargs):
        if not _pkt and 'flags' not in kwargs:
            value = kwargs.get('value', b'')
            flags = (0x80 if kwargs.get('type_ext') is not None else 0)
            if kwargs.get('index_stop') is not None:
                flags |= 0x20
            elif kwargs.get('index_start') is not None:
                flags |= 0x40
            if value or multivalue:
                flags |= 0x18 if len(value) > 255 else 0x10
            if multivalue:
                flags |= 0x04
            kwargs['flags'] = flags
        super().__init__(_pkt, **kwargs)

    @property
    def multivalue(self):
        return bool(self.flags & 0x04)

    @property
    def full_type(self):
        return 256 * self.type + (self.type_ext or 0)

    @property
    def wire_size(self):
        return (
            2 + bool(self.flags & 0x80) + bool(self.flags & 0x60) +
            bool(self.flags & 0x20) +
            (2 if self.flags & 0x08 else 1) * bool(self.flags & 0x10) +
            len(self.value)
        )

    def validate(self):
        super().validate()
        _uint(self.type, 8, 'TLV type')
        _uint(self.flags, 8, 'TLV flags')
        _require(self.flags & 0x60 != 0x60, 'incompatible TLV index flags')
        _require(self.flags & 0x18 != 0x08, 'extended TLV length without value')
        # RFC 5444 section 5.4.1's prose requires multiindex, but Appendix C.2
        # and D.6 (including verified erratum 3497) also show implicit whole-
        # block multivalue TLVs. Accept both forms; singleindex remains invalid.
        _require(
            not self.multivalue or (self.flags & 0x10 and not self.flags & 0x40),
            'multivalue TLV requires a value and cannot use a single index'
        )
        if self.flags & 0x80:
            _uint(self.type_ext, 8, 'TLV type extension')
        else:
            _require(self.getfieldval('type_ext') is None, 'type extension without TLV flag')
        if self.flags & 0x60:
            _uint(self.index_start, 8, 'TLV start index')
        if self.flags & 0x20:
            _uint(self.index_stop, 8, 'TLV stop index')
            _require(self.index_start <= self.index_stop, 'reversed TLV indices')
        else:
            _require(self.getfieldval('index_stop') is None, 'stop index without TLV flag')
        if not self.flags & 0x60:
            _require(self.getfieldval('index_start') is None, 'start index without TLV flag')
        _require(len(self.value) <= 65535, 'TLV value too long')
        _require(bool(self.flags & 0x10) or not self.value, 'TLV value without value flag')
        if self.flags & 0x10 and not self.flags & 0x08:
            _require(len(self.value) <= 255, 'TLV needs extended length')
        active_length = 'length16' if self.flags & 0x08 else 'length8'
        for name in ('length8', 'length16'):
            length = self.getfieldval(name)
            enabled = self.flags & 0x10 and name == active_length
            if enabled and length is not None:
                _uint(length, 16 if name == 'length16' else 8, name)
                _require(length == len(self.value), 'inconsistent TLV length')
            elif not enabled:
                _require(length is None, 'length without TLV flag')

    def _value_range(self, address_count):
        _require(isinstance(address_count, int) and 1 <= address_count <= 255, 'invalid TLV address domain')
        start = self.index_start if self.flags & 0x60 else 0
        stop = (self.index_stop if self.flags & 0x20 else start) if self.flags & 0x60 else address_count - 1
        _require(0 <= start <= stop < address_count, 'TLV index outside address block')
        count = stop - start + 1
        _require(not self.multivalue or len(self.value) % count == 0, 'uneven multivalue TLV')
        width = len(self.value) // count if self.multivalue else len(self.value)
        return start, stop, width

    def iter_values(self, address_count):
        self.validate()
        start, stop, width = self._value_range(address_count)
        for index in range(start, stop + 1):
            offset = (index - start) * width if self.multivalue else 0
            yield index, self.value[offset:offset + width]


class TLVBlock(_Element):
    fields_desc = [
        FieldLenField('length', None, length_of='tlvs', fmt='!H'),
        _ElementsField('tlvs', lambda data, parent: TLV(data), lambda p: p.length),
    ]

    @property
    def wire_size(self):
        return 2 + sum(tlv.wire_size for tlv in self.tlvs)

    def validate(self, address_count=None):
        super().validate()
        length = 0
        for tlv in self.tlvs:
            _require(isinstance(tlv, TLV), 'invalid TLV object')
            tlv.validate()
            if address_count is None:
                _require(not tlv.flags & 0x64, 'indices or multivalue in packet/message TLV')
            else:
                tlv._value_range(address_count)
            length += tlv.wire_size
        _require(length <= 65535, 'TLV block too long')
        if self.length is not None:
            _uint(self.length, 16, 'TLV block length')
        _require(self.length is None or self.length == length, 'inconsistent TLV block length')


class AddressBlock(_Element):
    __slots__ = ['_address_size']
    fields_desc = [
        ByteField('num_addr', 0),
        ByteField('flags', 0),
        ConditionalField(ByteField('head_length', 0), lambda p: p.flags & 0x80),
        ConditionalField(_BytesField('head', b'', length_from=lambda p: p.head_length), lambda p: p.flags & 0x80),
        ConditionalField(ByteField('tail_length', 0), lambda p: p.flags & 0x60),
        ConditionalField(_BytesField('tail', b'', length_from=lambda p: p.tail_length), lambda p: p.flags & 0x40),
        _BytesField('mids', b'', length_from=lambda p: p.num_addr * p.mid_size),
        FieldListField(
            'prefixes',
            [],
            ByteField('prefix', 0),
            count_from=lambda p: 1 if p.flags & 0x10 else p.num_addr if p.flags & 0x08 else 0
        ),
        _ElementField('tlv_block', TLVBlock),
    ]

    def __init__(self, _pkt=b'', *, address_size=4, **kwargs):
        object.__setattr__(self, '_address_size', address_size)
        if not _pkt:
            kwargs.setdefault('tlv_block', TLVBlock())
        super().__init__(_pkt, **kwargs)

    def clone_with(self, payload=None, **fields):
        clone = super().clone_with(payload=payload, **fields)
        object.__setattr__(clone, '_address_size', self._address_size)
        return clone

    def copy(self):
        clone = super().copy()
        object.__setattr__(clone, '_address_size', self._address_size)
        return clone

    @property
    def address_size(self):
        return self._address_size

    @property
    def mid_size(self):
        head_size = self.head_length if self.flags & 0x80 else 0
        tail_size = self.tail_length if self.flags & 0x60 else 0
        size = self.address_size - head_size - tail_size
        _require(size >= 0, 'address head/tail exceed address size')
        return size

    @property
    def addresses(self):
        head = self.head if self.flags & 0x80 else b''
        tail = b'\0' * self.tail_length if self.flags & 0x20 else self.tail if self.flags & 0x40 else b''
        width = self.mid_size
        return tuple(head + self.mids[i * width:(i + 1) * width] + tail for i in range(self.num_addr))

    @property
    def prefix_lengths(self):
        if self.flags & 0x10:
            return (self.prefixes[0],) * self.num_addr
        if self.flags & 0x08:
            return tuple(self.prefixes)
        return (8 * self.address_size,) * self.num_addr

    @property
    def wire_size(self):
        return (
            2 + (1 + self.head_length if self.flags & 0x80 else 0) +
            (1 if self.flags & 0x60 else 0) +
            (self.tail_length if self.flags & 0x40 else 0) +
            len(self.mids) + len(self.prefixes) + self.tlv_block.wire_size
        )

    @classmethod
    def from_addresses(cls, addresses, *, prefix_lengths=None, tlvs=()):
        addresses = tuple(bytes(address) for address in addresses)
        _require(1 <= len(addresses) <= 255, 'address block count outside 1..255')
        size = len(addresses[0])
        _require(1 <= size <= 16 and all(len(a) == size for a in addresses), 'inconsistent address sizes')
        prefixes = tuple(prefix_lengths) if prefix_lengths is not None else (8 * size,) * len(addresses)
        _require(len(prefixes) == len(addresses), 'prefix count differs from address count')
        _require(all(isinstance(p, int) and 0 <= p <= 8 * size for p in prefixes), 'invalid prefix length')
        head_size = 0
        while head_size < size and all(a[head_size] == addresses[0][head_size] for a in addresses):
            head_size += 1
        tail_size = 0
        while tail_size < size - head_size and all(a[size - tail_size - 1] == addresses[0][size - tail_size - 1] for a in addresses):
            tail_size += 1
        flags = 0x80 if head_size else 0
        tail = addresses[0][size - tail_size:] if tail_size else b''
        if tail_size:
            flags |= 0x20 if not any(tail) else 0x40
        prefix_values = []
        if any(p != 8 * size for p in prefixes):
            if len(set(prefixes)) == 1:
                flags |= 0x10
                prefix_values = [prefixes[0]]
            else:
                flags |= 0x08
                prefix_values = list(prefixes)
        block = cls(
            address_size=size,
            num_addr=len(addresses),
            flags=flags,
            head_length=head_size,
            head=addresses[0][:head_size],
            tail_length=tail_size,
            tail=tail if flags & 0x40 else b'',
            mids=b''.join(a[head_size:size - tail_size] for a in addresses),
            prefixes=prefix_values,
            tlv_block=TLVBlock(tlvs=list(tlvs))
        )
        block.validate()
        return block

    def validate(self):
        super().validate()
        _require(isinstance(self.address_size, int) and 1 <= self.address_size <= 16, 'invalid address size')
        _uint(self.num_addr, 8, 'address count')
        _require(self.num_addr > 0, 'empty address block')
        _uint(self.flags, 8, 'address block flags')
        _require(self.flags & 0x60 != 0x60, 'incompatible address tail flags')
        _require(self.flags & 0x18 != 0x18, 'incompatible address prefix flags')
        if self.flags & 0x80:
            _uint(self.head_length, 8, 'head length')
            _require(len(self.head) == self.head_length, 'inconsistent address head')
        else:
            _require(not self.getfieldval('head_length') and not self.getfieldval('head'), 'head without address flag')
        if self.flags & 0x60:
            _uint(self.tail_length, 8, 'tail length')
        else:
            _require(not self.getfieldval('tail_length'), 'tail length without address flag')
        if self.flags & 0x40:
            _require(len(self.tail or b'') == (self.tail_length or 0), 'inconsistent address tail')
        else:
            _require(not self.getfieldval('tail'), 'full tail without address flag')
        _require(len(self.mids) == self.num_addr * self.mid_size, 'inconsistent address mids')
        count = 1 if self.flags & 0x10 else self.num_addr if self.flags & 0x08 else 0
        _require(len(self.prefixes) == count, 'inconsistent prefix count')
        _require(all(isinstance(p, int) and 0 <= p <= 8 * self.address_size for p in self.prefixes), 'invalid address prefix length')
        _require(isinstance(self.tlv_block, TLVBlock), 'missing address TLV block')
        self.tlv_block.validate(self.num_addr)


class _MessageSizeField(ShortField):
    def i2m(self, pkt, value):
        return pkt.computed_size if value is None else value


class _MessageHeader(_Element):
    """The single native header grammar also used to frame received messages."""
    fields_desc = [
        ByteField('message_type', 0),
        BitField('flags', 0, 4),
        BitField('address_length', 3, 4),
        _MessageSizeField('size', None),
        ConditionalField(_BytesField('originator', None, length_from=lambda p: p.address_size), lambda p: p.flags & 8),
        ConditionalField(ByteField('hop_limit', None), lambda p: p.flags & 4),
        ConditionalField(ByteField('hop_count', None), lambda p: p.flags & 2),
        ConditionalField(ShortField('seq_num', None), lambda p: p.flags & 1),
    ]

    def __init__(self, _pkt=b'', **kwargs):
        if not _pkt:
            kwargs.setdefault(
                'flags',
                sum(
                    bit
                    for name, bit in (
                        ('originator', 8),
                        ('hop_limit', 4),
                        ('hop_count', 2),
                        ('seq_num', 1)
                    )
                    if kwargs.get(name) is not None
                )
            )
        super().__init__(_pkt, **kwargs)

    @property
    def address_size(self):
        return self.address_length + 1

    @property
    def header_size(self):
        return 4 + (self.address_size if self.flags & 8 else 0) + bool(self.flags & 4) + bool(self.flags & 2) + 2 * bool(self.flags & 1)

    def validate(self):
        super().validate()
        _uint(self.message_type, 8, 'message type')
        _uint(self.flags, 4, 'message flags')
        _uint(self.address_length, 4, 'message address length')
        for name, bit, width in (('hop_limit', 4, 8), ('hop_count', 2, 8), ('seq_num', 1, 16)):
            value = self.getfieldval(name)
            if self.flags & bit:
                _uint(value, width, name)
            else:
                _require(value is None, f'{name} without message flag')
        if self.flags & 8:
            originator = self.originator
            if isinstance(originator, (IPv4Address, IPv6Address)):
                originator = originator.packed
            _require(originator is not None and len(originator) == self.address_size, 'invalid originator length')
        else:
            _require(self.getfieldval('originator') is None, 'originator without message flag')
        if self.size is not None:
            _uint(self.size, 16, 'message size')
            _require(self.size >= self.header_size + 2, 'message shorter than header and TLV block')


class ManetMessage(_MessageHeader):
    fields_desc = _MessageHeader.fields_desc + [
        _ElementField('tlv_block', TLVBlock),
        _ElementsField(
            'address_blocks',
            lambda data, parent: AddressBlock(data, address_size=parent.address_size),
            lambda p: p.size - p.header_size - p.tlv_block.wire_size
        ),
    ]

    def __init__(self, _pkt=b'', **kwargs):
        if not _pkt and type(self).tlv_block.default is None:
            kwargs.setdefault('tlv_block', TLVBlock())
        super().__init__(_pkt, **kwargs)

    @property
    def computed_size(self):
        return self.header_size + self.tlv_block.wire_size + sum(block.wire_size for block in self.address_blocks)

    @property
    def wire_size(self):
        return self.computed_size

    def validate(self):
        super().validate()
        _require(isinstance(self.tlv_block, TLVBlock), 'missing message TLV block')
        self.tlv_block.validate()
        for block in self.address_blocks:
            _require(isinstance(block, AddressBlock) and block.address_size == self.address_size, 'inconsistent message address size')
            block.validate()
        size = self.computed_size
        _require(size <= 65535, 'message too long')
        _require(self.size is None or self.size == size, 'inconsistent message size')


class _MessagesField(_ElementsField):
    def __init__(self):
        super().__init__('messages', None)

    def getfield(self, pkt, data):
        pkt._validate_header()
        messages = []
        profile = pkt._control_profile
        address_size = {4: 4, 6: 16}.get(profile[0]) if profile is not None else None
        while data:
            # Header errors destroy trustworthy framing and reject the packet.
            # Parse the shared native fields before isolating any body errors.
            header = _MessageHeader(data)
            header.remove_payload()
            header.validate()
            _require(header.size <= len(data), 'truncated message frame')
            frame, data = data[:header.size], data[header.size:]
            try:
                message_class = _CONTROL_MESSAGES.get(header.message_type) if header.address_size == address_size else None
                if message_class is None:
                    message = ManetMessage(frame)
                else:
                    family, metric = profile
                    try:
                        message = message_class(frame, address_family=family, metric_type=metric)
                    except _InvalidControlMessage:
                        # Keep the wire message so the caller can count semantic rejection.
                        message = ManetMessage(frame)
                _require(not message._wire_remainder, 'trailing message data')
                message.remove_payload()
                if type(message) is ManetMessage:
                    message.validate()
            except _WIRE_ERRORS:
                # RFC 5444 section 5.5 and RFC 8245 section 4.4.2 discard only
                # the malformed message when its boundary remains trustworthy.
                continue
            messages.append(message)
        return b'', messages


class ManetPacket(_Element):
    __slots__ = ['_control_profile']
    fields_desc = [
        BitField('version', 0, 4),
        BitField('flags', 0, 4),
        ConditionalField(ShortField('seq_num', None), lambda p: p.flags & 8),
        ConditionalField(_ElementField('tlv_block', TLVBlock), lambda p: p.flags & 4),
        _MessagesField(),
    ]

    def __init__(self, _pkt=b'', *, control_profile=None, **kwargs):
        object.__setattr__(self, '_control_profile', control_profile)
        if not _pkt:
            kwargs.setdefault(
                'flags',
                (8 if kwargs.get('seq_num') is not None else 0) |
                (4 if kwargs.get('tlv_block') is not None else 0),
            )
        super().__init__(_pkt, **kwargs)

    def to_control_frame(self, *, source_mac: str, source_ip: str | IPv4Address) -> Ether:
        """Place this packet in the Ethernet/IPv4/UDP control stack."""
        return (
            Ether(src=source_mac, dst=CONTROL_MAC) /
            IP(src=str(source_ip), dst=CONTROL_IP, ttl=1, flags='DF') /
            UDP(sport=CONTROL_PORT, dport=CONTROL_PORT) / self
        )

    @property
    def wire_size(self):
        return (
            1 + 2 * bool(self.flags & 8) +
            (self.tlv_block.wire_size if self.flags & 4 else 0) +
            sum(message.wire_size for message in self.messages)
        )

    def _validate_header(self):
        super().validate()
        _require(self.version == 0, 'unsupported MANET packet version')
        _uint(self.flags, 4, 'packet flags')
        if self.flags & 8:
            _uint(self.seq_num, 16, 'packet sequence number')
        else:
            _require(self.getfieldval('seq_num') is None, 'sequence number without packet flag')
        if self.flags & 4:
            _require(isinstance(self.tlv_block, TLVBlock), 'missing packet TLV block')
            self.tlv_block.validate()
        else:
            _require(self.getfieldval('tlv_block') is None, 'TLV block without packet flag')

    def validate(self):
        self._validate_header()
        for message in self.messages:
            _require(isinstance(message, ManetMessage), 'invalid message object')
            message.validate()


def decode_time(code, c=1 / 1024):
    """Decode RFC 5497's 3-bit mantissa and 5-bit exponent (seconds)."""
    _uint(code, 8, 'time code')
    _require(isfinite(c) and c > 0, 'invalid time scale')
    return (1 + (code & 7) / 8) * 2 ** (code >> 3) * c


def encode_time(seconds, c=1 / 1024):
    """Return the smallest code whose represented time is at least seconds."""
    _require(isfinite(seconds) and seconds >= 0, 'invalid time value')
    _require(isfinite(c) and c > 0, 'invalid time scale')
    for code in range(256):
        if decode_time(code, c) >= seconds:
            return code
    raise ValueError('time value exceeds RFC 5497 range')


def decode_time_value(data, hop_count=255, c=1 / 1024):
    """Decode single-value RFC 5497 time-data, including hop-dependent values."""
    _require(bool(data) and len(data) % 2 == 1, 'invalid RFC 5497 time-data length')
    _uint(hop_count, 8, 'time-data hop count')
    thresholds = data[1::2]
    _require(
        all(a < b for a, b in zip(thresholds, thresholds[1:]))
        and (not thresholds or thresholds[-1] < 255),
        'invalid time-data hop thresholds'
    )
    for index, threshold in enumerate(thresholds):
        if hop_count <= threshold:
            return decode_time(data[2 * index], c)
    return decode_time(data[-1], c)


class OLSRMessageTLV(IntEnum):
    MPR_WILLING = 7
    CONTENT_SEQUENCE = 8


class OLSRAddressTLV(IntEnum):
    LINK_METRIC = 7
    MPR = 8


class MetricKind(IntFlag):
    IN_LINK = 8
    OUT_LINK = 4
    IN_NEIGHBOR = 2
    OUT_NEIGHBOR = 1


def decode_metric(code: int) -> int:
    """Decode RFC 7181 section 6's 12-bit compressed link metric."""
    _uint(code, 12, 'metric code')
    return (257 + (code & 255)) * 2 ** (code >> 8) - 256


def encode_metric(value: int) -> int:
    """Return the smallest compressed metric representing at least value."""
    _require(isinstance(value, int) and 1 <= value <= 16776960, 'invalid metric')
    exponent = 0
    while value + 256 > 1 << (exponent + 9):
        exponent += 1
    scale = 1 << exponent
    mantissa = (value + 256 + scale - 1) // scale - 257
    return exponent * 256 + mantissa


class _OLSRValue(Packet):
    """Fixed native field grammar with RFC 7188 receive normalization."""
    value_size = 0

    def __init__(self, _pkt=b'', **kwargs):
        if _pkt:
            _require(
                isinstance(_pkt, bytes) and len(_pkt) == self.value_size,
                'invalid OLSRv2 value length'
            )
        super().__init__(_pkt, **kwargs)
        if not _pkt:
            self.validate()

    @classmethod
    def from_value(cls, raw: bytes):
        """Ignore excess octets and zero-pad missing octets on reception."""
        _require(isinstance(raw, bytes), 'invalid OLSRv2 value bytes')
        value = cls(raw[:cls.value_size].ljust(cls.value_size, b'\0'))
        if 'reserved' in value.fieldtype:
            value.reserved = 0
        return value

    def validate(self):
        _require(not self.payload, 'OLSRv2 values cannot have payload layers')
        for field in self.fields_desc:
            _uint(self.getfieldval(field.name), field.size, field.name)


class MPRWillingValue(_OLSRValue):
    value_size = 1
    fields_desc = [BitField('flooding', 0, 4), BitField('routing', 0, 4)]


class ContentSequenceValue(_OLSRValue):
    value_size = 2
    fields_desc = [BitField('ansn', 0, 16)]


class LinkMetricValue(_OLSRValue):
    value_size = 2
    fields_desc = [
        BitField('kinds', 0, 4),
        BitField('exponent', 0, 4),
        BitField('mantissa', 0, 8)
    ]

    @property
    def metric(self):
        return decode_metric(self.exponent * 256 + self.mantissa)

    @classmethod
    def from_metric(cls, metric, kinds):
        code = encode_metric(metric)
        return cls(kinds=kinds, exponent=code >> 8, mantissa=code & 255)


class MPRValue(_OLSRValue):
    value_size = 1
    fields_desc = [
        BitField('reserved', 0, 6),
        BitField('routing', 0, 1),
        BitField('flooding', 0, 1)
    ]

    def validate(self):
        super().validate()
        _require(self.reserved == 0, 'reserved MPR bits must be zero')


class AddressTLV(IntEnum):
    LOCAL_IF = 2
    LINK_STATUS = 3
    OTHER_NEIGHB = 4


class LocalIf(IntEnum):
    THIS_IF = 0
    OTHER_IF = 1


class MessageTLV(IntEnum):
    # RFC 5497 section 9.2 / IANA Message TLV registry.
    INTERVAL_TIME = 0
    VALIDITY_TIME = 1


class NeighborAddressTypeValue(_OLSRValue):
    value_size = 1
    fields_desc = [BitField('reserved', 0, 6), BitField('roles', 0, 2)]


class GatewayValue(_OLSRValue):
    value_size = 1
    fields_desc = [BitField('hops', 0, 8)]


class LinkStatus(IntEnum):
    LOST = 0
    SYMMETRIC = 1
    HEARD = 2
    PENDING = -1  # Local state only; never advertised in HELLO.


def is_routable(network):
    return not (
        network.is_multicast
        or network.is_loopback
        or network.is_link_local
        or network.is_unspecified
    )


@dataclass(frozen=True, slots=True)
class HelloAddress:
    local_if: int | None
    link_status: int | None
    neighbor_status: int | None
    metrics: Mapping[MetricKind, int]
    mpr: tuple[bool, bool] | None


@dataclass(frozen=True, slots=True)
class TCAddress:
    address: IPv4Network | IPv6Network
    roles: int = 0
    metric: int | None = None
    gateway_hops: int | None = None


def _time_tlvs(validity, interval):
    tlvs = [TLV(type=MessageTLV.VALIDITY_TIME, value=bytes([encode_time(validity)]))]
    if interval is not None:
        tlvs.append(TLV(type=MessageTLV.INTERVAL_TIME, value=bytes([encode_time(interval)])))
    return tlvs


def _read_control_tlvs(message, tlv_block, extra_type, extra_extensions=(0,)):
    times = {}
    extra = None
    hop_count = 255 if message.hop_count is None else min(255, message.hop_count + 1)
    for tlv in tlv_block.tlvs:
        extension = tlv.type_ext or 0
        if tlv.type in (MessageTLV.VALIDITY_TIME, MessageTLV.INTERVAL_TIME) and extension == 0:
            _require(tlv.type not in times, 'duplicate control message time TLV')
            if message.message_type == 1 and message.hop_count is None:
                _require(len(tlv.value) == 1, 'hop-dependent TC time requires hop count')
            seconds = decode_time_value(tlv.value, hop_count)
            times[tlv.type] = seconds if len(tlv.value) == 1 else tlv.value
        elif tlv.type == extra_type and extension in extra_extensions:
            _require(extra is None, 'duplicate control message TLV')
            extra = tlv
    _require(MessageTLV.VALIDITY_TIME in times, 'missing validity time')
    return times[MessageTLV.VALIDITY_TIME], times.get(MessageTLV.INTERVAL_TIME), extra


def _block_networks(block):
    return tuple(
        ip_network((ip_address(raw), prefix), strict=False)
        for raw, prefix in zip(block.addresses, block.prefix_lengths)
    )


def _validate_tc_address(network, roles, originator):
    _require(not roles & 1 or network.prefixlen == network.max_prefixlen, 'nonmaximal originator prefix')
    _require(not roles & 2 or is_routable(network), 'nonroutable advertised address')
    _require(
        network != ip_network(originator) and not (roles and originator in network),
        'TC advertises its originator'
    )


class _InvalidControlMessage(ValueError):
    """The RFC 5444 framing is valid, but the OLSRv2 content is invalid."""


def _body_flags(tlv_block, address_blocks):
    for tlv in tlv_block.tlvs:
        yield tlv, 0xfc
    for block in address_blocks:
        yield block, 0xf8
        for tlv in block.tlv_block.tlvs:
            yield tlv, 0xfc


class _OriginatorField(_BytesField):
    def any2i(self, pkt, value):
        return ip_address(value) if value is not None else None

    def m2i(self, pkt, value):
        return ip_address(value)

    def i2m(self, pkt, value):
        return value.packed


class _ControlMessage(ManetMessage):
    __slots__ = ['_address_family', 'metric_type', '_shared_values']
    fields_desc = [
        ConditionalField(
            _OriginatorField('originator', None, length_from=lambda p: p.address_size),
            lambda p: p.flags & 8
        )
        if field.name == 'originator' else field
        for field in ManetMessage.fields_desc
    ]

    def __init__(self, _pkt=b'', *, address_family=None, metric_type=0, **kwargs):
        object.__setattr__(self, '_address_family', address_family)
        object.__setattr__(self, 'metric_type', metric_type)
        object.__setattr__(self, '_shared_values', None)
        if not _pkt:
            if kwargs and 'tlv_block' not in kwargs:
                values = {name: kwargs.pop(name, default) for name, default in self._body_defaults.items()}
                kwargs['tlv_block'], blocks = self._advertisement_fields(**values)
                kwargs.setdefault('address_blocks', blocks)
            for name, value in self._header_defaults.items():
                kwargs.setdefault(name, value)
            originator = kwargs.get('originator')
            if originator is not None:
                kwargs.setdefault('address_length', ip_address(originator).max_prefixlen // 8 - 1)
            elif address_family == 6:
                kwargs.setdefault('address_length', 15)
        super().__init__(_pkt, **kwargs)
        if _pkt:
            self.validate()

    _header_defaults = {}

    def clone_with(self, payload=None, **fields):
        clone = super().clone_with(payload=payload, **fields)
        object.__setattr__(clone, '_address_family', self._address_family)
        object.__setattr__(clone, 'metric_type', self.metric_type)
        return clone

    def copy(self):
        clone = super().copy()
        object.__setattr__(clone, '_address_family', self._address_family)
        object.__setattr__(clone, 'metric_type', self.metric_type)
        return clone

    def _validate_control_header(self):
        _require(
            self.message_type == self.default_fields['message_type'] and self.address_size in (4, 16),
            'invalid control message type or address size'
        )
        family = self._address_family
        if family is not None:
            _require(
                family in (4, 6) and self.address_size == (4 if family == 4 else 16),
                'control message address family differs from receiver'
            )

    def validate(self):
        super().validate()
        try:
            self._validate_control_header()
            self._control_values()
        except ValueError as error:
            raise _InvalidControlMessage(str(error)) from error

    def _cache_control_values(self):
        # Called only for messages owned by the shared receive cache.
        object.__setattr__(self, '_shared_values', self._interpret_fields())

    def _control_values(self):
        return self._interpret_fields() if self._shared_values is None else self._shared_values

    def _seconds(self, name):
        value = self._control_values()[name]
        if isinstance(value, bytes):
            distance = 255 if self.hop_count is None else min(self.hop_count + 1, 255)
            return decode_time_value(value, distance)
        return value

    @property
    def validity(self) -> float:
        return self._seconds('validity')

    @property
    def interval(self) -> float | None:
        return self._seconds('interval')


class HelloMessage(_ControlMessage):
    """NHDP HELLO, with an address-keyed body."""

    name = 'NHDP HELLO'
    _body_defaults = dict(validity=6.0, interval=None, willingness=None, addresses=MappingProxyType({}))
    tlv_block = TLVBlock(tlvs=_time_tlvs(_body_defaults['validity'], _body_defaults['interval']))

    def _validate_control_header(self):
        super()._validate_control_header()
        _require(self.hop_limit in (None, 1) and self.hop_count in (None, 0), 'HELLO must not be forwarded')

    @property
    def willingness(self) -> tuple[int, int] | None:
        return self._control_values()['willingness']

    @property
    def addresses(self) -> Mapping[IPv4Network | IPv6Network, HelloAddress]:
        return self._control_values()['addresses']

    def _advertisement_fields(self, *, validity, interval, willingness, addresses):
        message_tlvs = _time_tlvs(validity, interval)
        if willingness is not None:
            flooding, routing = willingness
            message_tlvs.append(
                TLV(
                    type=OLSRMessageTLV.MPR_WILLING,
                    value=bytes(MPRWillingValue(flooding=flooding, routing=routing))
                )
            )

        blocks = []
        addresses = list(addresses.items())
        # RFC 5444 allows up to 255 addresses per block.
        for offset in range(0, len(addresses), 255):
            group = addresses[offset:offset + 255]
            status_tlvs, olsr_tlvs = [], []
            for index, (_, entry) in enumerate(group):
                for kind, value in (
                    (AddressTLV.LOCAL_IF, entry.local_if),
                    (AddressTLV.LINK_STATUS, entry.link_status),
                    (AddressTLV.OTHER_NEIGHB, entry.neighbor_status)
                ):
                    if value is not None:
                        status_tlvs.append(TLV(type=kind, index_start=index, value=bytes([value])))
                if entry.mpr is not None:
                    flooding, routing = entry.mpr
                    olsr_tlvs.append(
                        TLV(
                            type=OLSRAddressTLV.MPR,
                            index_start=index,
                            value=bytes(MPRValue(flooding=int(flooding), routing=int(routing)))
                        )
                    )
                # RFC 7181 §13.3.2 allows equal metrics to share a TLV.
                combined = {}
                for kind, value in entry.metrics.items():
                    combined[value] = combined.get(value, 0) | kind
                for value, kinds in sorted(combined.items()):
                    olsr_tlvs.append(
                        TLV(
                            type=OLSRAddressTLV.LINK_METRIC,
                            type_ext=self.metric_type,
                            index_start=index,
                            value=bytes(LinkMetricValue.from_metric(value, kinds))
                        )
                    )
            blocks.append(
                AddressBlock.from_addresses(
                    [address.network_address.packed for address, _ in group],
                    prefix_lengths=[address.prefixlen for address, _ in group],
                    tlvs=status_tlvs + olsr_tlvs,
                )
            )

        return TLVBlock(tlvs=message_tlvs), blocks

    def _interpret_fields(self):
        validity, interval, willingness = _read_control_tlvs(self, self.tlv_block, OLSRMessageTLV.MPR_WILLING)
        willingness_value = None
        if willingness is not None:
            value = MPRWillingValue.from_value(willingness.value)
            willingness_value = (value.flooding, value.routing)

        allowed = {
            AddressTLV.LOCAL_IF: {0, 1},
            AddressTLV.LINK_STATUS: {0, 1, 2},
            AddressTLV.OTHER_NEIGHB: {0, 1}
        }
        attributes, extensions = {}, []
        for block in self.address_blocks:
            addresses = _block_networks(block)
            for address in addresses:
                attributes.setdefault(address, {})
            for tlv in block.tlv_block.tlvs:
                extension = tlv.type_ext or 0
                if tlv.type in allowed and extension == 0:
                    for index, raw in tlv.iter_values(len(addresses)):
                        # RFC 7188 truncates or zero-extends values and ignores unknown codes.
                        value = raw[0] if raw else 0
                        if value in allowed[tlv.type]:
                            values = attributes[addresses[index]]
                            _require(values.setdefault(tlv.type, value) == value, 'conflicting HELLO address attributes')
                elif (
                    (tlv.type == OLSRAddressTLV.LINK_METRIC and extension == self.metric_type)
                    or (tlv.type == OLSRAddressTLV.MPR and extension == 0)
                ):
                    extensions.append((addresses, tlv))

        _require(
            all(len(values) == 1 for values in attributes.values() if AddressTLV.LOCAL_IF in values),
            'invalid remote local address'
        )

        # A status TLV can be in a different block from its metric or MPR TLV.
        metrics, mprs = {}, {}
        for addresses, tlv in extensions:
            for index, raw in tlv.iter_values(len(addresses)):
                address = addresses[index]
                if tlv.type == OLSRAddressTLV.LINK_METRIC:
                    if not attributes[address]:
                        continue
                    value = LinkMetricValue.from_value(raw)
                    by_kind = metrics.setdefault(address, {})
                    metric = value.metric
                    for kind in MetricKind:
                        if value.kinds & kind:
                            _require(by_kind.setdefault(kind, metric) == metric, 'conflicting directional metrics')
                else:
                    value = MPRValue.from_value(raw)
                    _require(
                        not (value.flooding or value.routing)
                        or attributes[address].get(AddressTLV.LINK_STATUS) == LinkStatus.SYMMETRIC,
                        'MPR requires symmetric link association'
                    )
                    flooding, routing = mprs.get(address, (False, False))
                    mprs[address] = (flooding or bool(value.flooding), routing or bool(value.routing))

        entries = {}
        empty_metrics = MappingProxyType({})
        for address, values in attributes.items():
            entries[address] = HelloAddress(
                local_if=values.get(AddressTLV.LOCAL_IF),
                link_status=values.get(AddressTLV.LINK_STATUS),
                neighbor_status=values.get(AddressTLV.OTHER_NEIGHB),
                metrics=MappingProxyType(metrics[address]) if address in metrics else empty_metrics,
                mpr=mprs.get(address),
            )
        return dict(
            validity=validity,
            interval=interval,
            willingness=willingness_value,
            addresses=MappingProxyType(entries)
        )


class TCMessage(_ControlMessage):
    """OLSRv2 TC and its projection of advertised topology."""

    name = 'OLSRv2 TC'
    message_type = 1
    _header_defaults = dict(hop_limit=255, hop_count=0)
    _body_defaults = dict(ansn=None, addresses=(), validity=15.0, interval=5.0, complete=True)
    tlv_block = TLVBlock(tlvs=_time_tlvs(_body_defaults['validity'], _body_defaults['interval']))

    def _validate_control_header(self):
        super()._validate_control_header()
        _require(
            self.originator is not None and self.seq_num is not None,
            'TC requires originator and sequence number'
        )

    @property
    def ansn(self) -> int | None:
        return self._control_values()['ansn']

    @property
    def complete(self) -> bool:
        return self._control_values()['complete']

    @property
    def addresses(self) -> tuple[TCAddress, ...]:
        return self._control_values()['addresses']

    def _advertisement_fields(self, *, validity, interval, ansn, complete, addresses):
        message_tlvs = _time_tlvs(validity, interval)
        if ansn is not None:
            message_tlvs.append(
                TLV(
                    type=OLSRMessageTLV.CONTENT_SEQUENCE,
                    type_ext=None if complete else 1,
                    value=bytes(ContentSequenceValue(ansn=ansn))
                )
            )
        blocks = []
        for item in addresses:
            _require(item.gateway_hops is None or not item.roles, 'gateway with neighbor roles')
            tlvs = []
            if item.roles:
                tlvs.append(TLV(type=9, value=bytes(NeighborAddressTypeValue(roles=item.roles))))
            if item.gateway_hops is not None:
                tlvs.append(TLV(type=10, value=bytes(GatewayValue(hops=item.gateway_hops))))
            if item.metric is not None:
                tlvs.append(
                    TLV(
                        type=7,
                        type_ext=self.metric_type,
                        value=bytes(
                            LinkMetricValue.from_metric(item.metric, MetricKind.OUT_NEIGHBOR)
                        )
                    )
                )
            blocks.append(
                AddressBlock.from_addresses(
                    [item.address.network_address.packed],
                    prefix_lengths=[item.address.prefixlen],
                    tlvs=tlvs
                )
            )
        return TLVBlock(tlvs=message_tlvs), blocks

    def _interpret_fields(self):
        validity, interval, sequence = _read_control_tlvs(self, self.tlv_block, OLSRMessageTLV.CONTENT_SEQUENCE, (0, 1))
        originator = self.originator
        ansn, complete = None, False
        if sequence is not None:
            _require(len(sequence.value) >= ContentSequenceValue.value_size, 'short TC content sequence number')
            ansn = ContentSequenceValue.from_value(sequence.value).ansn
            complete = (sequence.type_ext or 0) == 0
        addresses_in_order = {}
        roles, metrics, gateways = {}, {}, {}
        for block in self.address_blocks:
            networks = _block_networks(block)
            addresses_in_order.update(dict.fromkeys(networks))
            for tlv in block.tlv_block.tlvs:
                extension = tlv.type_ext or 0
                if (tlv.type, extension) not in ((9, 0), (10, 0), (7, self.metric_type)):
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
            _require(
                ansn is not None and len(costs) <= 1 and len(hops) <= 1 and not (network in roles and hops),
                'inconsistent advertised TC address'
            )
            _validate_tc_address(network, role, originator)
            addresses.append(TCAddress(network, role, costs[0] if costs else None, hops[0] if hops else None))
        return dict(
            ansn=ansn,
            addresses=tuple(addresses),
            validity=validity,
            interval=interval,
            complete=complete
        )


_CONTROL_MESSAGES = {0: HelloMessage, 1: TCMessage}
