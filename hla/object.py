from rti1516e import (
    RTIambassador,
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
)
import xml.etree.ElementTree as ET
from typing import Dict, Optional, Set, Tuple, List, Any, ClassVar, Type, Union, TypeVar, Literal, runtime_checkable

from .base import HLABaseModel
from .types import HLADataType, HLAvariableArray
from .annotation import HLAObjectClassMetaField, HLAAttributeMetaField
from .record import HLAFixedRecord
from .xml_builder import FOMRegistry


T = TypeVar("T", bound="HLAObject") 


class HLAObject(HLABaseModel):
    __hla_meta__: ClassVar[HLAObjectClassMetaField]
    __hla_attr_metas__: ClassVar[Dict[str, HLAAttributeMetaField]]

    _handle: ClassVar[Optional[ObjectClassHandle]] = None
    _instance_handle: Optional[ObjectInstanceHandle] = None
    _attrs_to_handles: ClassVar[Dict[str, AttributeHandle]]
    _handles_to_attrs: ClassVar[Dict[AttributeHandle, str]]

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs):
        cls._attrs_to_handles = {}
        cls._handles_to_attrs = {}
        super().__pydantic_init_subclass__(**kwargs)
        FOMRegistry.objects[cls.__name__] = cls
    
    @classmethod
    def fom_register(
        cls: Type[T],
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
            ET.SubElement(attr, "semantics").text = meta_field.semantics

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
        cls: Type[T],
        ambassador: RTIambassador,
        publish_attributes: Optional[Union[str, Set[str]]] = None,
        subscribe_attributes: Optional[Union[str, Set[str]]] = None
    ) -> ObjectClassHandle:
        cls._handle = ambassador.getObjectClassHandle(cls.__name__)
        for name in cls.__hla_attr_metas__:
            cls._attrs_to_handles[name] = ambassador.getAttributeHandle(cls._handle, name)
            cls._handles_to_attrs[cls._attrs_to_handles[name]] = name
        
        if publish_attributes:
            publish_attributes = cls._attr_names_to_handles(publish_attributes)
            ambassador.publishObjectClassAttributes(cls._handle, publish_attributes)
        if subscribe_attributes:
            subscribe_attributes = cls._attr_names_to_handles(subscribe_attributes)
            ambassador.subscribeObjectClassAttributes(cls._handle, subscribe_attributes)
        return cls._handle
    
    def _encode_attr(self, name: str) -> bytes:
        return self.__hla_attr_metas__[name].data_type.encode(getattr(self, name))
    
    def _decode_attr(self, name: str, b: bytes) -> None:
        data_type = self.__hla_attr_metas__[name].data_type
        if issubclass(data_type, (HLAFixedRecord, HLAvariableArray)):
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
        ambassador: RTIambassador
    ) -> ObjectInstanceHandle:
        self._instance_handle = ambassador.registerObjectInstance(self._handle)
        return self._instance_handle
    
    def encode(
        self: T,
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
        self: T,
        attribute_values: Dict[AttributeHandle, bytes]
    ) -> None:
        for attr_handle, b in attribute_values.items():
            attr_name = self._handles_to_attrs.get(attr_handle)
            if attr_name is not None:
                self._decode_attr(attr_name, b)
    
    @classmethod
    def from_attrs(
        cls: Type[T],
        attributes: Dict[AttributeHandle, bytes],
        handle: Optional[ObjectInstanceHandle]
    ) -> T:
        instance: T = cls.model_construct_fast(**{
            cls._handles_to_attrs[attr_handle]: None
            for attr_handle, _ in attributes.items()
        })
        instance._instance_handle = handle
        instance.decode(attributes)
        return instance

    def sync_attrs(
        self,
        ambassador: RTIambassador,
        attributes: Union[str, Set[str], Set[AttributeHandle]],
        target_time: Optional[float] = None
    ) -> None:
        if target_time is None:
            ambassador.updateAttributeValues(
                self._instance_handle,
                self.encode(attributes),
                b""
            )
        else:
            ambassador.updateAttributeValues(
                self._instance_handle,
                self.encode(attributes),
                b"",
                target_time
            )

    def aquire_ownership(
        self,
        ambassador: RTIambassador,
        attributes: Union[str, Set[str], Set[AttributeHandle]],
        mode: Literal["if-wanted", "unconditional"] = "if-wanted"
    ) -> None:
        if mode == "if-wanted":
            ambassador.attributeOwnershipAcquisition(
                self._instance_handle,
                self._attr_names_to_handles(attributes), b""
            )
        elif mode == "unconditional":
            ambassador.attributeOwnershipAcquisitionIfAvailable(
                self._instance_handle,
                self._attr_names_to_handles(attributes)
            )
        else:
            raise ValueError(f"Invalid divestiture mode: {mode}")
    
    def divest_ownership(
        self,
        ambassador: RTIambassador,
        attributes: Union[str, Set[str], Set[AttributeHandle]],
        mode: Literal["if-wanted", "unconditional"] = "if-wanted"
    ) -> None:
        if mode == "if-wanted":
            ambassador.attributeOwnershipDivestitureIfWanted(
                self._instance_handle,
                self._attr_names_to_handles(attributes)
            )
        elif mode == "unconditional":
            ambassador.unconditionalAttributeOwnershipDivestiture(
                self._instance_handle,
                self._attr_names_to_handles(attributes)
            )
        else:
            raise ValueError(f"Invalid divestiture mode: {mode}")