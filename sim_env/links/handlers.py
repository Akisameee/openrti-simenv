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
    from ..transmit_federate import TransmitFederate

from hla import HLAFederate
from .base import LinkData, LinkType
from .link import Link
from ..utils import LRUContainer

Endpoint = int
EndpointPeer = Tuple[int, int]
EndpointPair = Tuple[int, int, int, int, int, int]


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
        self.tx_endpoint_map: Dict[Endpoint, Dict[int, LinkData]] = defaultdict(dict)
        self.rx_endpoint_map: Dict[Endpoint, Dict[int, LinkData]] = defaultdict(dict)
        self.type_map: Dict[LinkType, Dict[EndpointPair, LinkData]] = defaultdict(dict)
        self._updated_lru: LRUContainer[ObjectInstanceHandle] = LRUContainer()
        if link_datas is not None:
            for link_data in link_datas:
                if link_data._instance_handle is not None:
                    self[link_data._instance_handle] = link_data
        self.after_discover = after_discover
        self.after_add = after_add
        self.after_reflect = after_reflect
        self.after_remove = after_remove

    def __getitem__(self, key: Union[ObjectInstanceHandle, EndpointPeer, EndpointPair]) -> Optional[LinkData]:
        if isinstance(key, ObjectInstanceHandle): return self._data[key]
        if isinstance(key, tuple) and len(key) == 2:
            txid, peer_uid = key
            return self.get_endpoint_peer(txid, peer_uid)
        if isinstance(key, tuple) and len(key) == 6:
            from_uid, from_txid, from_rxid, to_uid, to_txid, to_rxid = key
            return self.get_endpoint_pair(from_uid, from_txid, from_rxid, to_uid, to_txid, to_rxid)
        raise KeyError("Key must be an ObjectInstanceHandle, (txid, peer_uid), or endpoint pair")

    def __setitem__(self, key: ObjectInstanceHandle, value: Optional[LinkData]) -> None:
        if value is not None and not isinstance(value, LinkData):
            raise ValueError("Value must be an instance of LinkData or None")
        old_value = self._data.get(key)
        if old_value is not None:
            self._unindex_link(old_value)
        self._data[key] = value
        self._updated_lru.add(key)
        if value is not None:
            self._index_link(value)

    def __delitem__(self, key: ObjectInstanceHandle) -> None:
        link_data = self._data.get(key)
        if link_data is not None:
            self._unindex_link(link_data)
        self._updated_lru.remove(key)
        del self._data[key]

    def __iter__(self):
        return iter(self._data)
    
    def __len__(self) -> int:
        return len(self._data)

    def get_least_recent_updated(self) -> Optional[LinkData]:
        for _ in range(len(self._updated_lru)):
            handle = self._updated_lru.get_least_recent()
            if handle is None: return None
            self._updated_lru.set_used(handle)
            link_data = self._data.get(handle)
            if link_data is not None:
                return link_data
        return None

    def on_discover(
        self,
        federate: HLAFederate,
        handle: ObjectInstanceHandle,
        name: str,
    ) -> None:
        logging.debug("发现链路实例: %s", handle)
        if handle not in self:
            self[handle] = None
        if self.after_discover:
            self.after_discover(handle)

    def on_remove(
        self,
        federate: "TransmitFederate",
        handle: ObjectInstanceHandle
    ) -> LinkData:
        logging.debug("移除链路实例: %s", handle)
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
                    logging.debug(
                        "已创建链路实例: (%s:%s, %s:%s)",
                        instance.from_uid, instance.from_txid,
                        instance.to_uid, instance.to_txid,
                    )
                else:
                    logging.error("无效的链路实例: %s", instance)
                if self.after_add:
                    self.after_add(instance)
            else:
                instance = self[handle]
                self._unindex_link(instance)
                instance.decode(attr_values)
                self._index_link(instance)
                self._updated_lru.set_used(handle)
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

    def _index_link(self, link_data: LinkData) -> None:
        self.tx_endpoint_map[link_data.from_txid][link_data.to_uid] = link_data
        self.tx_endpoint_map[link_data.to_txid][link_data.from_uid] = link_data
        self.rx_endpoint_map[link_data.from_rxid][link_data.to_uid] = link_data
        self.rx_endpoint_map[link_data.to_rxid][link_data.from_uid] = link_data
        self.type_map[link_data.type][link_data.endpoint_pair] = link_data

    def _unindex_link(self, link_data: LinkData) -> None:
        for endpoint_map, endpoints in (
            (
                self.tx_endpoint_map,
                (
                    (link_data.from_txid, link_data.to_uid),
                    (link_data.to_txid, link_data.from_uid),
                ),
            ),
            (
                self.rx_endpoint_map,
                (
                    (link_data.from_rxid, link_data.to_uid),
                    (link_data.to_rxid, link_data.from_uid),
                ),
            ),
        ):
            for endpoint, peer_uid in endpoints:
                peer_map = endpoint_map.get(endpoint)
                if not peer_map:
                    continue
                if peer_map.get(peer_uid) is link_data:
                    peer_map.pop(peer_uid, None)
                if not peer_map:
                    endpoint_map.pop(endpoint, None)
        type_links = self.type_map.get(link_data.type)
        if type_links and type_links.get(link_data.endpoint_pair) is link_data:
            type_links.pop(link_data.endpoint_pair, None)
            if not type_links:
                self.type_map.pop(link_data.type, None)

    def get_endpoint_links(self, txid: int) -> List[LinkData]:
        return list(self.tx_endpoint_map.get(txid, {}).values())

    def get_type_links(self, link_type: LinkType) -> List[LinkData]:
        return list(self.type_map.get(link_type, {}).values())

    def get_endpoint_peer(self, txid: int, peer_uid: int) -> Optional[LinkData]:
        return self.get_tx_endpoint_peer(txid, peer_uid)

    def get_tx_endpoint_peer(self, txid: int, peer_uid: int) -> Optional[LinkData]:
        return self.tx_endpoint_map.get(txid, {}).get(peer_uid)

    def get_rx_endpoint_peer(self, rxid: int, peer_uid: int) -> Optional[LinkData]:
        return self.rx_endpoint_map.get(rxid, {}).get(peer_uid)

    def get_endpoint_pair(
        self,
        from_uid: int,
        from_txid: int,
        from_rxid: int,
        to_uid: int,
        to_txid: int,
        to_rxid: int
    ) -> Optional[LinkData]:
        link_data = self.get_tx_endpoint_peer(from_txid, to_uid)
        if link_data is None:
            return None
        if link_data.endpoint_pair == (from_uid, from_txid, from_rxid, to_uid, to_txid, to_rxid):
            return link_data
        return None


LinkKey = Tuple[int, int, int, int, int, int]


class LinkHandler(MutableMapping[LinkKey, Link]):
    def __init__(self, links: List[Link] = None) -> None:
        super().__init__()
        self._data: Dict[LinkKey, Link] = {}
        self.endpoint_map: Dict[Endpoint, List[Link]] = defaultdict(list)
        if links is not None:
            for link in links:
                self[link.data.endpoint_pair] = link

    def __getitem__(self, key: LinkKey) -> Link:
        return self._data[key]
    
    def __setitem__(self, key: LinkKey, value: Link) -> None:
        if not isinstance(value, Link):
            raise ValueError("Value must be an instance of Link")
        old_value = self._data.get(key)
        if old_value is not None:
            self._unindex_link(old_value)
        self._data[key] = value
        self._index_link(value)

    def _index_link(self, link: Link) -> None:
        self.endpoint_map[link.data.from_txid].append(link)
        self.endpoint_map[link.data.to_txid].append(link)

    def _unindex_link(self, link: Link) -> None:
        for endpoint in (link.data.from_txid, link.data.to_txid):
            endpoint_links = self.endpoint_map.get(endpoint)
            if not endpoint_links:
                continue
            if link in endpoint_links:
                endpoint_links.remove(link)
            if not endpoint_links:
                self.endpoint_map.pop(endpoint, None)

    def __delitem__(self, key: LinkKey) -> None:
        link = self._data.pop(key, None)
        if link is not None:
            self._unindex_link(link)

    def __iter__(self):
        return iter(self._data)
    
    def __len__(self) -> int:
        return len(self._data)

    def get_endpoint_links(self, txid: int) -> List[Link]:
        return list(self.endpoint_map.get(txid, []))
