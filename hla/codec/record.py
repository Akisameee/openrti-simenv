import struct
from typing import Any, List, Optional, Tuple, Type

from .base import HLACodec


def can_fast_construct(record_type: Type[Any]) -> bool:
    model_fields = set(getattr(record_type, "model_fields", {}))
    hla_fields = set(getattr(record_type, "__hla_attr_metas__", {}))
    return (
        not bool(getattr(record_type, "__private_attributes__", None))
        and model_fields <= hla_fields
    )


class FlatRecordCodec(HLACodec):
    def __init__(self, record_type: Type[Any], fields: List[Tuple[str, HLACodec]]) -> None:
        self.record_type = record_type
        self.fields = fields
        self.fast_construct = can_fast_construct(record_type)
        self.fmt = "".join(field_codec.fmt for _, field_codec in fields)
        self.struct = struct.Struct(">" + self.fmt)
        self.fixed_size = self.struct.size

    def encode(self, value: Any) -> bytes:
        values = []
        self.append_wire_values(value, values)
        return self.struct.pack(*values)

    def decode_from(self, b: bytes, offset: int = 0, target: Any = None) -> Tuple[Any, int]:
        wire_values = self.struct.unpack_from(b, offset)
        value, _ = self.decode_wire_values(wire_values, 0, target)
        return value, offset + self.struct.size

    def append_wire_values(self, value: Any, values: List[Any]) -> None:
        for field_name, field_codec in self.fields:
            field_codec.append_wire_values(getattr(value, field_name), values)

    def decode_wire_values(self, wire_values: Tuple[Any, ...], index: int, target: Any = None) -> Tuple[Any, int]:
        values = {}
        for field_name, field_codec in self.fields:
            field_target = getattr(target, field_name, None) if target is not None else None
            value, index = field_codec.decode_wire_values(wire_values, index, field_target)
            if target is None:
                values[field_name] = value
            elif field_target is None or value is not field_target:
                target.set_attr_fast(field_name, value)

        if target is not None:
            return target, index
        if self.fast_construct:
            return self.record_type.model_construct_fast(**values), index
        return self.record_type(**values), index


class FixedBlockSegment:
    def __init__(self, fields: List[Tuple[str, HLACodec]]) -> None:
        self.fields = fields
        self.struct = struct.Struct(">" + "".join(field_codec.fmt for _, field_codec in fields))

    def encode(self, value: Any) -> bytes:
        values = []
        for field_name, field_codec in self.fields:
            field_codec.append_wire_values(getattr(value, field_name), values)
        return self.struct.pack(*values)

    def decode_into(
        self,
        b: bytes,
        offset: int,
        target: Any,
        values: Optional[dict],
    ) -> int:
        wire_values = self.struct.unpack_from(b, offset)
        index = 0
        for field_name, field_codec in self.fields:
            field_target = getattr(target, field_name, None) if target is not None else None
            value, index = field_codec.decode_wire_values(wire_values, index, field_target)
            if target is None:
                values[field_name] = value
            elif field_target is None or value is not field_target:
                target.set_attr_fast(field_name, value)
        return offset + self.struct.size


class DynamicFieldSegment:
    def __init__(self, field_name: str, field_codec: HLACodec) -> None:
        self.field_name = field_name
        self.field_codec = field_codec

    def encode(self, value: Any) -> bytes:
        return self.field_codec.encode(getattr(value, self.field_name))

    def decode_into(
        self,
        b: bytes,
        offset: int,
        target: Any,
        values: Optional[dict],
    ) -> int:
        field_target = getattr(target, self.field_name, None) if target is not None else None
        value, offset = self.field_codec.decode_from(b, offset, field_target)
        if target is None:
            values[self.field_name] = value
        elif field_target is None or value is not field_target:
            target.set_attr_fast(self.field_name, value)
        return offset


class RecordCodec(HLACodec):
    def __init__(self, record_type: Type[Any], fields: List[Tuple[str, HLACodec]]) -> None:
        self.record_type = record_type
        self.fields = fields
        self.fast_construct = can_fast_construct(record_type)
        self.segments = self._compile_segments(fields)

    @staticmethod
    def _compile_segments(fields: List[Tuple[str, HLACodec]]) -> List[Any]:
        segments = []
        fixed_fields = []
        for field_name, field_codec in fields:
            if field_codec.fixed_size is not None:
                fixed_fields.append((field_name, field_codec))
                continue
            if fixed_fields:
                segments.append(FixedBlockSegment(fixed_fields))
                fixed_fields = []
            segments.append(DynamicFieldSegment(field_name, field_codec))
        if fixed_fields:
            segments.append(FixedBlockSegment(fixed_fields))
        return segments

    def encode(self, value: Any) -> bytes:
        return b"".join(segment.encode(value) for segment in self.segments)

    def decode_from(self, b: bytes, offset: int = 0, target: Any = None) -> Tuple[Any, int]:
        values = None if target is not None else {}
        for segment in self.segments:
            offset = segment.decode_into(b, offset, target, values)
        if target is not None:
            return target, offset
        if self.fast_construct:
            return self.record_type.model_construct_fast(**values), offset
        return self.record_type(**values), offset
