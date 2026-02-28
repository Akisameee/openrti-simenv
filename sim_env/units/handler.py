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
from .base import UnitData, UnitType
from ..base import Team

class UIDProxy:
    def __init__(self, handler: "UnitDataHandler"):
        self._handler = handler
        self._uid_map = handler._uid_map

    def __getitem__(self, uid: str) -> Optional[UnitData]:
        handle = self._uid_map.get(uid)
        return self._handler.get(handle)
    
    def __contains__(self, uid: str) -> bool:
        return uid in self._uid_map
    

class UnitDataHandler(dict[ObjectInstanceHandle, Optional[UnitData]]):
    def __init__(self):
        super().__init__()
        self._uid_map: Dict[int, UnitData] = {}
        self.uid_map = UIDProxy(self)

    @property
    def available_units(self) -> List[UnitData]:
        return [
            unit for unit in self.values() if unit
        ]
    
    def get_units(
        self,
        team: Team = None,
        unit_type: UnitType = None,
        alive: bool = None
    ) -> List[UnitData]:
        unit_datas = self.available_units
        if team is not None:
            unit_datas = [unit for unit in unit_datas if unit.team == team]
        if unit_type is not None:
            unit_datas = [unit for unit in unit_datas if unit.type == unit_type]
        if alive is not None:
            unit_datas = [unit for unit in unit_datas if unit.alive == alive]
        return unit_datas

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
                instance = UnitData.from_attrs(attr_values, handle)
                self[handle] = instance
                if hasattr(instance, "uid"):
                    self._uid_map[instance.uid] = self[handle]
                    logging.info(f"已创建节点实例: {instance.uid}")
                else:
                    logging.error(f"无效的节点实例: {instance}")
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