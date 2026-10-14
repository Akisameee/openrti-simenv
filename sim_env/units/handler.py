from rti1516e import (
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
    InteractionClassHandle,
    MessageRetractionHandle,

)
import logging
from collections.abc import Iterator, MutableMapping
from typing import TYPE_CHECKING, Callable, Dict, List, Set, Tuple, Optional, Union
if TYPE_CHECKING:
    from ..unit_federate import UnitFederate

from hla import HLAFederate
from .common import UnitData, UnitType
from ..common import Team


class UnitDataHandler(MutableMapping[ObjectInstanceHandle, Optional[UnitData]]):
    def __init__(
        self,
        unit_datas: List[UnitData] = None,
        after_discover: Optional[Callable[[ObjectInstanceHandle], None]] = None,
        after_add: Optional[Callable[[UnitData], None]] = None,
        after_reflect: Optional[Callable[[UnitData, Dict[AttributeHandle, bytes]], None]] = None,
        after_remove: Optional[Callable[[UnitData], None]] = None,
    ):
        super().__init__()
        self._data: Dict[ObjectInstanceHandle, Optional[UnitData]] = {}
        self.uid_map: Dict[int, UnitData] = {unit_data.uid: unit_data for unit_data in (unit_datas or [])}
        self.after_discover = after_discover
        self.after_add = after_add
        self.after_reflect = after_reflect
        self.after_remove = after_remove

    @property
    def available_units(self) -> List[UnitData]:
        return [unit for unit in self.values() if unit is not None]
    
    def __getitem__(self, key: Union[ObjectInstanceHandle, int]) -> Optional[UnitData]:
        if isinstance(key, int): return self.uid_map.get(key)
        elif isinstance(key, ObjectInstanceHandle): return self._data[key]
        else: raise KeyError("Key must be an ObjectInstanceHandle or int")

    def __setitem__(self, key: ObjectInstanceHandle, value: Optional[UnitData]) -> None:
        if value is not None and not isinstance(value, UnitData):
            raise ValueError("Value must be an instance of UnitData or None")
        self._data[key] = value
        if value is not None:
            self.uid_map[value.uid] = value

    def __delitem__(self, key: Union[ObjectInstanceHandle, int]) -> None:
        unit_data = self._data.get(key)
        if unit_data is not None:
            self.uid_map.pop(unit_data.uid, None)
        del self._data[key]

    def __iter__(self) -> Iterator[ObjectInstanceHandle]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)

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
        logging.debug("发现节点实例: %s", handle)
        if handle not in self:
            self[handle] = None
        if self.after_discover:
            self.after_discover(handle)

    def on_remove(
        self,
        federate: "UnitFederate",
        handle: ObjectInstanceHandle
    ) -> UnitData:
        logging.info("移除节点实例: %s", handle)
        instance = self.pop(handle, None)
        if instance is not None:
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
                    logging.debug("已创建节点实例: %s", instance.uid)
                else:
                    logging.error("无效的节点实例: %s", instance)
                if self.after_add:
                    self.after_add(instance)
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
