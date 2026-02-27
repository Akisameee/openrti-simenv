from rti1516e import (
    RTIambassador,
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
)
import xml.etree.ElementTree as ET
from typing import Dict, Optional, Set, Tuple, List, Any, ClassVar, Type, Union, TypeVar, Protocol, runtime_checkable


from .base import HLABaseModel
from .types import HLADataType
from .annotation import HLAObjectClassMetaField, HLAAttributeMetaField
from .record import HLAFixedRecord
from .xml_builder import FOMRegistry


T = TypeVar("T") 

@runtime_checkable
class HLAObjectHandler(Protocol[T]):
    def __getitem__(self, key: ObjectInstanceHandle) -> Optional[T]: ...
    def __setitem__(self, key: ObjectInstanceHandle, value: Optional[T]) -> None: ...
    def __contains__(self, key: object) -> bool: ...
    def __delitem__(self, key: ObjectInstanceHandle) -> None: ...
    def on_discover(self, handle: ObjectInstanceHandle, name: str): ...
    def on_remove(self, handle: ObjectInstanceHandle): ...
    def on_reflect(self, handle: ObjectInstanceHandle, attr_values: Dict[AttributeHandle, bytes]): ...


class HLAObject(HLABaseModel):
    __hla_meta__: ClassVar[HLAObjectClassMetaField]
    __hla_attr_metas__: ClassVar[Dict[str, HLAAttributeMetaField]]

    _handle: ClassVar[Optional[ObjectClassHandle]] = None
    _instance_handle: Optional[ObjectInstanceHandle] = None
    _attrs_to_handles: ClassVar[Dict[str, AttributeHandle]] = {}
    _handles_to_attrs: ClassVar[Dict[AttributeHandle, str]] = {}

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
    def _attr_names_to_handles(
        cls,
        attr_names: Union[str, Set[str]]
    ) -> Set[AttributeHandle]:
        if isinstance(attr_names, str):
            if attr_names == '*':
                return set(cls._attrs_to_handles.values())
            else:
                return set(cls._attrs_to_handles[attr_names])
        else:
            return set(
                handle for name, handle in cls._attrs_to_handles.items()
                if name in attr_names
            )

    @classmethod
    def rti_register_class(
        cls: Type["HLAObject"],
        rti: RTIambassador,
        publish_attributes: Optional[Union[str, Set[str]]] = None,
        subscribe_attributes: Optional[Union[str, Set[str]]] = None
    ) -> ObjectClassHandle:
        cls._handle = rti.getObjectClassHandle(cls.__name__)
        for name in cls.__hla_attr_metas__:
            cls._attrs_to_handles[name] = rti.getAttributeHandle(cls._handle, name)
            cls._handles_to_attrs[cls._attrs_to_handles[name]] = name
        
        if publish_attributes:
            publish_attributes = cls._attr_names_to_handles(publish_attributes)
            rti.publishObjectClassAttributes(cls._handle, publish_attributes)
        if subscribe_attributes:
            subscribe_attributes = cls._attr_names_to_handles(subscribe_attributes)
            rti.subscribeObjectClassAttributes(cls._handle, subscribe_attributes)
        return cls._handle
    
    def _encode_attr(self, name: str) -> bytes:
        return self.__hla_attr_metas__[name].data_type.encode(getattr(self, name))
    
    def _decode_attr(self, name: str, b: bytes) -> None:
        data_type = self.__hla_attr_metas__[name].data_type
        if issubclass(data_type, HLAFixedRecord):
            value = getattr(self, name) if hasattr(self, name) else None
            if value is None:
                self.set_attr_fast(name, data_type.decode(b))
            else:
                data_type.decode(b, value)
        else:
            self.set_attr_fast(name, data_type.decode(b))
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
    
    def rti_register_instance(
        self,
        rti: RTIambassador
    ) -> ObjectInstanceHandle:
        self._instance_handle = rti.registerObjectInstance(self._handle)
        return self._instance_handle
    
    def encode(
        self: "HLAObject",
        attributes: Union[str, Set[str], Set[AttributeHandle]]
    ) -> Dict[AttributeHandle, bytes]:
        if isinstance(attributes, str):
            if attributes == "*":
                attributes = set(self.__hla_attr_metas__.keys())
            else:
                attributes = {attributes}
        if isinstance(attributes, set) and all(isinstance(attr, AttributeHandle) for attr in attributes):
            attributes = {self._handles_to_attrs[attr] for attr in attributes}
        return {
            self._attrs_to_handles[attr]: self._encode_attr(attr)
            for attr in attributes if hasattr(self, attr) and getattr(self, attr) is not None
        }
    
    def decode(
        self: "HLAObject",
        attribute_values: Dict[AttributeHandle, bytes]
    ) -> None:
        for attr_handle, b in attribute_values.items():
            attr_name = self._handles_to_attrs.get(attr_handle)
            if attr_name is not None:
                self._decode_attr(attr_name, b)
    
    @classmethod
    def from_attrs(
        cls: Type["HLAObject"],
        attributes: Dict[AttributeHandle, bytes],
        handle: Optional[ObjectInstanceHandle]
    ) -> "HLAObject":
        instance: "HLAObject" = cls.__new__(cls)
        instance._instance_handle = handle
        instance.decode(attributes)
        return instance

    def sync_attrs(
        self,
        rti: RTIambassador,
        attributes: Union[str, Set[str], Set[AttributeHandle]],
        target_time: Optional[float] = None
    ) -> None:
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