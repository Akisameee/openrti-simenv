from enum import IntEnum
import xml.etree.ElementTree as ET
from typing import Type, Union, Any, TypeVar

from ..codec.common import EnumCodec
from ..xml_builder import FOMRegistry

T = TypeVar("T", bound="HLAIntEnumDataType")

class HLAIntEnumDataType(IntEnum):
    @classmethod
    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        cls._hla_codec = EnumCodec(cls)
        FOMRegistry.enums[cls.__name__] = cls

    @classmethod
    def encode(cls: Type[T], value: Union[T, int]) -> bytes:
        return cls._hla_codec.encode(value)

    @classmethod
    def decode(cls: Type[T], b: bytes) -> T:
        return cls._hla_codec.decode(b)
        
    @classmethod
    def fom_register(cls, root: ET.Element) -> None:
        node = ET.SubElement(root, "enumeratedData")
        ET.SubElement(node, "name").text = cls.__name__
        ET.SubElement(node, "representation").text = "HLAinteger32BE"
        for member in cls:
            enum_node = ET.SubElement(node, "enumerator")
            ET.SubElement(enum_node, "name").text = member.name
            ET.SubElement(enum_node, "value").text = str(member.value)
