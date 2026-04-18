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
from typing import TYPE_CHECKING, Callable, Dict, List, Set, Union, Optional, Tuple
if TYPE_CHECKING:
    from ..link_federate import LinkFederate

from hla import HLAFederate
from .base import LinkData
from .link import Link
from ..interactions import TransmitRequest
    

class LinkDataHandler(dict[ObjectInstanceHandle, Optional[LinkData]]):
    def __init__(
        self,
        link_datas: List[LinkData] = None,
        after_discover: Optional[Callable[[ObjectInstanceHandle], None]] = None,
        after_reflect_init: Optional[Callable[[LinkData], None]] = None,
        after_reflect: Optional[Callable[[LinkData], None]] = None,
        after_remove: Optional[Callable[[LinkData], None]] = None
    ):
        super().__init__()
        self.from_uid_map: Dict[int, List[LinkData]] = defaultdict(list)
        self.to_uid_map: Dict[int, List[LinkData]] = defaultdict(list)
        self.freq_map: Dict[int, Dict[Tuple[int, int], List[LinkData]]] = defaultdict(lambda: defaultdict(list))
        if link_datas is not None:
            for link_data in link_datas:
                if hasattr(link_data, "from_uid") and hasattr(link_data, "to_uid"):
                    self.add_local(link_data)
        self.transmitting: Dict[int, List[Tuple[int, int]]] = defaultdict(list)
        self.after_discover = after_discover
        self.after_reflect_init = after_reflect_init
        self.after_reflect = after_reflect
        self.after_remove = after_remove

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
            if hasattr(instance, "from_uid") and hasattr(instance, "to_uid"):
                self.remove_local(instance)
                edge = (instance.from_uid, instance.to_uid)
                if hasattr(federate, "links") and federate.links.get(instance.freq, edge) is not None:
                    federate.links.remove(instance.freq, edge)
                if hasattr(federate, "networking_links") and federate.networking_links.get(instance.freq, edge) is not None:
                    federate.networking_links.remove(instance.freq, edge)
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
                self.add_local(instance)
                if hasattr(instance, "from_uid") and hasattr(instance, "to_uid"):
                    logging.debug(f"已创建链路实例: ({instance.from_uid}, {instance.to_uid}, {instance.freq})")
                else:
                    logging.error(f"无效的链路实例: {instance}")
                if self.after_reflect_init:
                    self.after_reflect_init(instance)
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

    def handle_transmit_request(self, freq: int, edge: Tuple[int, int]) -> None:
        self.transmitting[freq].append(edge)

    def clear_transmitting(self) -> None:
        self.transmitting.clear()

    def add_local(self, link_data: LinkData) -> None:
        if link_data._instance_handle is not None:
            self[link_data._instance_handle] = link_data
        self.from_uid_map[link_data.from_uid].append(link_data)
        self.to_uid_map[link_data.to_uid].append(link_data)
        self.freq_map[link_data.freq][(link_data.from_uid, link_data.to_uid)].append(link_data)

    def remove_local(self, link_data: LinkData) -> None:
        if link_data in self.from_uid_map[link_data.from_uid]:
            self.from_uid_map[link_data.from_uid].remove(link_data)
        if link_data in self.to_uid_map[link_data.to_uid]:
            self.to_uid_map[link_data.to_uid].remove(link_data)
        edge_links = self.freq_map[link_data.freq].get((link_data.from_uid, link_data.to_uid), [])
        if link_data in edge_links:
            edge_links.remove(link_data)
        if not edge_links:
            self.freq_map[link_data.freq].pop((link_data.from_uid, link_data.to_uid), None)
        if not self.freq_map[link_data.freq]:
            del self.freq_map[link_data.freq]


class LinkHandler(dict[int, Dict[Tuple[int, int], Link]]):
    def __init__(self, links: List[Link] = None) -> None:
        super().__init__()
        self.uid_map: Dict[int, Dict[int, List[Link]]] = defaultdict(lambda: defaultdict(list))
        if links is not None:
            for link in links:
                self.add(link)

    def add(self, link: Link) -> None:
        freq = int(link.data.freq)
        edge = (link.data.from_uid, link.data.to_uid)
        if freq not in self:
            super().__setitem__(freq, {})
        super().__getitem__(freq)[edge] = link
        self.uid_map[freq][link.data.from_uid].append(link)
        self.uid_map[freq][link.data.to_uid].append(link)

    def get(self, freq: int, edge: Tuple[int, int]) -> Optional[Link]:
        return super().get(freq, {}).get(edge)

    def remove(self, freq: int, edge: Tuple[int, int]) -> Optional[Link]:
        freq_links = super().get(freq)
        if freq_links is None:
            return None
        link = freq_links.pop(edge, None)
        if link is None:
            return None
        self.uid_map[freq][link.data.from_uid].remove(link)
        self.uid_map[freq][link.data.to_uid].remove(link)
        if not self.uid_map[freq][link.data.from_uid]:
            del self.uid_map[freq][link.data.from_uid]
        if not self.uid_map[freq][link.data.to_uid]:
            del self.uid_map[freq][link.data.to_uid]
        if not self.uid_map[freq]:
            del self.uid_map[freq]
        if not freq_links:
            super().pop(freq, None)
        return link

    def get_uid_links(self, freq: int, uid: int) -> List[Link]:
        return list(self.uid_map.get(freq, {}).get(uid, []))

    def values(self):
        for freq_links in super().values():
            for link in freq_links.values():
                yield link
