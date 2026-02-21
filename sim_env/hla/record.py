from rti1516e import (
    RTIambassador,
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
)
from typing import Dict, Optional, Set, Tuple, List, Any, ClassVar, Type, TypeVar

from .base import FastBaseModel
from .type import HLADataType


class HLARecord(FastBaseModel, HLADataType):
    _record_handle: ClassVar[Optional[AttributeHandle]] = None

    def encode(self, value):
        return super().encode(value)
    
    def decode(self, b):
        return super().decode(b)
    

    @classmethod
    def register_record(
        cls: Type["HLARecord"],
        rti: RTIambassador,
        object_cls_handle: ObjectClassHandle
    ) -> AttributeHandle:
        cls._record_handle = rti.getAttributeHandle(object_cls_handle, cls.__name__)
        return cls._record_handle