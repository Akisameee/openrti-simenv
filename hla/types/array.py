import construct as cs
import xml.etree.ElementTree as ET
from typing import Type, Any, Dict, List, Optional

from .base import HLADataType, HLAPrimitiveDataType
from ..xml_builder import FOMRegistry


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

    def __class_getitem__(cls, item_type: Type[HLADataType]) -> Type[HLADataType]:
        name = f"{item_type.__name__}Array"
        if name not in FOMRegistry.arrays:
            array_type = type(name, (cls,), {
                "_construct": cs.PrefixedArray(cs.Int32sb, HLAArrayItem(item_type._construct)),
                "_item_type": item_type,
                "_container_type": list
            })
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
