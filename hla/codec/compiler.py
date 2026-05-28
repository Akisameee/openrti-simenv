from enum import IntEnum
from typing import List, Tuple, Type, cast

from .array import VariableArrayCodec
from .base import EnumCodec, HLACodec
from .record import FixedRecordCodec, FlatRecordCodec, VariantRecordCodec, WireValueCodec
from ..annotation import HLAVariantRecordAnnotation
from ..types.array import HLAvariableArray
from ..types.base import HLADataType, HLAPrimitiveDataType

HLADataTypeClass = Type[HLADataType]


def compile_codec(data_type: HLADataTypeClass) -> HLACodec:
    if not isinstance(data_type, type):
        raise TypeError(f"HLA data type must be a type, got {data_type!r}")
    if not isinstance(data_type, HLADataType):
        raise TypeError(f"unsupported HLA data type: {data_type}")

    if isinstance(data_type, type) and issubclass(data_type, HLAPrimitiveDataType):
        codec = data_type.__dict__.get("_hla_codec")
        if codec is None:
            raise TypeError(f"primitive HLA data type has no codec: {data_type}")
        return codec

    codec = data_type.__dict__.get("_hla_codec")
    if codec is not None:
        return codec

    codec = _compile_codec(data_type)
    data_type._hla_codec = codec
    return codec


def _is_hla_enum_type(data_type: HLADataTypeClass) -> bool:
    return issubclass(data_type, IntEnum) and "_hla_codec" in data_type.__dict__


def _compile_codec(data_type: HLADataTypeClass) -> HLACodec:
    if _is_hla_enum_type(data_type):
        return EnumCodec(data_type)

    if issubclass(data_type, HLAvariableArray):
        item_type = getattr(data_type, "_item_type", None)
        if item_type is None:
            raise TypeError(f"variable array HLA data type has no item type: {data_type}")
        if not isinstance(item_type, HLADataType):
            raise TypeError(f"variable array item is not an HLA data type: {item_type}")
        item_codec = compile_codec(data_type._item_type)
        return VariableArrayCodec(data_type, item_codec)

    variant_meta = getattr(data_type, "__hla_meta__", None)
    if isinstance(variant_meta, HLAVariantRecordAnnotation):
        alternatives = {
            discriminant: compile_codec(alternative.data_type)
            for discriminant, alternative in data_type.__hla_alternatives__.items()
        }
        return VariantRecordCodec(
            data_type,
            compile_codec(variant_meta.data_type),
            alternatives,
        )

    attr_metas = getattr(data_type, "__hla_attr_metas__", None)
    if attr_metas is not None:
        fields = [
            (field_name, compile_codec(meta.data_type))
            for field_name, meta in attr_metas.items()
        ]
        if all(field_codec.fixed_size is not None for _, field_codec in fields):
            return FlatRecordCodec(
                data_type,
                cast(List[Tuple[str, WireValueCodec]], fields),
            )
        return FixedRecordCodec(data_type, fields)

    raise TypeError(f"unsupported HLA codec type: {data_type}")
