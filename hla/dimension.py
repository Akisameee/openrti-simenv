from rti1516e import (
    RTIambassador,
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
    DimensionHandle
)
from typing import Dict, Optional, Set, Tuple, List, Any, ClassVar, Type, TypeVar

from .common import FastBaseModel


class HLADimension(FastBaseModel):
    _handle: ClassVar[Optional[DimensionHandle]] = None

    @classmethod
    def register(
        cls: Type["HLADimension"],
        rti: RTIambassador,
    ) -> DimensionHandle:
        cls._handle = rti.getDimensionHandle(cls.__name__)
        return cls._handle