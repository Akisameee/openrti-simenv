from rti1516e import (
    RTIambassador,
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
)
import xml.etree.ElementTree as ET
from typing import Dict, Optional, Set, Tuple, List, Any, ClassVar, Type, Union

from .base import HLABaseModel
from .types import HLADataType
from .annotation import HLAObjectClassMetaField, HLAAttributeMetaField
from .xml_builder import FOMRegistry


class HLAObject(HLABaseModel):
    __hla_meta__: ClassVar[HLAObjectClassMetaField]
    __hla_attr_metas__: ClassVar[Dict[str, HLAAttributeMetaField]]
    _handle: ClassVar[Optional[ObjectClassHandle]] = None
    _attrs_to_handles: ClassVar[Dict[str, AttributeHandle]] = {}
    _handles_to_attrs: ClassVar[Dict[AttributeHandle, str]] = {}
    _attr_data_types: ClassVar[Dict[str, HLADataType]] = {}
    _instance_handle: Optional[ObjectInstanceHandle] = None

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs):
        super().__pydantic_init_subclass__(**kwargs)
        FOMRegistry.objects[cls.__name__] = cls
    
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
            cls._attrs_to_handles[name] = rti.getAttributeHandle(cls._handle, name)
            cls._handles_to_attrs[cls._attrs_to_handles[name]] = name
            cls._attr_data_types[name] = cls.__hla_attr_metas__[name].data_type
        return cls._handle
    
    def encode(
        self: "HLAObject",
        attributes: Set[str]
    ) -> Dict[AttributeHandle, bytes]:
        return {
            self._attrs_to_handles[attr]: self._attr_data_types[attr].encode(getattr(self, attr))
            for attr in attributes if hasattr(self, attr) and getattr(self, attr) is not None
        }
    
    def decode(
        self: "HLAObject",
        attribute_values: Dict[AttributeHandle, bytes]
    ) -> None:
        for attr_handle, value in attribute_values.items():
            attr_name = self._handles_to_attrs.get(attr_handle)
            if attr_name is not None:
                self.set_attr_fast(attr_name, self._attr_data_types[attr_name].decode(value))
    
    @classmethod
    def from_attrs(
        cls: Type["HLAObject"],
        attributes: Dict[AttributeHandle, bytes],
        handle: Optional[ObjectInstanceHandle]
    ) -> "HLAObject":
        instance: "HLAObject" = cls.__new__(cls)
        instance._instance_handle = handle
        print(instance, attributes)
        instance.decode(attributes)
        return instance

    def sync_attrs(
        self,
        rti: RTIambassador,
        attributes: Union[str, Set[str]],
        target_time: Optional[float] = None
    ) -> None:
        if isinstance(attributes, str) and attributes == "*":
            attributes = set(self.__hla_attr_metas__.keys())
        if target_time is None:
            rti.updateAttributeValues(
                self._instance_handle,
                self.encode(attributes),
                b""
            )
        else:
            rti.updateAttributeValues(
                self._instance_handle,
                self.encode(attributes),
                b"",
                target_time
            )