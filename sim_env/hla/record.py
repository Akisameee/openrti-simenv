from rti1516e import (
    RTIambassador,
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
)
from pydantic import BaseModel
import struct
import xml.etree.ElementTree as ET
from typing import Dict, Iterable, Optional, Set, Tuple, List, Any, ClassVar, Type, TypeVar

from .base import HLABaseModel
from .type import HLADataType


class FixedRecordDataType(HLADataType):
    def __init__(self, model_type: Type[BaseModel]):
        self.model_fields = model_type.__pydantic_fields__


    def encode(self, value: Iterable) -> bytes:
        return struct.pack(self.fmt, *value)

    def decode(self, b: bytes) -> Tuple:
        return struct.unpack(self.fmt, b[:self.size])
    

class HLAFixedRecord(HLABaseModel):
    _handle: ClassVar[Optional[AttributeHandle]] = None

    @classmethod
    def fom_register(cls: Type["HLAFixedRecord"], root: ET.Element) -> None:
        node = ET.SubElement(root, "fixedRecord")
        ET.SubElement(node, "name").text = cls.__name__
        ET.SubElement(node, "encoding").text = "HLAfixedRecord"
        for field_name, meta_field in cls.__hla_attr_metas__.items():
            attr = ET.SubElement(node, "attribute")
    

    @classmethod
    def register_record(
        cls: Type["HLAFixedRecord"],
        rti: RTIambassador,
        object_cls_handle: ObjectClassHandle
    ) -> AttributeHandle:
        cls._record_handle = rti.getAttributeHandle(object_cls_handle, cls.__name__)
        return cls._record_handle