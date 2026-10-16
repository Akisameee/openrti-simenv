"""SISO-STD-002-2021 Scapy 结构；J 字业务信息保留为原始位值。"""

from dataclasses import dataclass
from enum import IntEnum

from scapy.fields import BitEnumField, BitField, ByteField, IntField, PacketField, ShortField

from ..packet import FastPacket


class Link16WordFormat(IntEnum):
    Initial = 0
    Continuation = 1
    Extension = 2


class _Link16Packet(FastPacket):
    wire_size = 0

    def _validate(self) -> None:
        for field in self.fields_desc:
            width = int(field.sz * 8)
            value = self.getfieldval(field.name)
            if not isinstance(value, int) or not 0 <= value < (1 << width):
                raise ValueError(f'{field.name}={value!r} does not fit an unsigned {width}-bit field')
            if field.name == 'padding' and value:
                raise ValueError('Link16 alignment padding must be zero')
            if field.name == 'word_format' and value != field.default:
                raise ValueError(f'word format {value} does not match {type(self).__name__}')

    def self_build(self) -> bytes:
        self._validate()
        return super().self_build()

    def pre_dissect(self, payload: bytes) -> bytes:
        if len(payload) < self.wire_size:
            raise ValueError(f'expected at least {self.wire_size} bytes, got {len(payload)}')
        return payload

    def post_dissect(self, payload: bytes) -> bytes:
        self._validate()
        return payload


class Link16Header(_Link16Packet):
    name = 'Link16 JTIDS Header'
    wire_size = 6
    constant_fields = ('padding',)
    # Declare high bits first, then reverse the whole group for SISO's LSB-first layout.
    fields_desc = [
        BitField('padding', 0, 13, tot_size=-6),
        BitField('secure_data_unit_serial_number', 0, 16),
        BitField('source_track_number', 0, 15),
        BitField('relay_transmission_indicator', 0, 1),
        BitField('time_slot_type', 0, 3, end_tot_size=-6),
    ]


class Link16InitialWord(_Link16Packet):
    name = 'Link16 Initial Word'
    wire_size = 10
    constant_fields = ('padding', 'word_format')
    fields_desc = [
        BitField('padding', 0, 5, tot_size=-10),
        BitField('parity', 0, 5),
        BitField('information', 0, 57),
        BitField('message_length_indicator', 0, 3),
        BitField('sublabel', 0, 3),
        BitField('label', 0, 5),
        BitEnumField('word_format', Link16WordFormat.Initial, 2, Link16WordFormat, end_tot_size=-10),
    ]


class Link16ExtensionWord(_Link16Packet):
    name = 'Link16 Extension Word'
    wire_size = 10
    constant_fields = ('padding', 'word_format')
    fields_desc = [
        BitField('padding', 0, 5, tot_size=-10),
        BitField('parity', 0, 5),
        BitField('information', 0, 68),
        BitEnumField('word_format', Link16WordFormat.Extension, 2, Link16WordFormat, end_tot_size=-10),
    ]


class Link16ContinuationWord(_Link16Packet):
    name = 'Link16 Continuation Word'
    wire_size = 10
    constant_fields = ('padding', 'word_format')
    fields_desc = [
        BitField('padding', 0, 5, tot_size=-10),
        BitField('parity', 0, 5),
        BitField('information', 0, 63),
        BitField('continuation_label', 0, 5),
        BitEnumField('word_format', Link16WordFormat.Continuation, 2, Link16WordFormat, end_tot_size=-10),
    ]


Link16Word = Link16InitialWord | Link16ExtensionWord | Link16ContinuationWord
_WORD_TYPES = {
    Link16WordFormat.Initial: Link16InitialWord,
    Link16WordFormat.Extension: Link16ExtensionWord,
    Link16WordFormat.Continuation: Link16ContinuationWord,
}


@dataclass(frozen=True, slots=True)
class Link16Frame:
    header: Link16Header
    words: tuple[Link16Word, ...] = ()


class Link16SimulationHeader(_Link16Packet):
    """DIS/HLA 仿真网络元数据，不属于无线载荷。NTP 时间保留两个 uint32。"""

    name = 'Link16 Simulation Network Header'
    wire_size = 20
    constant_fields = ('siso_std_002_version', 'message_type_identifier')
    fields_desc = [
        ShortField('npg_number', 0),
        ByteField('net_number', 0),
        ByteField('tsec_cvll', 255),
        ByteField('msec_cvll', 255),
        ByteField('message_type_identifier', 0),
        ByteField('siso_std_002_version', 1),
        ByteField('link16_version', 0),
        IntField('time_slot_id', 0xFFFFFFFF),
        IntField('perceived_transmit_seconds', 0xFFFFFFFF),
        IntField('perceived_transmit_fraction', 0xFFFFFFFF),
    ]

    def _validate(self) -> None:
        super()._validate()
        if self.siso_std_002_version != 1:
            raise ValueError('Link16 Codec only supports SISO-STD-002-2021 (version 1)')
        if self.message_type_identifier != 0:
            raise ValueError('Link16 Codec only supports JTIDS Header/Messages (message type 0)')


@dataclass(frozen=True, slots=True)
class Link16SimulationPacket:
    network_header: Link16SimulationHeader
    frame: Link16Frame


def _encode_structure(packet: _Link16Packet) -> bytes:
    if packet.payload:
        raise ValueError('Link16 Codec expects separate headers and words without attached payloads')
    # Standalone fields need no packet expansion or payload/post-build processing.
    return packet.self_build()


def _encode_word(word: Link16Word) -> bytes:
    if not isinstance(word, tuple(_WORD_TYPES.values())):
        raise TypeError(f'unsupported Link16 word type: {type(word).__name__}')
    return _encode_structure(word)


def _decode_word(payload: bytes) -> Link16Word:
    if len(payload) != 10:
        raise ValueError(f'expected 10 bytes for a J-word, got {len(payload)}')
    word_format = payload[0] & 3
    word_type = _WORD_TYPES.get(word_format)
    if word_type is None:
        raise ValueError(f'unsupported Link16 word format: {word_format}')
    return word_type(payload)


class Link16Codec:
    """Link16 原始字序列及注册消息的二进制编解码。"""

    _message_types: dict[tuple[int, int], type[FastPacket]] = {}
    _frame_types: dict[type[FastPacket], type[FastPacket]] = {}

    @classmethod
    def register_message(cls, label: int, sublabel: int):
        """注册消息的固定嵌套结构及完整帧布局。"""
        if not 0 <= label < 32 or not 0 <= sublabel < 8:
            raise ValueError('invalid Link16 label/sublabel')

        def register(message_type: type[FastPacket]):
            identifier = (label, sublabel)
            if identifier in cls._message_types or message_type in cls._frame_types:
                raise ValueError(f'Link16 message already registered: {identifier}')
            if not issubclass(message_type, FastPacket) or not message_type.fields_desc:
                raise TypeError('Link16 messages require a fixed FastPacket structure')
            first = message_type.fields_desc[0]
            if type(first) is not PacketField or not issubclass(first.cls, Link16InitialWord):
                raise TypeError('Link16 messages must start with an initial word')
            if not {'label', 'sublabel'} <= set(first.cls.constant_fields):
                raise ValueError('initial word label/sublabel must be declared constant_fields')
            declared = {field.name: field.i2m(first.default, field.default)
                        for field in first.cls.fields_desc if field.name in ('label', 'sublabel')}
            if (declared.get('label'), declared.get('sublabel')) != identifier:
                raise ValueError('declared label/sublabel does not match the registered identifier')
            defaults = {
                field.name: field.i2m(first.default, field.default if first.default is None
                                     else first.default.getfieldval(field.name))
                for field in first.cls.fields_desc if field.name in ('label', 'sublabel')
            }
            if (defaults['label'], defaults['sublabel']) != identifier:
                raise ValueError('registered label/sublabel does not match the initial word')
            frame_type = type(f'{message_type.__name__}Frame', (FastPacket,), {
                'name': f'Link16 {message_type.__name__} Frame',
                'fields_desc': [
                    PacketField('header', Link16Header(), Link16Header),
                    PacketField('message', message_type(), message_type),
                ],
            })
            frame_type._layout()
            cls._message_types[identifier] = message_type
            cls._frame_types[message_type] = frame_type
            return message_type

        return register

    @classmethod
    def frame_type(cls, message_type: type[FastPacket]) -> type[FastPacket]:
        """获取已注册消息的头与消息嵌套 Packet 类。"""
        if message_type not in cls._frame_types:
            raise ValueError(f'unregistered Link16 message: {message_type.__name__}')
        return cls._frame_types[message_type]

    @classmethod
    def encode_message(cls, message_type: type[FastPacket], *, header: dict, message: dict) -> bytes:
        """通过整体布局编码字段映射，不构造头和消息 Packet。"""
        return cls.frame_type(message_type).encode_fields(header=header, message=message)

    @classmethod
    def decode_message(cls, payload: bytes) -> tuple[type[FastPacket], dict]:
        """根据 I 字标签选择整体布局，解码为原始字段映射。"""
        if len(payload) < 16:
            raise ValueError('Link16 message requires a header and initial word')
        # SISO I-word bits: format 0..1, label 2..6, sublabel 7..9.
        tag = int.from_bytes(payload[6:8], 'little')
        if tag & 3 != Link16WordFormat.Initial:
            raise ValueError('Link16 messages must start with an initial word')
        identifier = ((tag >> 2) & 31, (tag >> 7) & 7)
        message_type = cls._message_types.get(identifier)
        if message_type is None:
            raise ValueError(f'unsupported Link16 message: {identifier}')
        return message_type, cls.frame_type(message_type).decode_fields(payload)

    @staticmethod
    def encode(frame: Link16Frame) -> bytes:
        return _encode_structure(frame.header) + b''.join(_encode_word(word) for word in frame.words)

    @staticmethod
    def decode(payload: bytes) -> Link16Frame:
        if len(payload) < 6 or (len(payload) - 6) % 10:
            raise ValueError('Link16 frame must contain a 6-byte header and whole 10-byte J-words')
        header = Link16Header(payload[:6])
        words = tuple(_decode_word(payload[offset:offset + 10]) for offset in range(6, len(payload), 10))
        return Link16Frame(header, words)

    @staticmethod
    def encode_packet(packet: Link16SimulationPacket) -> bytes:
        return _encode_structure(packet.network_header) + Link16Codec.encode(packet.frame)

    @staticmethod
    def decode_packet(payload: bytes) -> Link16SimulationPacket:
        if len(payload) < 26:
            raise ValueError('Link16 simulation packet must contain its 20-byte network header and frame')
        header = Link16SimulationHeader(payload[:20])
        return Link16SimulationPacket(header, Link16Codec.decode(payload[20:]))
