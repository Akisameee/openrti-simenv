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
from typing import TYPE_CHECKING, Callable, Dict, List, Set, Union, Optional
if TYPE_CHECKING:
    from ..link_federate import LinkFederate

from hla import HLAFederate
from .base import LinkData
from .link import Link
from ..interactions import TransmitRequest


class IDProxy:
    def __init__(self):
        self._lid_map: Dict[int, LinkData] = {}

    def __getitem__(self, uid: str) -> Optional[LinkData]:
        return self._lid_map.get(uid)
    
    def __contains__(self, uid: str) -> bool:
        return uid in self._lid_map
    
    def _set(self, unit_data: LinkData) -> None:
        self._lid_map[unit_data.lid] = unit_data

    def _pop(self, unit_data: LinkData) -> None:
        self._lid_map.pop(unit_data.lid, None)
    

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
        self.lid_map = IDProxy()
        if link_datas is not None:
            for link_data in link_datas:
                self.lid_map._set(link_data)
        self.transmitting: Dict[int, List[int]] = defaultdict(list)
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
            self.lid_map._pop(instance)
            if hasattr(federate, "links") and instance.lid in federate.links:
                del federate.links[instance.lid]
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
                if hasattr(instance, "lid"):
                    self.lid_map._set(instance)
                    logging.debug(f"已创建链路实例: {instance.lid}")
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

    def handle_transmit_request(self, freq: int, lid: int) -> None:
        self.transmitting[freq].append(lid)

    def clear_transmitting(self) -> None:
        self.transmitting.clear()


class LinkHandler(dict[int, Link]):
    def __init__(self, links: List[Link] = None) -> None:
        super().__init__()
        if links is not None:
            for link in links:
                self[link.data.lid] = link
        self.uid_map: Dict[int, List[Link]] = defaultdict(list)

    def __setitem__(self, key: int, value: Link) -> None:
        self.uid_map[value.data.from_uid].append(value)
        self.uid_map[value.data.to_uid].append(value)
        super().__setitem__(key, value)

    def __delitem__(self, key: int) -> None:
        link = self.pop(key)
        self.uid_map[link.data.from_uid].remove(link)
        self.uid_map[link.data.to_uid].remove(link)
