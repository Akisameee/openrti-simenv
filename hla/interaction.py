from rti1516e import (
    RTIambassador,
    FederateHandle,
    InteractionClassHandle,
    ParameterHandle,
    MessageRetractionHandle
)
import xml.etree.ElementTree as ET
from typing import TYPE_CHECKING, Dict, Optional, Set, Tuple, List, TypeVar, ClassVar, Type, Union, Protocol, runtime_checkable
if TYPE_CHECKING:
    from .federate import HLAFederate

from .base import HLABaseModel
from .types import HLADataType
from .annotation import HLAInteractionClassAnnotation, HLAParameterAnnotation
from .record import HLAFixedRecord
from .xml_builder import FOMRegistry


@runtime_checkable
class HLAInteractionHandler(Protocol):
    def on_receive(
        self,
        federate: "HLAFederate",
        attr_values: Dict[ParameterHandle, bytes],
    ) -> None: ...


T = TypeVar("T", bound="HLAInteraction")

class HLAInteraction(HLABaseModel):
    __hla_meta__: ClassVar[HLAInteractionClassAnnotation]
    __hla_attr_metas__: ClassVar[Dict[str, HLAParameterAnnotation]]

    _handle: ClassVar[Optional[InteractionClassHandle]] = None
    _attrs_to_handles: ClassVar[Dict[str, ParameterHandle]]
    _handles_to_attrs: ClassVar[Dict[ParameterHandle, str]]

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs):
        super().__pydantic_init_subclass__(**kwargs)
        cls._attrs_to_handles = {}
        cls._handles_to_attrs = {}
        FOMRegistry.interactions[cls.__name__] = cls
    
    @classmethod
    def fom_register(
        cls: Type[T],
        root: ET.Element
    ) -> ET.Element:
        node = ET.SubElement(root, "interactionClass")
        ET.SubElement(node, "name").text = cls.__name__
        ET.SubElement(node, "sharing").text = cls.__hla_meta__.sharing
        ET.SubElement(node, "transportation").text = cls.__hla_meta__.transportation
        ET.SubElement(node, "order").text = cls.__hla_meta__.order
        if cls.__hla_meta__.semantics:
            ET.SubElement(node, "semantics").text = cls.__hla_meta__.semantics
        parent = cls.__hla_meta__.parent
        parent_attrs = set(parent.__hla_attr_metas__)
        for name, meta_field in cls.__hla_attr_metas__.items():
            if name in parent_attrs:
                continue
            attr = ET.SubElement(node, "parameter")
            ET.SubElement(attr, "name").text = name
            ET.SubElement(attr, "dataType").text = meta_field.data_type.__name__
            if meta_field.semantics:
                ET.SubElement(attr, "semantics").text = meta_field.semantics
        return node

    @classmethod
    def _attr_names_to_handles(
        cls,
        attr_names: Union[str, Set[str]]
    ) -> Set[ParameterHandle]:
        if isinstance(attr_names, str):
            if attr_names == '*':
                return set(cls._attrs_to_handles.values())
            else:
                return {cls._attrs_to_handles[attr_names]}
        else:
            return set(
                handle for name, handle in cls._attrs_to_handles.items()
                if name in attr_names
            )

    @classmethod
    def rti_register_class(
        cls: Type[T],
        rti: RTIambassador,
        publish: bool = True,
        subscribe: bool = True,
    ) -> InteractionClassHandle:
        cls._handle = rti.getInteractionClassHandle(cls.__name__)
        for name in cls.__hla_attr_metas__:
            cls._attrs_to_handles[name] = rti.getParameterHandle(cls._handle, name)
            cls._handles_to_attrs[cls._attrs_to_handles[name]] = name
        
        if publish:
            rti.publishInteractionClass(cls._handle)
        if subscribe:
            rti.subscribeInteractionClass(cls._handle)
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
    
    def encode(
        self: T,
        attributes: Union[str, Set[str]]
    ) -> Dict[ParameterHandle, bytes]:
        if isinstance(attributes, str):
            if attributes == "*":
                attributes = set(self.__hla_attr_metas__.keys())
            else:
                attributes = {attributes}
        return {
            self._attrs_to_handles[attr]: self._encode_attr(attr)
            for attr in attributes if hasattr(self, attr) and getattr(self, attr) is not None
        }
    
    def decode(
        self: T,
        attribute_values: Dict[ParameterHandle, bytes]
    ) -> None:
        for attr_handle, b in attribute_values.items():
            attr_name = self._handles_to_attrs.get(attr_handle)
            if attr_name is not None:
                self._decode_attr(attr_name, b)
    
    @classmethod
    def from_attrs(
        cls: Type[T],
        attributes: Dict[ParameterHandle, bytes]
    ) -> T:
        instance: T = cls.__new__(cls)
        instance.decode(attributes)
        return instance

    def rti_send(
        self,
        rti: RTIambassador,
        tag: Optional[bytes] = b"",
        target_time: Optional[float] = None
    ) -> Optional[MessageRetractionHandle]:
        if target_time is None:
            return rti.sendInteraction(self._handle, self.encode("*"), tag)
        else:
            return rti.sendInteraction(self._handle, self.encode("*"), tag, target_time)
    
