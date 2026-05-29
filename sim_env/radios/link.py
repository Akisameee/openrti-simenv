from rti1516e import ObjectInstanceHandle, AttributeHandle
import logging
from collections import defaultdict
from collections.abc import Iterator as MappingIterator, MutableMapping
from functools import cached_property
from pydantic import Field
from typing import TYPE_CHECKING, Annotated, Callable, Dict, Iterable, List, Optional, Set, Tuple, Union

from hla import (
    HLAObject,
    HLAObjectClassAnnotation,
    HLAAttributeAnnotation,
    HLAinteger32BE,
    HLAfloat64BE,
    HLAunicodeString,
    HLAFederate,
)

from .base import FrequencyBand
from .frequency_index import FrequencyTileIndex
from ..utils import LRUContainer

if TYPE_CHECKING:
    from ..transmit_federate import TransmitFederate
    from .frequency import FrequencyRange

BandKey = Tuple[int, int]
LinkKey = Tuple[int, int, BandKey]


class LinkData(HLAObject, meta_field=HLAObjectClassAnnotation()):
    name: Annotated[Optional[str], HLAAttributeAnnotation(
        HLAunicodeString, order="Receive", semantics="链路名称"
    )] = Field(None)
    from_uid: Annotated[int, HLAAttributeAnnotation(
        HLAinteger32BE, order="Receive", semantics="起始节点ID"
    )]
    to_uid: Annotated[int, HLAAttributeAnnotation(
        HLAinteger32BE, order="Receive", semantics="目标节点ID"
    )]
    from_rxid: Annotated[Optional[int], HLAAttributeAnnotation(
        HLAinteger32BE, order="Receive", semantics="起始节点接收机 ID"
    )] = Field(None)
    to_rxid: Annotated[Optional[int], HLAAttributeAnnotation(
        HLAinteger32BE, order="Receive", semantics="目标节点接收机 ID"
    )] = Field(None)
    distance: Annotated[Optional[float], HLAAttributeAnnotation(
        HLAfloat64BE, order="Receive", semantics="距离"
    )] = Field(None)
    freq_band: Annotated[FrequencyBand, HLAAttributeAnnotation(
        FrequencyBand, order="Receive", semantics="工作频段"
    )]
    path_loss: Annotated[Optional[float], HLAAttributeAnnotation(
        HLAfloat64BE, order="Receive", semantics="路损"
    )] = Field(None)

    @property
    def edge(self) -> Tuple[int, int]:
        return (self.from_uid, self.to_uid)

    @property
    def key(self) -> LinkKey:
        return (
            self.from_uid,
            self.to_uid,
            self.freq_band.__tuple__(),
        )

    @property
    def freq(self) -> int:
        return int(self.freq_band.midpoint)


class LinkDataHandler(MutableMapping[ObjectInstanceHandle, Optional[LinkData]]):
    def __init__(
        self,
        link_datas: Iterable[LinkData] = (),
        after_discover: Optional[Callable[[ObjectInstanceHandle], None]] = None,
        after_add: Optional[Callable[[LinkData], None]] = None,
        after_reflect: Optional[Callable[[LinkData], None]] = None,
        after_remove: Optional[Callable[[LinkData], None]] = None,
        freq_ranges: Iterable["FrequencyRange"] = (),
    ):
        super().__init__()
        self._data: Dict[ObjectInstanceHandle, Optional[LinkData]] = {}
        self.key_map: Dict[LinkKey, LinkData] = {}
        self.freq_index: FrequencyTileIndex[LinkData] = FrequencyTileIndex(freq_ranges=freq_ranges)
        self.rx_endpoint_map: Dict[int, Dict[int, List[LinkData]]] = defaultdict(lambda: defaultdict(list))
        self._updated_lru: LRUContainer[ObjectInstanceHandle] = LRUContainer()
        self.after_discover = after_discover
        self.after_add = after_add
        self.after_reflect = after_reflect
        self.after_remove = after_remove
        for link_data in link_datas:
            if link_data._instance_handle is not None:
                self[link_data._instance_handle] = link_data

    def __getitem__(self, key: Union[ObjectInstanceHandle, LinkKey]) -> Optional[LinkData]:
        if isinstance(key, ObjectInstanceHandle):
            return self._data[key]
        if isinstance(key, tuple) and len(key) == 3:
            return self.key_map.get(key)
        raise KeyError("Key must be an ObjectInstanceHandle or link key")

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

    def __iter__(self) -> MappingIterator[ObjectInstanceHandle]:
        return iter(self._data)
    
    def __len__(self) -> int:
        return len(self._data)

    def values(self):
        return self._data.values()

    def get_least_recent_updated(self) -> Optional[LinkData]:
        for _ in range(len(self._updated_lru)):
            handle = self._updated_lru.get_least_recent()
            if handle is None:
                return None
            self._updated_lru.set_used(handle)
            link_data = self._data.get(handle)
            if link_data is not None:
                return link_data
        return None

    @staticmethod
    def get_key(link_data: LinkData) -> LinkKey:
        return link_data.key

    @cached_property
    def _index_attr_handles(self) -> frozenset[AttributeHandle]:
        return frozenset({
            LinkData._attrs_to_handles["from_uid"],
            LinkData._attrs_to_handles["to_uid"],
            LinkData._attrs_to_handles["from_rxid"],
            LinkData._attrs_to_handles["to_rxid"],
            LinkData._attrs_to_handles["freq_band"],
        })

    def _index_attrs_changed(self, attr_values: Dict[AttributeHandle, bytes]) -> bool:
        return any(handle in attr_values for handle in self._index_attr_handles)

    def _index_rx_endpoint(self, rxid: Optional[int], peer_uid: int, link_data: LinkData) -> None:
        if rxid is None:
            return
        links = self.rx_endpoint_map[rxid][peer_uid]
        if link_data not in links:
            links.append(link_data)

    def _unindex_rx_endpoint(self, rxid: Optional[int], peer_uid: int, link_data: LinkData) -> None:
        if rxid is None:
            return
        peer_links = self.rx_endpoint_map.get(rxid)
        if not peer_links:
            return
        links = peer_links.get(peer_uid)
        if not links:
            return
        if link_data in links:
            links.remove(link_data)
        if not links:
            peer_links.pop(peer_uid, None)
        if not peer_links:
            self.rx_endpoint_map.pop(rxid, None)

    def _index_link(self, link_data: LinkData) -> None:
        self.key_map[link_data.key] = link_data
        self.freq_index.add(link_data, link_data.freq_band)
        self._index_rx_endpoint(getattr(link_data, "from_rxid", None), link_data.to_uid, link_data)
        self._index_rx_endpoint(getattr(link_data, "to_rxid", None), link_data.from_uid, link_data)

    def _unindex_link(self, link_data: LinkData) -> None:
        key = link_data.key
        if self.key_map.get(key) is link_data:
            self.key_map.pop(key, None)
        self.freq_index.remove(link_data, link_data.freq_band)
        self._unindex_rx_endpoint(getattr(link_data, "from_rxid", None), link_data.to_uid, link_data)
        self._unindex_rx_endpoint(getattr(link_data, "to_rxid", None), link_data.from_uid, link_data)

    def get_link(self, from_uid: int, to_uid: int, freq_band: FrequencyBand) -> Optional[LinkData]:
        return self.key_map.get((from_uid, to_uid, freq_band.__tuple__()))

    def get_rx_endpoint_peer(
        self,
        rxid: int,
        peer_uid: int,
        freq_band: Optional[FrequencyBand] = None,
    ) -> Optional[LinkData]:
        links = self.rx_endpoint_map.get(rxid, {}).get(peer_uid, ())
        if freq_band is None:
            return next(iter(links), None)
        return next(
            (
                link_data for link_data in links
                if link_data.freq_band.check_overlap(freq_band)
            ),
            None,
        )

    def iter_overlapping(self, freq_band: FrequencyBand) -> Iterable[LinkData]:
        return (
            link_data for link_data in self.freq_index.iter_candidates(freq_band)
            if link_data.freq_band.check_overlap(freq_band)
        )

    def get_endpoint_links(
        self,
        uid: int,
        freq_band: Optional[FrequencyBand] = None,
    ) -> List[LinkData]:
        if freq_band is None:
            links = self.key_map.values()
        else:
            links = self.iter_overlapping(freq_band)
        return [
            link_data for link_data in links
            if link_data.from_uid == uid or link_data.to_uid == uid
        ]

    def find_rx_path(
        self,
        from_uid: int,
        to_uid: int,
        rxid: int,
        freq_band: FrequencyBand,
    ) -> Optional[LinkData]:
        rx_host_uid = to_uid
        edge_from_uid, edge_to_uid = sorted((from_uid, to_uid))
        for link_data in self.iter_overlapping(freq_band):
            if link_data.from_uid != edge_from_uid or link_data.to_uid != edge_to_uid:
                continue
            if (
                link_data.from_uid == rx_host_uid
                and getattr(link_data, "from_rxid", None) == rxid
            ):
                return link_data
            if (
                link_data.to_uid == rx_host_uid
                and getattr(link_data, "to_rxid", None) == rxid
            ):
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
    ) -> Optional[LinkData]:
        logging.debug("移除链路实例: %s", handle)
        instance = self.pop(handle, None)
        if instance is not None and self.after_remove:
            self.after_remove(instance)
        return instance

    def on_reflect(
        self,
        federate: HLAFederate,
        handle: ObjectInstanceHandle,
        attr_values: Dict[AttributeHandle, bytes]
    ) -> None:
        if handle not in self:
            return
        if self[handle] is None:
            instance = LinkData.from_attrs(attr_values, handle)
            self[handle] = instance
            logging.debug("已创建链路实例: %s", instance.key)
            if self.after_add:
                self.after_add(instance)
        else:
            instance = self[handle]
            if self._index_attrs_changed(attr_values):
                self._unindex_link(instance)
                instance.decode(attr_values)
                self._index_link(instance)
            else:
                instance.decode(attr_values)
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
