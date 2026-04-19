import construct as cs
import xml.etree.ElementTree as ET
from typing import Type, Any, Dict, List, Optional, Union, Tuple, Protocol

from .base import HLADataType, HLAPrimitiveDataType
from ..xml_builder import FOMRegistry


class HLAArrayContainer(Protocol):
    _construct: cs.Construct
    @classmethod
    def decode(cls, b: bytes, target: Optional[List[Any]] = None) -> List[Any]: ...


class HLAArrayItem(cs.Subconstruct):
    def _parse(self, stream, context: cs.Container, path):
        target_list = context._.get("target")
        idx = context.get("_index")
        context_copy = context.copy()
        if isinstance(target_list, list) and idx is not None and idx < len(target_list):
            context_copy["target"] = target_list[idx]
        return self.subcon._parse(stream, cs.Container(**context_copy), path)

    def _build(self, obj, stream, context: cs.Container, path):
        return self.subcon._build(obj, stream, context, path)


class HLAvariableArray(HLAPrimitiveDataType):
    _construct: cs.Construct
    _item_type: Type[HLADataType]
    _container_type: Type[List]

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
                "_construct": cs.PrefixedArray(cs.Int32sb, HLAArrayItem(item_type._construct)),
                "_item_type": item_type,
                "_container_type": container_type or list,
                "decode": getattr(container_type, "decode", classmethod(cls.decode.__func__))
                    if container_type else classmethod(cls.decode.__func__)
            })
            if container_type is not None and container_type is not list:
                container_type._construct = array_type._construct
            FOMRegistry.arrays[array_type.__name__] = array_type
            return array_type
        else:
            return FOMRegistry.arrays[name]
        
    @classmethod
    def decode(cls, b: bytes, target: Optional[List[Any]] = None) -> List[Any]:
        value = cls._construct.parse(b, target=target)
        if cls._container_type:
            return cls._container_type(value)
        else:
            return value
    
    @classmethod
    def fom_register(cls: Type["HLAvariableArray"], root: ET.Element) -> None:
        node = ET.SubElement(root, "arrayData")
        ET.SubElement(node, "name").text = cls.__name__
        ET.SubElement(node, "dataType").text = cls._item_type.__name__
        ET.SubElement(node, "cardinality").text = "Dynamic"
        ET.SubElement(node, "encoding").text = "HLAvariableArray"
