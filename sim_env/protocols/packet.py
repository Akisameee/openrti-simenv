"""固定 Scapy 字段布局的 cbitstruct 编解码。"""

from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
import sys
from typing import Any

import cbitstruct
from scapy.fields import BitEnumField, BitField, Field, PacketField
from scapy.packet import Packet


@dataclass(frozen=True, slots=True)
class _FieldPlan:
    field: Field
    index: int
    children: dict[str, "_FieldPlan"] | None = None


@dataclass(frozen=True, slots=True)
class _Layout:
    codec: Any
    nodes: dict[str, _FieldPlan]
    names: tuple[str, ...]
    parts: tuple[tuple[int, ...], ...]
    bounds: tuple[tuple[int, int], ...]
    constants: tuple[tuple[int, int], ...]
    size: int
    encode_swaps: tuple[tuple[int, int], ...]
    decode_swaps: tuple[tuple[int, int], ...]
    wide: bool


def _swap_bytes(data: bytes, ranges: tuple[tuple[int, int], ...]) -> bytes:
    for start, end in ranges:
        data = data[:start] + data[start:end][::-1] + data[end:]
    return data


def _assign_fields(nodes: dict[str, _FieldPlan], supplied: Mapping, values: list) -> None:
    for name, value in supplied.items():
        if name not in nodes:
            raise ValueError(f'unknown field {name!r}')
        node = nodes[name]
        if node.children is None:
            values[node.index] = value
        else:
            if not isinstance(value, Mapping):
                raise TypeError(f'{name}: nested fields require a mapping')
            _assign_fields(node.children, value, values)


def _field_values(nodes: dict[str, _FieldPlan], values: tuple) -> dict:
    return {name: values[node.index] if node.children is None else _field_values(node.children, values)
            for name, node in nodes.items()}


def _child_packet(packet: Packet, node: _FieldPlan) -> Packet:
    value = packet.getfieldval(node.field.name)
    if type(value) is not node.field.cls or value.payload:
        raise ValueError(f'{node.field.name}: expected a standalone {node.field.cls.__name__}')
    return value


def _field_snapshot(packet: Packet, node: _FieldPlan):
    if node.children is None:
        return packet.getfieldval(node.field.name)
    child = _child_packet(packet, node)
    return child.raw_packet_cache, tuple(_field_snapshot(child, part) for part in node.children.values())


class FastPacket(Packet):
    """使用 cbitstruct 编解码固定整数及 PacketField 嵌套布局的 Scapy Packet。"""

    constant_fields: tuple[str, ...] = ()

    @classmethod
    @lru_cache(maxsize=None)
    def _layout(cls) -> _Layout:
        names, parts, bounds, formats, constants = [], [], [], [], []
        encode_swaps, decode_swaps = [], []
        offset = 0

        def visit(packet_type, prefix=(), default_packet=None, ancestors=()):
            nonlocal offset
            if packet_type in ancestors:
                raise ValueError('recursive PacketField layouts are unsupported')
            fields = tuple(packet_type.fields_desc)
            field_names = {field.name for field in fields}
            if not fields or len(field_names) != len(fields):
                raise ValueError('FastPacket requires nonempty fields_desc with unique names')
            if not set(packet_type.constant_fields) <= field_names:
                raise ValueError(f'{packet_type.__name__}: unknown constant field')
            start_byte = offset // 8
            encode_start, decode_start = len(encode_swaps), len(decode_swaps)
            nodes = {}
            for field in fields:
                path = prefix + (field.name,)
                name = '.'.join(path)
                index, field_offset = len(names), offset // 8
                if type(field) is PacketField:
                    default = field.default if default_packet is None else default_packet.getfieldval(field.name)
                    if offset % 8:
                        raise ValueError(f'{name}: nested packets must start on a byte boundary')
                    if not isinstance(field.cls, type) or not issubclass(field.cls, FastPacket):
                        raise TypeError(f'{name}: PacketField requires a fixed FastPacket class')
                    if default is not None and (type(default) is not field.cls or default.payload):
                        raise ValueError(f'{name}: invalid nested packet default')
                    if field.name in packet_type.constant_fields:
                        raise TypeError(f'{name}: constant fields must be integers')
                    children = visit(field.cls, path, default, ancestors + (packet_type,))
                    nodes[field.name] = _FieldPlan(field, index, children)
                    continue
                if field.islist or field.ismutable or field.holds_packets:
                    raise TypeError(f'{name}: FastPacket requires fixed integer or PacketField fields')
                if isinstance(field, (BitField, BitEnumField)):
                    if (type(field).getfield is not BitField.getfield
                            or type(field).addfield is not BitField.addfield):
                        raise TypeError(f'{name}: custom getfield/addfield cannot be compiled')
                    width, signed = field.size, False
                    if not isinstance(width, int) or width <= 0:
                        raise TypeError(f'{name}: field width must be a positive constant')
                    if field.rev:
                        if offset % 8 == 0 and field.tot_size > 1:
                            decode_swaps.append((field_offset, field_offset + field.tot_size))
                        if (offset + width) % 8 == 0 and field.end_tot_size > 1:
                            end = (offset + width) // 8
                            encode_swaps.append((end - field.end_tot_size, end))
                else:
                    if (type(field).getfield is not Field.getfield
                            or type(field).addfield is not Field.addfield
                            or len(field.fmt) != 2 or field.fmt[-1] not in 'bBhHiIlLqQnN'
                            or offset % 8):
                        raise TypeError(f'{name}: unsupported fixed integer field')
                    width, signed = field.struct.size * 8, field.fmt[-1].islower()
                    order = field.fmt[0]
                    if order == '<' or (order in '@=' and sys.byteorder == 'little'):
                        encode_swaps.append((field_offset, field_offset + width // 8))
                        decode_swaps.append((field_offset, field_offset + width // 8))
                chunks = tuple([64] * (width // 64) + ([width % 64] if width % 64 else []))
                if signed and len(chunks) != 1:
                    raise TypeError(f'{name}: signed fields wider than 64 bits are unsupported')
                names.append(name)
                parts.append(chunks)
                bounds.append((-(1 << (width - 1)), 1 << (width - 1)) if signed else (0, 1 << width))
                formats.extend(('s' if signed else 'u') + str(chunk) for chunk in chunks)
                if field.name in packet_type.constant_fields:
                    constant = field.i2m(default_packet, field.default)
                    if not isinstance(constant, int):
                        raise TypeError(f'{name}: constant fields require integer defaults')
                    constants.append((index, constant))
                offset += width
                nodes[field.name] = _FieldPlan(field, index)
            if offset % 8:
                raise ValueError('FastPacket fields must include padding to a whole number of bytes')
            for ranges in (encode_swaps[encode_start:], decode_swaps[decode_start:]):
                if any(not start_byte <= start < end <= offset // 8 for start, end in ranges):
                    raise ValueError('byte-order group extends outside its packet fields')
            return nodes

        nodes = visit(cls)
        size = offset // 8
        encode_order, decode_order = list(range(size)), list(range(size))
        for ranges, order in ((encode_swaps, encode_order), (decode_swaps, decode_order)):
            for start, end in ranges:
                order[start:end] = reversed(order[start:end])
        if [encode_order[index] for index in decode_order] != list(range(size)):
            raise ValueError('field byte-order groups are not reversible')
        return _Layout(cbitstruct.compile(''.join(formats)), nodes, tuple(names),
                       tuple(parts), tuple(bounds), tuple(constants), size,
                       tuple(encode_swaps), tuple(decode_swaps), any(len(part) > 1 for part in parts))

    @classmethod
    @lru_cache(maxsize=None)
    def _default_values(cls) -> tuple[int, ...]:
        """缓存定义中的默认机器值。"""
        def visit(packet_type, nodes, packet=None):
            if (packet is not None and packet.raw_packet_cache is not None
                    and packet.raw_packet_cache_fields is not None):
                if all(_field_snapshot(packet, nodes[name]) == value
                       for name, value in packet.raw_packet_cache_fields.items()):
                    return packet_type.unpack_fields(packet.raw_packet_cache)
            values = []
            for node in nodes.values():
                default = node.field.default if packet is None else packet.getfieldval(node.field.name)
                if node.children is None:
                    values.append(node.field.i2m(packet, default))
                else:
                    values.extend(visit(node.field.cls, node.children, default))
            return tuple(values)

        return visit(cls, cls._layout().nodes)

    @staticmethod
    def _check_constants(layout: _Layout, values: tuple) -> None:
        for index, expected in layout.constants:
            if values[index] != expected:
                raise ValueError(f'{layout.names[index]} must be {expected}, got {values[index]!r}')

    @classmethod
    def pack_fields(cls, *values: int) -> bytes:
        """按展开后的字段顺序编码原始整数，不执行实例钩子和字段值转换。"""
        layout = cls._layout()
        if len(values) != len(layout.names):
            raise ValueError(f'{cls.__name__} requires {len(layout.names)} field values')
        for index, (value, (minimum, maximum)) in enumerate(zip(values, layout.bounds)):
            if not isinstance(value, int) or not minimum <= value < maximum:
                width = sum(layout.parts[index])
                kind = 'unsigned' if minimum == 0 else 'signed'
                raise ValueError(f'{layout.names[index]}={value!r} does not fit a {kind} {width}-bit field')
        cls._check_constants(layout, values)
        if not layout.wide:
            encoded = layout.codec.pack(*values)
        else:
            expanded = []
            for value, chunks in zip(values, layout.parts):
                if len(chunks) == 1:
                    expanded.append(value)
                    continue
                remaining = sum(chunks)
                for width in chunks:
                    remaining -= width
                    expanded.append((value >> remaining) & ((1 << width) - 1))
            encoded = layout.codec.pack(*expanded)
        return _swap_bytes(encoded, layout.encode_swaps)

    @classmethod
    def unpack_fields(cls, payload: bytes) -> tuple[int, ...]:
        """解出展开后的原始整数；输入长度必须等于本层字段长度。"""
        layout = cls._layout()
        if len(payload) != layout.size:
            raise ValueError(f'{cls.__name__} expects {layout.size} bytes, got {len(payload)}')
        values = layout.codec.unpack(_swap_bytes(payload, layout.decode_swaps))
        if layout.wide:
            restored, index = [], 0
            for chunks in layout.parts:
                value = 0
                for width in chunks:
                    value = (value << width) | values[index]
                    index += 1
                restored.append(value)
            values = tuple(restored)
        cls._check_constants(layout, values)
        return values

    @classmethod
    def encode_fields(cls, **fields) -> bytes:
        """编码嵌套的原始字段映射；省略字段使用定义中的默认值。"""
        layout = cls._layout()
        values = list(cls._default_values())
        _assign_fields(layout.nodes, fields, values)
        return cls.pack_fields(*values)

    @classmethod
    def decode_fields(cls, payload: bytes) -> dict:
        """解码为嵌套的原始字段映射，不创建 Packet。"""
        return _field_values(cls._layout().nodes, cls.unpack_fields(payload))

    def self_build(self) -> bytes:
        layout = type(self)._layout()
        if self.raw_packet_cache is not None:
            if self.raw_packet_cache_fields is not None and all(
                    _field_snapshot(self, layout.nodes[name]) == value
                    for name, value in self.raw_packet_cache_fields.items()):
                return self.raw_packet_cache
            self.raw_packet_cache = None
            self.raw_packet_cache_fields = None
            self.wirelen = None
        values = []
        for node in layout.nodes.values():
            if node.children is None:
                values.append(node.field.i2m(self, self.getfieldval(node.field.name)))
            else:
                child = _child_packet(self, node)
                encoded = node.field.i2m(self, child)
                values.extend(node.field.cls.unpack_fields(encoded))
        return type(self).pack_fields(*values)

    def do_dissect(self, payload: bytes) -> bytes:
        layout = type(self)._layout()
        values = type(self).unpack_fields(payload[:layout.size])
        for node in layout.nodes.values():
            if node.children is None:
                raw = values[node.index]
            else:
                child_type = node.field.cls
                count = len(child_type._layout().names)
                raw = child_type.pack_fields(*values[node.index:node.index + count])
            self.fields[node.field.name] = node.field.m2i(self, raw)
        self.raw_packet_cache = payload[:layout.size]
        self.raw_packet_cache_fields = {
            name: _field_snapshot(self, node) for name, node in layout.nodes.items()
        }
        self.explicit = 1
        return payload[layout.size:]
