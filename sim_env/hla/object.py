from rti1516e import (
    RTIambassador,
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
)
from pydantic import BaseModel, model_validator
from typing import Dict, Optional, Set, Tuple, List, Any, ClassVar, Type, TypeVar

from .base import FastBaseModel


class HLAObject(FastBaseModel):
    _cls_handle: ClassVar[Optional[ObjectClassHandle]] = None
    _attr_handles: ClassVar[Dict[str, AttributeHandle]] = {}
    _instance_handle: Optional[ObjectInstanceHandle] = None

    @classmethod
    def register_object(
        cls: Type["HLAObject"],
        rti: RTIambassador
    ) -> ObjectClassHandle:
        cls._cls_handle = rti.getObjectClassHandle(cls.__name__)
        for name in cls.__pydantic_fields__:
            cls._attr_handles[name] = rti.getAttributeHandle(cls._cls_handle, name)
        return cls._cls_handle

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