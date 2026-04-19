from rti1516e import (
    RTIambassador,
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
)
import construct as cs
import xml.etree.ElementTree as ET
from typing import Dict, Optional, Set, Tuple, List, Any, ClassVar, Type, TypeVar

from .base import HLABaseModel
from .types import HLADataType
from .annotation import HLARecordAnnotation, HLARecordFieldAnnotation
from .xml_builder import FOMRegistry
    

class RecordStructAdapter(cs.Adapter):
    def __init__(self, subcon, model_cls: Type[HLABaseModel]):
        super().__init__(subcon)
        self.model_cls = model_cls

    def _encode(self, obj: HLABaseModel, context, path) -> Dict[str, Any]:
        return obj.model_dump_hla()

    def _decode(self, obj: Dict[str, Any], context: Dict[str, Any], path) -> Dict[str, Any]:
        target: Optional[HLABaseModel] = context.get("target")
        if target is not None:
            for name, value in obj.items():
                target.set_attr_fast(name, value)
            return target
        else:
            return self.model_cls(**obj)
    

class HLAFixedRecord(HLABaseModel):
    __hla_meta__: ClassVar[HLARecordAnnotation]
    __hla_attr_metas__: ClassVar[Dict[str, HLARecordFieldAnnotation]]
    _handle: ClassVar[Optional[AttributeHandle]] = None
    _construct: cs.Construct

    @classmethod
    def __pydantic_init_subclass__(cls: Type["HLAFixedRecord"], **kwargs: Any):
        super().__pydantic_init_subclass__(**kwargs)
        fields = []
        for field_name, meta_field in cls.__hla_attr_metas__.items():
            if isinstance(meta_field.data_type, HLADataType):
                fields.append(field_name / meta_field.data_type._construct)
        cls._construct = RecordStructAdapter(cs.Struct(*fields), cls).compile()
        FOMRegistry.records[cls.__name__] = cls
    
    @classmethod
    def encode(cls, model: "HLAFixedRecord") -> bytes:
        return cls._construct.build(model)

    @classmethod
    def decode(cls, b: bytes, target: "HLAFixedRecord" = None) -> "HLAFixedRecord":
        return cls._construct.parse(b, target=target)

    @classmethod
    def fom_register(
        cls: Type["HLAFixedRecord"],
        root: ET.Element
    ) -> None:
        node = ET.SubElement(root, "fixedRecord")
        ET.SubElement(node, "name").text = cls.__name__
        ET.SubElement(node, "encoding").text = cls.__hla_meta__.encoding
        for name, meta_field in cls.__hla_attr_metas__.items():
            attr = ET.SubElement(node, "field")
            ET.SubElement(attr, "name").text = name
            ET.SubElement(attr, "dataType").text = meta_field.data_type.__name__
            if meta_field.semantics:
                ET.SubElement(attr, "semantics").text = meta_field.semantics

    @classmethod
    def rti_register(
        cls: Type["HLAFixedRecord"],
        rti: RTIambassador,
        object_cls_handle: ObjectClassHandle
    ) -> AttributeHandle:
        cls._handle = rti.getAttributeHandle(object_cls_handle, cls.__name__)
        return cls._handle
    