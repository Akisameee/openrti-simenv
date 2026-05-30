from collections import defaultdict
import logging
from collections.abc import Iterator as MappingIterator, MutableMapping
from functools import cached_property
from typing import (
    TYPE_CHECKING,
    Callable,
    Dict,
    Generic,
    Iterable,
    Iterator,
    List,
    Optional,
    Set,
    Type,
    TypeVar,
    Union,
)
from rti1516e import AttributeHandle, ObjectInstanceHandle

from hla import HLAFederate
from .base import EmbeddedRadioDevice
from ..frequency_index import FrequencyTileIndex
from ..utils import remove_identity

if TYPE_CHECKING:
    from ..base import FrequencyBand
    from ..frequency import FrequencyRange
    from .receiver import RadioReceiver
    from .transmitter import RadioTransmitter

RadioT = TypeVar("RadioT", bound=EmbeddedRadioDevice)


class RadioDeviceHandler(MutableMapping[ObjectInstanceHandle, Optional[RadioT]], Generic[RadioT]):
    def __init__(
        self,
        radio_cls: Type[RadioT],
        radios: Iterable[RadioT] = (),
        after_discover: Optional[Callable[[ObjectInstanceHandle], None]] = None,
        after_add: Optional[Callable[[RadioT], None]] = None,
        after_reflect: Optional[Callable[[RadioT, Dict[AttributeHandle, bytes]], None]] = None,
        after_remove: Optional[Callable[[RadioT], None]] = None,
        freq_ranges: Iterable["FrequencyRange"] = (),
    ) -> None:
        super().__init__()
        self.radio_cls = radio_cls
        self._data: Dict[ObjectInstanceHandle, Optional[RadioT]] = {}
        self.id_map: Dict[int, RadioT] = {}
        self.host_map: Dict[int, List[RadioT]] = defaultdict(list)
        self.freq_index: FrequencyTileIndex[RadioT] = FrequencyTileIndex(freq_ranges=freq_ranges)
        self.after_discover = after_discover
        self.after_add = after_add
        self.after_reflect = after_reflect
        self.after_remove = after_remove
        for radio in radios:
            if radio._instance_handle is not None:
                self[radio._instance_handle] = radio

    def __getitem__(self, key: Union[ObjectInstanceHandle, int]) -> Optional[RadioT]:
        if isinstance(key, ObjectInstanceHandle):
            return self._data[key]
        if isinstance(key, int):
            return self.get_radio(key)
        raise KeyError("Key must be an ObjectInstanceHandle or radio id")

    def __setitem__(self, key: ObjectInstanceHandle, value: Optional[RadioT]) -> None:
        if value is not None and not isinstance(value, self.radio_cls):
            raise ValueError(f"Value must be an instance of {self.radio_cls.__name__} or None")
        old_value = self._data.get(key)
        if old_value is not None:
            self._unindex_radio(old_value)
        self._data[key] = value
        if value is not None:
            self._index_radio(value)

    def __delitem__(self, key: ObjectInstanceHandle) -> None:
        radio = self._data.get(key)
        if radio is not None:
            self._unindex_radio(radio)
        del self._data[key]

    def __iter__(self) -> MappingIterator[ObjectInstanceHandle]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)

    @cached_property
    def _index_attr_handles(self) -> frozenset[AttributeHandle]:
        return frozenset({
            self.radio_cls._attrs_to_handles["id"],
            self.radio_cls._attrs_to_handles["host_uid"],
            self.radio_cls._attrs_to_handles["freq_band"],
        })

    def _index_attrs_changed(self, attr_values: Dict[AttributeHandle, bytes]) -> bool:
        return any(handle in attr_values for handle in self._index_attr_handles)

    def _index_radio(self, radio: RadioT) -> None:
        existing = self.id_map.get(radio.id)
        if existing is not None and existing is not radio:
            raise ValueError(f"Duplicate radio id: {radio.id}")
        self.id_map[radio.id] = radio
        self.host_map[radio.host_uid].append(radio)
        if radio.active:
            self.freq_index.add(radio, radio.freq_band)

    def _unindex_radio(self, radio: RadioT) -> None:
        if self.id_map.get(radio.id) is radio:
            self.id_map.pop(radio.id, None)
        if radio.active:
            self.freq_index.remove(radio, radio.freq_band)
        host_radios = self.host_map.get(radio.host_uid)
        if host_radios:
            remove_identity(host_radios, radio)
            if not host_radios:
                self.host_map.pop(radio.host_uid, None)

    def get_radio(self, radio_id: int) -> Optional[RadioT]:
        return self.id_map.get(radio_id)

    def get_host_radios(self, host_uid: int) -> List[RadioT]:
        return list(self.host_map.get(host_uid, ()))

    def iter_overlapping(self, freq_band: "FrequencyBand") -> Iterator[RadioT]:
        return (
            radio for radio in self.freq_index.iter_candidates(freq_band)
            if radio.freq_band.check_overlap(freq_band)
        )

    def on_discover(
        self,
        federate: HLAFederate,
        handle: ObjectInstanceHandle,
        name: str,
    ) -> None:
        logging.debug("发现%s实例: %s", self.radio_cls.__name__, handle)
        if handle not in self:
            self[handle] = None
        if self.after_discover:
            self.after_discover(handle)

    def on_remove(
        self,
        federate: HLAFederate,
        handle: ObjectInstanceHandle,
    ) -> Optional[RadioT]:
        logging.debug("移除%s实例: %s", self.radio_cls.__name__, handle)
        instance = self.pop(handle, None)
        if instance is not None and self.after_remove:
            self.after_remove(instance)
        return instance

    def on_reflect(
        self,
        federate: HLAFederate,
        handle: ObjectInstanceHandle,
        attr_values: Dict[AttributeHandle, bytes],
    ) -> None:
        if handle not in self:
            return
        if self[handle] is None:
            instance = self.radio_cls.from_attrs(attr_values, handle)
            self[handle] = instance
            logging.debug(
                "已创建%s实例: %s:%s",
                self.radio_cls.__name__,
                instance.host_uid,
                instance.id,
            )
            if self.after_add:
                self.after_add(instance)
            return

        instance = self[handle]
        if self._index_attrs_changed(attr_values):
            self._unindex_radio(instance)
            instance.decode(attr_values)
            self._index_radio(instance)
        else:
            instance.decode(attr_values)
        if self.after_reflect:
            self.after_reflect(instance, attr_values)

    def on_provide(
        self,
        federate: HLAFederate,
        handle: ObjectInstanceHandle,
        attrs: Set[AttributeHandle],
    ) -> None:
        radio = self.get(handle)
        if radio:
            radio.sync_attrs(federate.ambassador, attrs)


class RadioTransmitterHandler(RadioDeviceHandler["RadioTransmitter"]):
    def __init__(self, radios: Iterable["RadioTransmitter"] = (), **kwargs) -> None:
        from .transmitter import RadioTransmitter
        super().__init__(RadioTransmitter, radios, **kwargs)


class RadioReceiverHandler(RadioDeviceHandler["RadioReceiver"]):
    def __init__(self, radios: Iterable["RadioReceiver"] = (), **kwargs) -> None:
        from .receiver import RadioReceiver
        super().__init__(RadioReceiver, radios, **kwargs)
