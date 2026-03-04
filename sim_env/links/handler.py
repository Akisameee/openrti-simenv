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
from .base import LinkData
from ..base import Team


class IDProxy:
    def __init__(self, handler: "LinkDataHandler"):
        self._handler = handler
        self._lid_map = handler._lid_map

    def __getitem__(self, uid: str) -> Optional[LinkData]:
        handle = self._lid_map.get(uid)
        return self._handler.get(handle)
    
    def __contains__(self, uid: str) -> bool:
        return uid in self._lid_map
    

class LinkDataHandler(dict[ObjectInstanceHandle, Optional[LinkData]]):
    def __init__(self):
        super().__init__()
        self._lid_map: Dict[int, LinkData] = {}
        self.lid_map = IDProxy(self)

    def on_discover(
        self,
        federate: HLAFederate,
        handle: ObjectInstanceHandle,
        name: str,
    ) -> None:
        logging.info(f"发现链路实例: {handle}")
        self[handle] = None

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
                    self._lid_map[instance.lid] = self[handle]
                    logging.info(f"已创建链路实例: {instance.lid}")
                else:
                    logging.error(f"无效的链路实例: {instance}")
            else:
                self[handle].decode(attr_values)

    def on_provide(
        self,
        federate: HLAFederate,
        handle: ObjectInstanceHandle,
        attrs: Set[AttributeHandle]
    ) -> None:
        link_data = self.get(handle)
        if link_data:
            link_data.sync_attrs(federate.rti, attrs)