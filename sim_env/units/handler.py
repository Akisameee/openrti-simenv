from rti1516e import (
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
    InteractionClassHandle,
    MessageRetractionHandle,

)
import logging
from typing import TYPE_CHECKING, Callable, Dict, List, Set, Tuple, Optional
if TYPE_CHECKING:
    from ..unit_federate import UnitFederate

from hla import HLAFederate
from .base import UnitData, UnitType
from ..base import Team


class IDProxy:
    def __init__(self):
        self._uid_map: Dict[int, UnitData] = {}

    def __getitem__(self, uid: str) -> Optional[UnitData]:
        return self._uid_map.get(uid)
    
    def __contains__(self, uid: str) -> bool:
        return uid in self._uid_map
    
    def _set(self, unit_data: UnitData) -> None:
        self._uid_map[unit_data.uid] = unit_data

    def _pop(self, unit_data: UnitData) -> None:
        self._uid_map.pop(unit_data.uid, None)


class UnitDataHandler(dict[ObjectInstanceHandle, Optional[UnitData]]):
    def __init__(
        self,
        unit_datas: List[UnitData] = None,
        after_discover: Optional[Callable[[ObjectInstanceHandle], None]] = None,
        after_reflect_init: Optional[Callable[[UnitData], None]] = None,
        after_reflect: Optional[Callable[[UnitData, Dict[AttributeHandle, bytes]], None]] = None,
        after_remove: Optional[Callable[[UnitData], None]] = None,
    ):
        super().__init__()
        self.uid_map = IDProxy()
        if unit_datas is not None:
            for unit_data in unit_datas:
                self.uid_map._set(unit_data)
        self.after_discover = after_discover
        self.after_reflect_init = after_reflect_init
        self.after_reflect = after_reflect
        self.after_remove = after_remove

    @property
    def available_units(self) -> List[UnitData]:
        return [
            unit for unit in self.values() if unit is not None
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
        federate: "UnitFederate",
        handle: ObjectInstanceHandle,
        name: str,
    ) -> None:
        logging.debug(f"发现节点实例: {handle}")
        if handle not in self:
            self[handle] = None
        if self.after_discover:
            self.after_discover(handle)

    def on_remove(
        self,
        federate: "UnitFederate",
        handle: ObjectInstanceHandle
    ) -> UnitData:
        logging.info(f"移除节点实例: {handle}")
        instance = self.pop(handle, None)
        if instance is not None:
            self.uid_map._pop(instance)
            if hasattr(federate, "units") and instance.uid in federate.units:
                del federate.units[instance.uid]
            if self.after_remove:
                self.after_remove(instance)
        return instance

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
                    self.uid_map._set(instance)
                    logging.debug(f"已创建节点实例: {instance.uid}")
                else:
                    logging.error(f"无效的节点实例: {instance}")
                if self.after_reflect_init:
                    self.after_reflect_init(instance)
            else:
                instance = self[handle]
                instance.decode(attr_values)
                if self.after_reflect:
                    self.after_reflect(instance, attr_values)

    def on_provide(
        self,
        federate: HLAFederate,
        handle: ObjectInstanceHandle,
        attrs: Set[AttributeHandle]
    ) -> None:
        unit_data = self.get(handle)
        if unit_data:
            unit_data.sync_attrs(federate.ambassador, attrs)
