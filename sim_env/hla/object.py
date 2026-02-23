from rti1516e import (
    RTIambassador,
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
)
import xml.etree.ElementTree as ET
from typing import Dict, Optional, Set, Tuple, List, Any, ClassVar, Type, TypeVar

from .base import HLABaseModel
from .annotation import HLAObjectClassMetaField, HLAAttributeMetaField
from .xml_builder import FOMRegistry


class HLAObject(HLABaseModel):
    __hla_meta__: ClassVar[HLAObjectClassMetaField]
    __hla_attr_metas__: ClassVar[Dict[str, HLAAttributeMetaField]]
    _handle: ClassVar[Optional[ObjectClassHandle]] = None
    _attr_handles: ClassVar[Dict[str, AttributeHandle]] = {}
    _instance_handle: Optional[ObjectInstanceHandle] = None

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs):
        FOMRegistry.objects[cls.__name__] = cls
        return super().__pydantic_init_subclass__(**kwargs)
    
    @classmethod
    def fom_register(
        cls: Type["HLAObject"],
        root: ET.Element
    ) -> None:
        node = ET.SubElement(root, "objectClass")
        ET.SubElement(node, "name").text = cls.__name__
        for name, meta_field in cls.__hla_attr_metas__.items():
            attr = ET.SubElement(node, "attribute")
            ET.SubElement(attr, "name").text = name
            ET.SubElement(attr, "dataType").text = meta_field.data_type.__name__
            ET.SubElement(attr, "updateType").text = meta_field.update_type
            ET.SubElement(attr, "ownership").text = meta_field.ownership
            ET.SubElement(attr, "sharing").text = meta_field.sharing
            ET.SubElement(attr, "dimensions").text = meta_field.dimensions
            ET.SubElement(attr, "transportation").text = meta_field.transportation
            ET.SubElement(attr, "order").text = meta_field.order
            ET.SubElement(attr, "semantics").text = meta_field.sementics

    @classmethod
    def rti_register(
        cls: Type["HLAObject"],
        rti: RTIambassador
    ) -> ObjectClassHandle:
        cls._handle = rti.getObjectClassHandle(cls.__name__)
        for name in cls.__pydantic_fields__:
            cls._attr_handles[name] = rti.getAttributeHandle(cls._handle, name)
        return cls._handle

    def update_attrs(
        self,
        rti: RTIambassador,
        attributes: Dict[AttributeHandle, bytes],
        target_time: Optional[float] = None
    ) -> None:
        if target_time is None:
            rti.updateAttributeValues(
                self._instance_handle,
                attributes,
                b""
            )
        else:
            rti.updateAttributeValues(
                self._instance_handle,
                attributes,
                b"",
                target_time
            )