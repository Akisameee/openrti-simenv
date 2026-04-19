from rti1516e import (
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
    InteractionClassHandle,
    MessageRetractionHandle,

)
import logging
from collections import defaultdict
from collections.abc import MutableMapping
from typing import TYPE_CHECKING, Callable, Dict, List, Set, Union, Optional, Tuple
if TYPE_CHECKING:
    from ..link_federate import LinkFederate

from hla import HLAFederate
from .base import LinkData
from .link import Link
    

class LinkDataHandler(MutableMapping[ObjectInstanceHandle, Optional[LinkData]]):
    def __init__(
        self,
        link_datas: List[LinkData] = None,
        after_discover: Optional[Callable[[ObjectInstanceHandle], None]] = None,
        after_add: Optional[Callable[[LinkData], None]] = None,
        after_reflect: Optional[Callable[[LinkData], None]] = None,
        after_remove: Optional[Callable[[LinkData], None]] = None
    ):
        super().__init__()
        self._data: Dict[ObjectInstanceHandle, Optional[LinkData]] = {}
        self.freq_map: Dict[int, Dict[Tuple[int, int], LinkData]] = defaultdict(dict)
        if link_datas is not None:
            for link_data in link_datas:
                if link_data._instance_handle is not None:
                    self[link_data._instance_handle] = link_data
        self.after_discover = after_discover
        self.after_add = after_add
        self.after_reflect = after_reflect
        self.after_remove = after_remove

    def __getitem__(self, key: Union[ObjectInstanceHandle, Tuple[int, Tuple[int, int]]]) -> Optional[LinkData]:
        if isinstance(key, ObjectInstanceHandle): return self._data[key]
        elif isinstance(key, tuple):
            freq, edge = key
            return self.freq_map.get(freq, {}).get(edge)
        else: raise KeyError("Key must be an ObjectInstanceHandle or (freq, (from_uid, to_uid))")

    def __setitem__(self, key: ObjectInstanceHandle, value: Optional[LinkData]) -> None:
        if value is not None and not isinstance(value, LinkData):
            raise ValueError("Value must be an instance of LinkData or None")
        self._data[key] = value
        if value is not None:
            self.freq_map[value.freq][(value.from_uid, value.to_uid)] = value

    def __delitem__(self, key: ObjectInstanceHandle) -> None:
        link_data = self._data.get(key)
        if link_data is not None:
            self.freq_map[link_data.freq].pop(link_data.edge, None)
            if not self.freq_map[link_data.freq]:
                self.freq_map.pop(link_data.freq, None)
        del self._data[key]

    def __iter__(self):
        return iter(self._data)
    
    def __len__(self) -> int:
        return len(self._data)

    def on_discover(
        self,
        federate: HLAFederate,
        handle: ObjectInstanceHandle,
        name: str,
    ) -> None:
        logging.debug(f"发现链路实例: {handle}")
        if handle not in self:
            self[handle] = None
        if self.after_discover:
            self.after_discover(handle)

    def on_remove(
        self,
        federate: "LinkFederate",
        handle: ObjectInstanceHandle
    ) -> LinkData:
        logging.debug(f"移除链路实例: {handle}")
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
                instance = LinkData.from_attrs(attr_values, handle)
                self[handle] = instance
                if hasattr(instance, "from_uid") and hasattr(instance, "to_uid"):
                    logging.debug(f"已创建链路实例: ({instance.freq}, ({instance.from_uid}, {instance.to_uid}))")
                else:
                    logging.error(f"无效的链路实例: {instance}")
                if self.after_add:
                    self.after_add(instance)
            else:
                instance = self[handle]
                instance.decode(attr_values)
            if self.after_reflect:
                self.after_reflect(instance)

    def on_provide(
        self,
        federate: HLAFederate,
        handle: ObjectInstanceHandle,
        attrs: Set[AttributeHandle]
    ) -> None:
        link_data = self.get(handle)
        if link_data:
            link_data.sync_attrs(federate.ambassador, attrs)


class LinkHandler(MutableMapping[Tuple[int, Tuple[int, int]], Link]):
    def __init__(self, links: List[Link] = None) -> None:
        super().__init__()
        self._data: Dict[Tuple[int, Tuple[int, int]], Link] = {}
        self.uid_map: Dict[int, Dict[int, List[Link]]] = defaultdict(lambda: defaultdict(list))
        if links is not None:
            for link in links:
                self[(link.data.freq, link.data.edge)] = link

    def __getitem__(self, key: Tuple[int, Tuple[int, int]]) -> Link:
        return self._data[key]
    
    def __setitem__(self, key: Tuple[int, Tuple[int, int]], value: Link) -> None:
        if not isinstance(value, Link):
            raise ValueError("Value must be an instance of Link")
        freq, edge = key
        self._data[key] = value
        self.uid_map[freq][value.data.from_uid].append(value)
        self.uid_map[freq][value.data.to_uid].append(value)

    def __delitem__(self, key: Tuple[int, Tuple[int, int]]) -> None:
        freq, edge = key
        link = self._data.pop(key, None)
        if link is not None:
            self.uid_map[freq][link.data.from_uid].remove(link)
            self.uid_map[freq][link.data.to_uid].remove(link)
            if not self.uid_map[freq][link.data.from_uid]:
                del self.uid_map[freq][link.data.from_uid]
            if not self.uid_map[freq][link.data.to_uid]:
                del self.uid_map[freq][link.data.to_uid]
            if not self.uid_map[freq]:
                del self.uid_map[freq]

    def __iter__(self):
        return iter(self._data)
    
    def __len__(self) -> int:
        return len(self._data)

    # def add(self, link: Link) -> None:
    #     freq = int(link.data.freq)
    #     edge = (link.data.from_uid, link.data.to_uid)
    #     if freq not in self:
    #         super().__setitem__(freq, {})
    #     super().__getitem__(freq)[edge] = link
    #     self.uid_map[freq][link.data.from_uid].append(link)
    #     self.uid_map[freq][link.data.to_uid].append(link)

    # def get(self, freq: int, edge: Tuple[int, int]) -> Optional[Link]:
    #     return super().get(freq, {}).get(edge)

    # def remove(self, freq: int, edge: Tuple[int, int]) -> Optional[Link]:
    #     freq_links = super().get(freq)
    #     if freq_links is None:
    #         return None
    #     link = freq_links.pop(edge, None)
    #     if link is None:
    #         return None
    #     self.uid_map[freq][link.data.from_uid].remove(link)
    #     self.uid_map[freq][link.data.to_uid].remove(link)
    #     if not self.uid_map[freq][link.data.from_uid]:
    #         del self.uid_map[freq][link.data.from_uid]
    #     if not self.uid_map[freq][link.data.to_uid]:
    #         del self.uid_map[freq][link.data.to_uid]
    #     if not self.uid_map[freq]:
    #         del self.uid_map[freq]
    #     if not freq_links:
    #         super().pop(freq, None)
    #     return link

    def get_uid_links(self, freq: int, uid: int) -> List[Link]:
        return list(self.uid_map.get(freq, {}).get(uid, []))
