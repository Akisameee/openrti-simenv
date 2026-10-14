import struct
from enum import IntEnum
from typing import TYPE_CHECKING, Any, List, Mapping, Optional, Protocol, Tuple, Type, TypeAlias, cast

from ..common import HLABaseModel
from .common import HLACodec

if TYPE_CHECKING:
    from ..record import HLAFixedRecord
    from ..record import HLAVariantRecord


VariantDiscriminant: TypeAlias = int | IntEnum


class WireValueCodec(Protocol):
    fixed_size: int
    fmt: str

    def append_wire_values(self, value: object, values: List[object]) -> None: ...

    def decode_wire_values(
        self,
        values: Tuple[object, ...],
        index: int,
        target: Optional[HLABaseModel] = None,
    ) -> Tuple[object, int]: ...


class RecordSegment(Protocol):
    def encode(self, value: "HLAFixedRecord") -> bytes: ...

    def decode_into(
        self,
        b: bytes,
        offset: int,
        target: Optional["HLAFixedRecord"],
        values: Optional[dict[str, object]],
    ) -> int: ...


def can_fast_construct(record_type: Type["HLAFixedRecord"]) -> bool:
    model_fields = set(getattr(record_type, "model_fields", {}))
    hla_fields = set(getattr(record_type, "__hla_attr_metas__", {}))
    return (
        not bool(getattr(record_type, "__private_attributes__", None))
        and model_fields <= hla_fields
    )


class FlatRecordCodec(HLACodec):
    def __init__(self, record_type: Type["HLAFixedRecord"], fields: List[Tuple[str, WireValueCodec]]) -> None:
        self.record_type = record_type
        self.fields = fields
        self.fast_construct = can_fast_construct(record_type)
        self.fmt = "".join(field_codec.fmt for _, field_codec in fields)
        self.struct = struct.Struct(">" + self.fmt)
        self.fixed_size = self.struct.size

    def encode(self, value: "HLAFixedRecord") -> bytes:
        values: List[object] = []
        self.append_wire_values(value, values)
        return self.struct.pack(*values)

    def decode_from(
        self,
        b: bytes,
        offset: int = 0,
        target: Optional["HLAFixedRecord"] = None,
    ) -> Tuple["HLAFixedRecord", int]:
        wire_values = self.struct.unpack_from(b, offset)
        value, _ = self.decode_wire_values(wire_values, 0, target)
        return value, offset + self.struct.size

    def append_wire_values(self, value: object, values: List[object]) -> None:
        for field_name, field_codec in self.fields:
            field_codec.append_wire_values(value.__dict__[field_name], values)

    def decode_wire_values(
        self,
        wire_values: Tuple[object, ...],
        index: int,
        target: Optional[HLABaseModel] = None,
    ) -> Tuple[object, int]:
        values = {}
        for field_name, field_codec in self.fields:
            field_target = target.__dict__.get(field_name) if target is not None else None
            if not isinstance(field_target, HLABaseModel):
                field_target = None
            value, index = field_codec.decode_wire_values(wire_values, index, field_target)
            if target is None:
                values[field_name] = value
            elif field_target is None or value is not field_target:
                cast("HLAFixedRecord", target).set_attr_fast(field_name, value)

        if target is not None:
            return target, index
        if self.fast_construct:
            return self.record_type.model_construct_fast(**values), index
        return self.record_type(**values), index


class FixedBlockSegment:
    def __init__(self, fields: List[Tuple[str, WireValueCodec]]) -> None:
        self.fields = fields
        self.struct = struct.Struct(">" + "".join(field_codec.fmt for _, field_codec in fields))

    def encode(self, value: "HLAFixedRecord") -> bytes:
        values: List[object] = []
        for field_name, field_codec in self.fields:
            field_codec.append_wire_values(value.__dict__[field_name], values)
        return self.struct.pack(*values)

    def decode_into(
        self,
        b: bytes,
        offset: int,
        target: Optional["HLAFixedRecord"],
        values: Optional[dict[str, object]],
    ) -> int:
        wire_values = self.struct.unpack_from(b, offset)
        index = 0
        if target is None:
            if values is None:
                raise ValueError("decode values are required when target is None")
            for field_name, field_codec in self.fields:
                value, index = field_codec.decode_wire_values(wire_values, index)
                values[field_name] = value
        else:
            for field_name, field_codec in self.fields:
                field_target = target.__dict__.get(field_name)
                if not isinstance(field_target, HLABaseModel):
                    field_target = None
                value, index = field_codec.decode_wire_values(wire_values, index, field_target)
                if field_target is None or value is not field_target:
                    target.set_attr_fast(field_name, value)
        return offset + self.struct.size


class DynamicFieldSegment:
    def __init__(self, field_name: str, field_codec: HLACodec) -> None:
        self.field_name = field_name
        self.field_codec = field_codec

    def encode(self, value: "HLAFixedRecord") -> bytes:
        return self.field_codec.encode(value.__dict__[self.field_name])

    def decode_into(
        self,
        b: bytes,
        offset: int,
        target: Optional["HLAFixedRecord"],
        values: Optional[dict[str, object]],
    ) -> int:
        field_target = target.__dict__.get(self.field_name) if target is not None else None
        value, offset = self.field_codec.decode_from(b, offset, field_target)
        if target is None:
            if values is None:
                raise ValueError("decode values are required when target is None")
            values[self.field_name] = value
        elif field_target is None or value is not field_target:
            target.set_attr_fast(self.field_name, value)
        return offset


class FixedRecordCodec(HLACodec):
    def __init__(self, record_type: Type["HLAFixedRecord"], fields: List[Tuple[str, HLACodec]]) -> None:
        self.record_type = record_type
        self.fields = fields
        self.fast_construct = can_fast_construct(record_type)
        self.segments = self._compile_segments(fields)

    @staticmethod
    def _compile_segments(fields: List[Tuple[str, HLACodec]]) -> List[RecordSegment]:
        segments: List[RecordSegment] = []
        fixed_fields: List[Tuple[str, WireValueCodec]] = []
        for field_name, field_codec in fields:
            if field_codec.fixed_size is not None:
                fixed_fields.append((field_name, cast(WireValueCodec, field_codec)))
                continue
            if fixed_fields:
                segments.append(FixedBlockSegment(fixed_fields))
                fixed_fields = []
            segments.append(DynamicFieldSegment(field_name, field_codec))
        if fixed_fields:
            segments.append(FixedBlockSegment(fixed_fields))
        return segments

    def encode(self, value: "HLAFixedRecord") -> bytes:
        return b"".join(segment.encode(value) for segment in self.segments)

    def decode_from(
        self,
        b: bytes,
        offset: int = 0,
        target: Optional["HLAFixedRecord"] = None,
    ) -> Tuple["HLAFixedRecord", int]:
        values = None if target is not None else {}
        for segment in self.segments:
            offset = segment.decode_into(b, offset, target, values)
        if target is not None:
            return target, offset
        if self.fast_construct:
            return self.record_type.model_construct_fast(**values), offset
        return self.record_type(**values), offset


class VariantRecordCodec(HLACodec):
    def __init__(
        self,
        record_type: Type["HLAVariantRecord"],
        discriminant_codec: HLACodec,
        alternatives: Mapping[VariantDiscriminant, HLACodec],
    ) -> None:
        self.record_type = record_type
        self.discriminant_codec = discriminant_codec
        self.alternatives = dict(alternatives)

    def _get_alternative_codec(self, discriminant: VariantDiscriminant) -> HLACodec:
        codec = self.alternatives.get(discriminant)
        if codec is not None:
            return codec
        if isinstance(discriminant, IntEnum):
            codec = self.alternatives.get(int(discriminant))
            if codec is not None:
                return codec
        raise ValueError(f"unsupported variant discriminant: {discriminant!r}")

    def encode(self, value: "HLAVariantRecord") -> bytes:
        discriminant = value.__dict__["discriminant"]
        codec = self._get_alternative_codec(discriminant)
        return self.discriminant_codec.encode(discriminant) + codec.encode(value.__dict__["value"])

    def decode_from(
        self,
        b: bytes,
        offset: int = 0,
        target: Optional["HLAVariantRecord"] = None,
    ) -> Tuple["HLAVariantRecord", int]:
        discriminant, offset = self.discriminant_codec.decode_from(b, offset)
        codec = self._get_alternative_codec(discriminant)
        value_target = target.__dict__.get("value") if target else None
        variant_value, offset = codec.decode_from(b, offset, value_target)
        if target is not None:
            target.set_attr_fast("discriminant", discriminant)
            target.set_attr_fast("value", variant_value)
            return target, offset
        return self.record_type.model_construct_fast(
            discriminant=discriminant,
            value=variant_value,
        ), offset
