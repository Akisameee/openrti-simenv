from rti1516e import ObjectInstanceHandle, AttributeHandle
import logging
from collections import defaultdict
from collections.abc import Iterator as MappingIterator, MutableMapping
from functools import cached_property
from typing import TYPE_CHECKING, Callable, Dict, Iterable, List, Optional, Set, Union

from hla import HLAFederate

from .base import RadioPath, RadioPathKey, RadioRxPathKey
from ..base import FrequencyBand
from ..frequency_index import FrequencyTileIndex
from ..utils import contains_identity, remove_identity
from ...utils import LRUContainer

if TYPE_CHECKING:
    from ...transmit_federate import TransmitFederate
    from ..frequency import FrequencyRange


class RadioPathHandler(MutableMapping[ObjectInstanceHandle, Optional[RadioPath]]):
    def __init__(
        self,
        radio_paths: Iterable[RadioPath] = (),
        after_discover: Optional[Callable[[ObjectInstanceHandle], None]] = None,
        after_add: Optional[Callable[[RadioPath], None]] = None,
        after_reflect: Optional[Callable[[RadioPath], None]] = None,
        after_remove: Optional[Callable[[RadioPath], None]] = None,
        freq_ranges: Iterable["FrequencyRange"] = (),
    ):
        super().__init__()
        self._data: Dict[ObjectInstanceHandle, Optional[RadioPath]] = {}
        self.key_map: Dict[RadioPathKey, RadioPath] = {}
        self.freq_index: FrequencyTileIndex[RadioPath] = FrequencyTileIndex(freq_ranges=freq_ranges)
        self.rx_endpoint_map: Dict[int, Dict[int, List[RadioPath]]] = defaultdict(lambda: defaultdict(list))
        self.rx_path_map: Dict[RadioRxPathKey, RadioPath] = {}
        self._updated_lru: LRUContainer[ObjectInstanceHandle] = LRUContainer()
        self.after_discover = after_discover
        self.after_add = after_add
        self.after_reflect = after_reflect
        self.after_remove = after_remove
        for radio_path in radio_paths:
            if radio_path._instance_handle is not None:
                self[radio_path._instance_handle] = radio_path

    def __getitem__(self, key: Union[ObjectInstanceHandle, RadioPathKey]) -> Optional[RadioPath]:
        if isinstance(key, ObjectInstanceHandle):
            return self._data[key]
        if isinstance(key, tuple) and len(key) == 3:
            return self.key_map.get(key)
        raise KeyError("Key must be an ObjectInstanceHandle or link key")

    def __setitem__(self, key: ObjectInstanceHandle, value: Optional[RadioPath]) -> None:
        if value is not None and not isinstance(value, RadioPath):
            raise ValueError("Value must be an instance of RadioPath or None")
        old_value = self._data.get(key)
        if old_value is not None:
            self._unindex_link(old_value)
        self._data[key] = value
        self._updated_lru.add(key)
        if value is not None:
            self._index_link(value)

    def __delitem__(self, key: ObjectInstanceHandle) -> None:
        radio_path = self._data.get(key)
        if radio_path is not None:
            self._unindex_link(radio_path)
        self._updated_lru.remove(key)
        del self._data[key]

    def __iter__(self) -> MappingIterator[ObjectInstanceHandle]:
        return iter(self._data)
    
    def __len__(self) -> int:
        return len(self._data)

    def values(self):
        return self._data.values()

    def get_least_recent_updated(self) -> Optional[RadioPath]:
        for _ in range(len(self._updated_lru)):
            handle = self._updated_lru.get_least_recent()
            if handle is None:
                return None
            self._updated_lru.set_used(handle)
            radio_path = self._data.get(handle)
            if radio_path is not None:
                return radio_path
        return None

    @staticmethod
    def get_key(radio_path: RadioPath) -> RadioPathKey:
        return radio_path.key

    @cached_property
    def _index_attr_handles(self) -> frozenset[AttributeHandle]:
        return frozenset({
            RadioPath._attrs_to_handles["from_uid"],
            RadioPath._attrs_to_handles["to_uid"],
            RadioPath._attrs_to_handles["from_rxid"],
            RadioPath._attrs_to_handles["to_rxid"],
            RadioPath._attrs_to_handles["freq_band"],
        })

    def _index_attrs_changed(self, attr_values: Dict[AttributeHandle, bytes]) -> bool:
        return any(handle in attr_values for handle in self._index_attr_handles)

    def _index_rx_endpoint(self, rxid: Optional[int], peer_uid: int, radio_path: RadioPath) -> None:
        if rxid is None:
            return
        links = self.rx_endpoint_map[rxid][peer_uid]
        if not contains_identity(links, radio_path):
            links.append(radio_path)
        self.rx_path_map[(rxid, peer_uid, radio_path.freq_band.__tuple__())] = radio_path

    def _unindex_rx_endpoint(self, rxid: Optional[int], peer_uid: int, radio_path: RadioPath) -> None:
        if rxid is None:
            return
        path_key = (rxid, peer_uid, radio_path.freq_band.__tuple__())
        if self.rx_path_map.get(path_key) is radio_path:
            self.rx_path_map.pop(path_key, None)
        peer_links = self.rx_endpoint_map.get(rxid)
        if not peer_links:
            return
        links = peer_links.get(peer_uid)
        if not links:
            return
        remove_identity(links, radio_path)
        if not links:
            peer_links.pop(peer_uid, None)
        if not peer_links:
            self.rx_endpoint_map.pop(rxid, None)

    def _index_link(self, radio_path: RadioPath) -> None:
        self.key_map[radio_path.key] = radio_path
        self.freq_index.add(radio_path, radio_path.freq_band)
        self._index_rx_endpoint(getattr(radio_path, "from_rxid", None), radio_path.to_uid, radio_path)
        self._index_rx_endpoint(getattr(radio_path, "to_rxid", None), radio_path.from_uid, radio_path)

    def _unindex_link(self, radio_path: RadioPath) -> None:
        key = radio_path.key
        if self.key_map.get(key) is radio_path:
            self.key_map.pop(key, None)
        self.freq_index.remove(radio_path, radio_path.freq_band)
        self._unindex_rx_endpoint(getattr(radio_path, "from_rxid", None), radio_path.to_uid, radio_path)
        self._unindex_rx_endpoint(getattr(radio_path, "to_rxid", None), radio_path.from_uid, radio_path)

    def get_link(self, from_uid: int, to_uid: int, freq_band: FrequencyBand) -> Optional[RadioPath]:
        return self.key_map.get((from_uid, to_uid, freq_band.__tuple__()))

    def get_rx_endpoint_peer(
        self,
        rxid: int,
        peer_uid: int,
        freq_band: Optional[FrequencyBand] = None,
    ) -> Optional[RadioPath]:
        links = self.rx_endpoint_map.get(rxid, {}).get(peer_uid, ())
        if freq_band is None:
            return next(iter(links), None)
        return next(
            (
                radio_path for radio_path in links
                if radio_path.freq_band.check_overlap(freq_band)
            ),
            None,
        )

    def iter_overlapping(self, freq_band: FrequencyBand) -> Iterable[RadioPath]:
        return (
            radio_path for radio_path in self.freq_index.iter_candidates(freq_band)
            if radio_path.freq_band.check_overlap(freq_band)
        )

    def get_endpoint_links(
        self,
        uid: int,
        freq_band: Optional[FrequencyBand] = None,
    ) -> List[RadioPath]:
        if freq_band is None:
            links = self.key_map.values()
        else:
            links = self.iter_overlapping(freq_band)
        return [
            radio_path for radio_path in links
            if radio_path.from_uid == uid or radio_path.to_uid == uid
        ]

    def find_rx_path(
        self,
        from_uid: int,
        to_uid: int,
        rxid: int,
        freq_band: FrequencyBand,
    ) -> Optional[RadioPath]:
        return self.rx_path_map.get((rxid, from_uid, freq_band.__tuple__()))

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
    ) -> Optional[RadioPath]:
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
            instance = RadioPath.from_attrs(attr_values, handle)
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
        radio_path = self.get(handle)
        if radio_path:
            radio_path.sync_attrs(federate.ambassador, attrs)
