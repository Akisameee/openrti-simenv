import xml.etree.ElementTree as ET
from typing import Type, Any, List, Optional, Union, Tuple, Protocol

from .common import HLADataType
from ..codec.common import HLACodec
from ..xml_builder import FOMRegistry


class HLAArrayContainer(Protocol):
    _hla_codec: HLACodec
    @classmethod
    def decode(cls, b: bytes, target: Optional[List[Any]] = None) -> List[Any]: ...


class HLAvariableArray:
    _item_type: Type[HLADataType]
    _container_type: Type[List]
    _hla_codec: HLACodec

    def __class_getitem__(
        cls,
        key: Union[
            Type[HLADataType],
            Tuple[Type[HLADataType], HLAArrayContainer]
        ]
    ) -> Type[HLADataType]:
        if isinstance(key, tuple): item_type, container_type = key
        else: item_type, container_type = key, None

        name = f"{item_type.__name__}Array"
        if name not in FOMRegistry.arrays:
            array_type = type(name, (cls,), {
                "_item_type": item_type,
                "_container_type": container_type or list,
                "decode": getattr(container_type, "decode", classmethod(cls.decode.__func__))
                    if container_type else classmethod(cls.decode.__func__)
            })
            from ..codec.compiler import compile_codec

            array_type._hla_codec = compile_codec(array_type)
            if container_type is not None and container_type is not list:
                container_type._hla_codec = array_type._hla_codec
            FOMRegistry.arrays[array_type.__name__] = array_type
            return array_type
        else:
            return FOMRegistry.arrays[name]

    @classmethod
    def encode(cls, value: List[Any]) -> bytes:
        return cls._hla_codec.encode(value)
        
    @classmethod
    def decode(cls, b: bytes, target: Optional[List[Any]] = None) -> List[Any]:
        return cls._hla_codec.decode(b, target=target)
    
    @classmethod
    def fom_register(cls: Type["HLAvariableArray"], root: ET.Element) -> None:
        node = ET.SubElement(root, "arrayData")
        ET.SubElement(node, "name").text = cls.__name__
        ET.SubElement(node, "dataType").text = cls._item_type.__name__
        ET.SubElement(node, "cardinality").text = "Dynamic"
        ET.SubElement(node, "encoding").text = "HLAvariableArray"
