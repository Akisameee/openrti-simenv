from rti1516e import (
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
    InteractionClassHandle,
    MessageRetractionHandle,

)
import logging
from typing import Dict, List, Set, Tuple, Optional

from hla import ObjectHandler
from .base import UnitData

class UnitDataHandler(dict[ObjectInstanceHandle, Optional[UnitData]], ObjectHandler):
    def __init__(self):
        super().__init__()

    def on_discover(
        self,
        handle: ObjectInstanceHandle,
        name: str,
    ) -> None:
        logging.info(f"发现节点实例: {name} ({handle})")
        self[handle] = None

    def on_reflect(
        self,
        handle: ObjectInstanceHandle,
        attr_valuess: Dict[AttributeHandle, bytes]
    ) -> None:
        if handle in self:
            if self[handle] is None:
                self[handle] = UnitData.from_attrs(attr_valuess, handle)
            else:
                self[handle].decode(attr_valuess)