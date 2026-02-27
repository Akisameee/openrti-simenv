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

from hla import HLAFederate
from .base import UnitData

class UnitDataHandler(dict[ObjectInstanceHandle, Optional[UnitData]]):
    def __init__(self):
        super().__init__()

    @property
    def available_units(self) -> List[UnitData]:
        return [unit for unit in self.values() if unit]

    def on_discover(
        self,
        federate: HLAFederate,
        handle: ObjectInstanceHandle,
        name: str,
    ) -> None:
        logging.info(f"发现节点实例: {name} ({handle})")
        self[handle] = None

    def on_reflect(
        self,
        federate: HLAFederate,
        handle: ObjectInstanceHandle,
        attr_values: Dict[AttributeHandle, bytes]
    ) -> None:
        if handle in self:
            if self[handle] is None:
                self[handle] = UnitData.from_attrs(attr_values, handle)
            else:
                self[handle].decode(attr_values)

    def on_provide(
        self,
        federate: HLAFederate,
        handle: ObjectInstanceHandle,
        attrs: Set[AttributeHandle]
    ) -> None:
        unit_data = self.get(handle)
        if unit_data:
            unit_data.sync_attrs(federate.rti, attrs)