"""RFC 5444 packets and RFC 5497 time values, expressed as native Scapy fields.

Use :func:`decode_packet` at the transport boundary: unlike Scapy's permissive
payload dissection it rejects invalid framing and discards malformed messages.
"""
from enum import IntEnum, IntFlag
from math import isfinite
from struct import error as StructError

from scapy.fields import (
    BitField, ByteEnumField, ByteField, ConditionalField, Field, FieldLenField,
    FieldListField, ShortField, StrLenField,
)
from scapy.packet import Packet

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
        ByteField('type', 0), ByteField('flags', 0),
        ConditionalField(ByteField('type_ext', None), lambda p: p.flags & 0x80),
        ConditionalField(ByteField('index_start', None), lambda p: p.flags & 0x60),
        ConditionalField(ByteField('index_stop', None), lambda p: p.flags & 0x20),
        ConditionalField(FieldLenField('length16', None, length_of='value', fmt='!H'),
                         lambda p: p.flags & 0x18 == 0x18),
        ConditionalField(FieldLenField('length8', None, length_of='value', fmt='!B'),
                         lambda p: p.flags & 0x18 == 0x10),
        _BytesField('value', b'', length_from=lambda p: (
            p.length16 if p.flags & 0x08 else p.length8) if p.flags & 0x10 else 0),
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
        return (2 + bool(self.flags & 0x80) + bool(self.flags & 0x60) +
                bool(self.flags & 0x20) + (2 if self.flags & 0x08 else 1)
                * bool(self.flags & 0x10) + len(self.value))

    def validate(self):
        super().validate()
        _uint(self.type, 8, 'TLV type')
        _uint(self.flags, 8, 'TLV flags')
        _require(self.flags & 0x60 != 0x60, 'incompatible TLV index flags')
        _require(self.flags & 0x18 != 0x08, 'extended TLV length without value')
        # RFC 5444 section 5.4.1's prose requires multiindex, but Appendix C.2
        # and D.6 (including verified erratum 3497) also show implicit whole-
        # block multivalue TLVs. Accept both forms; singleindex remains invalid.
        _require(not self.multivalue or (self.flags & 0x10 and not self.flags & 0x40),
                 'multivalue TLV requires a value and cannot use a single index')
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
        ByteField('num_addr', 0), ByteField('flags', 0),
        ConditionalField(ByteField('head_length', 0), lambda p: p.flags & 0x80),
        ConditionalField(_BytesField('head', b'', length_from=lambda p: p.head_length), lambda p: p.flags & 0x80),
        ConditionalField(ByteField('tail_length', 0), lambda p: p.flags & 0x60),
        ConditionalField(_BytesField('tail', b'', length_from=lambda p: p.tail_length), lambda p: p.flags & 0x40),
        _BytesField('mids', b'', length_from=lambda p: p.num_addr * p.mid_size),
        FieldListField('prefixes', [], ByteField('prefix', 0),
                       count_from=lambda p: 1 if p.flags & 0x10 else p.num_addr if p.flags & 0x08 else 0),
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
        return (2 + (1 + self.head_length if self.flags & 0x80 else 0) +
                (1 if self.flags & 0x60 else 0) +
                (self.tail_length if self.flags & 0x40 else 0) +
                len(self.mids) + len(self.prefixes) + self.tlv_block.wire_size)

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
        block = cls(address_size=size, num_addr=len(addresses), flags=flags,
                    head_length=head_size, head=addresses[0][:head_size],
                    tail_length=tail_size, tail=tail if flags & 0x40 else b'',
                    mids=b''.join(a[head_size:size - tail_size] for a in addresses),
                    prefixes=prefix_values, tlv_block=TLVBlock(tlvs=list(tlvs)))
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
        ByteField('message_type', 0), BitField('flags', 0, 4), BitField('address_length', 3, 4),
        _MessageSizeField('size', None),
        ConditionalField(_BytesField('originator', None, length_from=lambda p: p.address_size), lambda p: p.flags & 8),
        ConditionalField(ByteField('hop_limit', None), lambda p: p.flags & 4),
        ConditionalField(ByteField('hop_count', None), lambda p: p.flags & 2),
        ConditionalField(ShortField('seq_num', None), lambda p: p.flags & 1),
    ]

    def __init__(self, _pkt=b'', **kwargs):
        if not _pkt:
            kwargs.setdefault('flags', sum(bit for name, bit in (
                ('originator', 8), ('hop_limit', 4), ('hop_count', 2), ('seq_num', 1))
                if kwargs.get(name) is not None))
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
            _require(self.originator is not None and len(self.originator) == self.address_size, 'invalid originator length')
        else:
            _require(self.getfieldval('originator') is None, 'originator without message flag')
        if self.size is not None:
            _uint(self.size, 16, 'message size')
            _require(self.size >= self.header_size + 2, 'message shorter than header and TLV block')


class ManetMessage(_MessageHeader):
    fields_desc = _MessageHeader.fields_desc + [
        _ElementField('tlv_block', TLVBlock),
        _ElementsField('address_blocks', lambda data, parent: AddressBlock(data, address_size=parent.address_size),
                       lambda p: p.size - p.header_size - p.tlv_block.wire_size),
    ]

    def __init__(self, _pkt=b'', **kwargs):
        if not _pkt:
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
        while data:
            # Header errors destroy trustworthy framing and reject the packet.
            # Parse the shared native fields before isolating any body errors.
            header = _MessageHeader(data)
            header.remove_payload()
            header.validate()
            _require(header.size <= len(data), 'truncated message frame')
            frame, data = data[:header.size], data[header.size:]
            try:
                message = ManetMessage(frame)
                _require(not message._wire_remainder, 'trailing message data')
                message.remove_payload()
                message.validate()
            except _WIRE_ERRORS:
                # RFC 5444 section 5.5 and RFC 8245 section 4.4.2 discard only
                # the malformed message when its boundary remains trustworthy.
                continue
            messages.append(message)
        return b'', messages


class ManetPacket(_Element):
    fields_desc = [
        BitField('version', 0, 4), BitField('flags', 0, 4),
        ConditionalField(ShortField('seq_num', None), lambda p: p.flags & 8),
        ConditionalField(_ElementField('tlv_block', TLVBlock), lambda p: p.flags & 4),
        _MessagesField(),
    ]

    def __init__(self, _pkt=b'', **kwargs):
        if not _pkt:
            kwargs.setdefault('flags', (8 if kwargs.get('seq_num') is not None else 0) |
                              (4 if kwargs.get('tlv_block') is not None else 0))
        super().__init__(_pkt, **kwargs)

    @property
    def wire_size(self):
        return (1 + 2 * bool(self.flags & 8) +
                (self.tlv_block.wire_size if self.flags & 4 else 0) +
                sum(message.wire_size for message in self.messages))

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


def encode_packet(packet):
    """Validate and clear reserved bits for transmission (RFC 8245 section 5)."""
    _require(isinstance(packet, ManetPacket), 'expected ManetPacket')
    packet.validate()
    if not any(element.flags & ~mask for element, mask in _reserved_fields(packet)):
        return bytes(packet)
    outgoing = packet.copy()
    for element, mask in _reserved_fields(outgoing):
        element.flags &= mask
    return bytes(outgoing)


def decode_packet(data):
    """Reject invalid framing; discard malformed bodies and retain valid messages."""
    _require(isinstance(data, bytes) and bool(data), 'empty or non-byte MANET packet')
    try:
        packet = ManetPacket(data)
        _require(not packet._wire_remainder, 'trailing MANET data')
        packet.remove_payload()
        return packet
    except _WIRE_ERRORS as error:
        raise ValueError(f'invalid MANET packet: {error}') from error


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
    _require(all(a < b for a, b in zip(thresholds, thresholds[1:])) and
             (not thresholds or thresholds[-1] < 255), 'invalid time-data hop thresholds')
    for index, threshold in enumerate(thresholds):
        if hop_count <= threshold:
            return decode_time(data[2 * index], c)
    return decode_time(data[-1], c)


class OLSRMessageTLV(IntEnum):
    MPR_WILLING = 7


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
            _require(isinstance(_pkt, bytes) and len(_pkt) == self.value_size,
                     'invalid OLSRv2 value length')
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


class LinkMetricValue(_OLSRValue):
    value_size = 2
    fields_desc = [BitField('kinds', 0, 4), BitField('exponent', 0, 4),
                   BitField('mantissa', 0, 8)]

    @property
    def metric(self):
        return decode_metric(self.exponent * 256 + self.mantissa)

    @classmethod
    def from_metric(cls, metric, kinds):
        code = encode_metric(metric)
        return cls(kinds=kinds, exponent=code >> 8, mantissa=code & 255)


class MPRValue(_OLSRValue):
    value_size = 1
    fields_desc = [BitField('reserved', 0, 6), BitField('routing', 0, 1),
                   BitField('flooding', 0, 1)]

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


class HelloMessage(ManetMessage):
    """RFC 6130 HELLO (message type 0), using RFC 5444's native fields."""
    name = 'NHDP HELLO'
    fields_desc = [ByteEnumField('message_type', 0, {0: 'HELLO'})] + ManetMessage.fields_desc[1:]


class TCMessage(ManetMessage):
    def __init__(self, _pkt=b'', **kwargs):
        if not _pkt:
            kwargs.setdefault('message_type', 1)
        super().__init__(_pkt, **kwargs)


class NeighborAddressTypeValue(_OLSRValue):
    value_size = 1
    fields_desc = [BitField('reserved', 0, 6), BitField('roles', 0, 2)]


class GatewayValue(_OLSRValue):
    value_size = 1
    fields_desc = [BitField('hops', 0, 8)]
