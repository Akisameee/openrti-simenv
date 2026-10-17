"""Link16 原始字序列及 XML 注册消息的二进制编解码。"""

from dataclasses import dataclass

from scapy.fields import PacketField

from ..packet import FastPacket
from .messages import (
    Link16ContinuationWord, Link16ExtensionWord, Link16Header, Link16InitialWord,
    Link16SimulationHeader, Link16WordFormat, formats,
)


Link16Word = Link16InitialWord | Link16ExtensionWord | Link16ContinuationWord
_WORD_TYPES = {
    Link16WordFormat.Initial: Link16InitialWord,
    Link16WordFormat.Extension: Link16ExtensionWord,
    Link16WordFormat.Continuation: Link16ContinuationWord,
}
_HEADER_SIZE = Link16Header.wire_size
_WORD_SIZE = Link16InitialWord.wire_size
_SIMULATION_HEADER_SIZE = Link16SimulationHeader.wire_size
_IDENTIFIER_FIELDS = tuple(Link16InitialWord.wire_fields[name]
                           for name in ('word_format', 'label', 'sublabel'))
_TAG_SIZE = (max(field.offset + field.bits for field in _IDENTIFIER_FIELDS) + 7) // 8
_TAG_ORDER = 'little' if Link16InitialWord.wire_bit_numbering == 'lsb0' else 'big'
_FORMAT_SHIFT, _LABEL_SHIFT, _SUBLABEL_SHIFT = (
    field.offset if _TAG_ORDER == 'little' else _TAG_SIZE * 8 - field.offset - field.bits
    for field in _IDENTIFIER_FIELDS
)
_FORMAT_MASK, _LABEL_MASK, _SUBLABEL_MASK = ((1 << field.bits) - 1 for field in _IDENTIFIER_FIELDS)


@dataclass(frozen=True, slots=True)
class Link16Frame:
    header: Link16Header
    words: tuple[Link16Word, ...] = ()


@dataclass(frozen=True, slots=True)
class Link16SimulationPacket:
    network_header: Link16SimulationHeader
    frame: Link16Frame


def _encode_structure(packet: FastPacket) -> bytes:
    if packet.payload:
        raise ValueError('Link16 Codec expects separate headers and words without attached payloads')
    return packet.self_build()


def _encode_word(word: Link16Word) -> bytes:
    if not isinstance(word, tuple(_WORD_TYPES.values())):
        raise TypeError(f'unsupported Link16 word type: {type(word).__name__}')
    return _encode_structure(word)


def _decode_word(payload: bytes) -> Link16Word:
    if len(payload) != _WORD_SIZE:
        raise ValueError(f'expected {_WORD_SIZE} bytes for a J-word, got {len(payload)}')
    tag = int.from_bytes(payload[:_TAG_SIZE], _TAG_ORDER)
    word_format = (tag >> _FORMAT_SHIFT) & _FORMAT_MASK
    word_type = _WORD_TYPES.get(word_format)
    if word_type is None:
        raise ValueError(f'unsupported Link16 word format: {word_format}')
    return word_type(payload)


class Link16Codec:
    """Link16 原始字序列及注册消息的二进制编解码。"""

    _message_types: dict[tuple[int, int], type[FastPacket]] = {}
    _frame_types: dict[type[FastPacket], type[FastPacket]] = {}

    @classmethod
    def _register_message(cls, message_type: type[FastPacket]) -> None:
        """为 XML 消息生成含 JTIDS 头的完整帧布局。"""
        first = message_type.fields_desc[0]
        if type(first) is not PacketField or not issubclass(first.cls, Link16InitialWord):
            raise ValueError(f'{message_type.__name__}: Link16 messages must start with an initial word')
        if not {'label', 'sublabel'} <= set(first.cls.constant_fields):
            raise ValueError('initial word label/sublabel must be declared constant_fields')
        initial = first.default
        identifier = (initial.label, initial.sublabel)
        if identifier in cls._message_types:
            raise ValueError(f'Link16 message already registered: {identifier}')
        frame_type = type(f'{message_type.__name__}Frame', (FastPacket,), {
            'name': f'Link16 {message_type.__name__} Frame',
            'fields_desc': [
                PacketField('header', Link16Header(), Link16Header),
                PacketField('message', message_type(), message_type),
            ],
        })
        frame_type._layout()
        frame_type._default_values()
        cls._message_types[identifier] = message_type
        cls._frame_types[message_type] = frame_type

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
        if len(payload) < _HEADER_SIZE + _WORD_SIZE:
            raise ValueError('Link16 message requires a header and initial word')
        tag = int.from_bytes(payload[_HEADER_SIZE:_HEADER_SIZE + _TAG_SIZE], _TAG_ORDER)
        if (tag >> _FORMAT_SHIFT) & _FORMAT_MASK != Link16WordFormat.Initial:
            raise ValueError('Link16 messages must start with an initial word')
        identifier = ((tag >> _LABEL_SHIFT) & _LABEL_MASK, (tag >> _SUBLABEL_SHIFT) & _SUBLABEL_MASK)
        message_type = cls._message_types.get(identifier)
        if message_type is None:
            raise ValueError(f'unsupported Link16 message: {identifier}')
        return message_type, cls.frame_type(message_type).decode_fields(payload)

    @staticmethod
    def encode(frame: Link16Frame) -> bytes:
        return _encode_structure(frame.header) + b''.join(_encode_word(word) for word in frame.words)

    @staticmethod
    def decode(payload: bytes) -> Link16Frame:
        if len(payload) < _HEADER_SIZE or (len(payload) - _HEADER_SIZE) % _WORD_SIZE:
            raise ValueError('Link16 frame must contain a 6-byte header and whole 10-byte J-words')
        header = Link16Header(payload[:_HEADER_SIZE])
        words = tuple(_decode_word(payload[offset:offset + _WORD_SIZE])
                      for offset in range(_HEADER_SIZE, len(payload), _WORD_SIZE))
        return Link16Frame(header, words)

    @staticmethod
    def encode_packet(packet: Link16SimulationPacket) -> bytes:
        return _encode_structure(packet.network_header) + Link16Codec.encode(packet.frame)

    @staticmethod
    def decode_packet(payload: bytes) -> Link16SimulationPacket:
        if len(payload) < _SIMULATION_HEADER_SIZE + _HEADER_SIZE:
            raise ValueError('Link16 simulation packet must contain its 20-byte network header and frame')
        header = Link16SimulationHeader(payload[:_SIMULATION_HEADER_SIZE])
        return Link16SimulationPacket(header, Link16Codec.decode(payload[_SIMULATION_HEADER_SIZE:]))


for _message_type in formats.packets.values():
    if _message_type.wire_message:
        Link16Codec._register_message(_message_type)
