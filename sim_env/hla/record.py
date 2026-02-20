from rti1516e import (
    RTIambassador,
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
)
from typing import Dict, Optional, Set, Tuple, List, Any, ClassVar, Type, TypeVar

from .base import FastBaseModel


class HLARecord(FastBaseModel):
    _record_handle: ClassVar[Optional[AttributeHandle]] = None

    @classmethod
    def register_record(
        cls: Type["HLARecord"],
        rti: RTIambassador,
        object_cls_handle: ObjectClassHandle
    ) -> AttributeHandle:
        cls._record_handle = rti.getAttributeHandle(object_cls_handle, cls.__name__)
        return cls._record_handle