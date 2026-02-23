from typing import Type, Union, Dict, Any, TypeVar
from enum import IntEnum

from .primitive import (
    HLAPrimitiveDataType,
    HLAinteger32BE,
)
from ..xml_builder import FOMRegistry

T = TypeVar("T", bound="HLAIntEnumDataType")

class HLAIntEnumDataType(IntEnum):
    @classmethod
    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        FOMRegistry.enums[cls.__name__] = cls

    @classmethod
    def encode(cls: Type[T], value: Union[T, int]) -> bytes:
        value = value.value if isinstance(value, cls) else value
        return HLAinteger32BE.encode(value)

    @classmethod
    def decode(cls: Type[T], b: bytes) -> T:
        raw_val = HLAinteger32BE.decode(b)
        try:
            return cls(raw_val)
        except ValueError:
            raise ValueError(f"{raw_val} is not a valid value for {cls.__name__}")