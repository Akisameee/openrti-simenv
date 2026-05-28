from collections import defaultdict, deque
import logging
from collections.abc import Iterator as MappingIterator, MutableMapping
from typing import (
    TYPE_CHECKING,
    Callable,
    DefaultDict,
    Dict,
    Generic,
    Iterable,
    Iterator,
    List,
    Optional,
    Set,
    Tuple,
    Type,
    TypeVar,
    Union,
)
from rti1516e import AttributeHandle, ObjectInstanceHandle

from hla import HLAFederate
from .base import EmbeddedSystem

if TYPE_CHECKING:
    from ..interactions import RadioEmission
    from .base import FrequencyBand
    from .frequency import FrequencyRange
    from .receiver import RadioReceiver
    from .transmitter import RadioTransmitter

TileKey = Tuple[int, int]
RadioTargetKey = Tuple[int, int, Tuple[int, int]]
RadioT = TypeVar("RadioT", bound=EmbeddedSystem)


class RadioDeviceHandler(MutableMapping[ObjectInstanceHandle, Optional[RadioT]], Generic[RadioT]):
    def __init__(
        self,
        radio_cls: Type[RadioT],
        id_attr: str,
        radios: Iterable[RadioT] = (),
        after_discover: Optional[Callable[[ObjectInstanceHandle], None]] = None,
        after_add: Optional[Callable[[RadioT], None]] = None,
        after_reflect: Optional[Callable[[Optional[RadioTargetKey], RadioT, Dict[AttributeHandle, bytes]], None]] = None,
        after_remove: Optional[Callable[[RadioT], None]] = None,
    ) -> None:
        super().__init__()
        self.radio_cls = radio_cls
        self.id_attr = id_attr
        self._data: Dict[ObjectInstanceHandle, Optional[RadioT]] = {}
        self.id_map: Dict[int, RadioT] = {}
        self.host_map: Dict[int, List[RadioT]] = defaultdict(list)
        self.target_map: Dict[RadioTargetKey, RadioT] = {}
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

    def _radio_id(self, radio: RadioT) -> int:
        return getattr(radio, self.id_attr)

    def _target_key(self, radio: RadioT) -> Optional[RadioTargetKey]:
        target_uid = getattr(radio, "target_uid", -1)
        freq_band = getattr(radio, "freq_band", None)
        if target_uid == -1 or freq_band is None or freq_band.bandwidth <= 0:
            return None
        return radio.host_uid, target_uid, freq_band.__tuple__()

    def _index_radio(self, radio: RadioT) -> None:
        radio_id = self._radio_id(radio)
        existing = self.id_map.get(radio_id)
        if existing is not None and existing is not radio:
            raise ValueError(f"Duplicate {self.id_attr}: {radio_id}")
        self.id_map[radio_id] = radio
        self.host_map[radio.host_uid].append(radio)
        target_key = self._target_key(radio)
        if target_key is not None:
            self.target_map[target_key] = radio

    def _unindex_radio(self, radio: RadioT) -> None:
        radio_id = self._radio_id(radio)
        if self.id_map.get(radio_id) is radio:
            self.id_map.pop(radio_id, None)
        host_radios = self.host_map.get(radio.host_uid)
        if host_radios and radio in host_radios:
            host_radios.remove(radio)
            if not host_radios:
                self.host_map.pop(radio.host_uid, None)
        target_key = self._target_key(radio)
        if target_key is not None and self.target_map.get(target_key) is radio:
            self.target_map.pop(target_key, None)

    def get_radio(self, radio_id: int) -> Optional[RadioT]:
        return self.id_map.get(radio_id)

    def get_host_radios(self, host_uid: int) -> List[RadioT]:
        return list(self.host_map.get(host_uid, ()))

    def get_target_radio(
        self,
        host_uid: int,
        target_uid: int,
        freq_band: "FrequencyBand",
    ) -> Optional[RadioT]:
        return self.target_map.get((host_uid, target_uid, freq_band.__tuple__()))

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
                self._radio_id(instance),
            )
            if self.after_add:
                self.after_add(instance)
            return

        instance = self[handle]
        old_target_key = self._target_key(instance)
        self._unindex_radio(instance)
        instance.decode(attr_values)
        self._index_radio(instance)
        if self.after_reflect:
            self.after_reflect(old_target_key, instance, attr_values)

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

        super().__init__(RadioTransmitter, "txid", radios, **kwargs)


class RadioReceiverHandler(RadioDeviceHandler["RadioReceiver"]):
    def __init__(self, radios: Iterable["RadioReceiver"] = (), **kwargs) -> None:
        from .receiver import RadioReceiver

        super().__init__(RadioReceiver, "rxid", radios, **kwargs)


class RadioEmissionHandler(deque):
    def __init__(
        self,
        emissions: Iterable["RadioEmission"] = (),
        tile_width_hz: int = 100_000,
        freq_ranges: Iterable["FrequencyRange"] = (),
    ) -> None:
        super().__init__()
        if tile_width_hz <= 0:
            raise ValueError("tile_width_hz must be positive")
        self.tile_width_hz = tile_width_hz
        self.freq_ranges: List["FrequencyRange"] = list(freq_ranges)
        self.tile_map: DefaultDict[TileKey, deque["RadioEmission"]] = defaultdict(deque)
        for emission in emissions:
            self.append(emission)

    def _fallback_tile_range(self, freq_band: "FrequencyBand") -> Iterator[TileKey]:
        start = freq_band.freq_min // self.tile_width_hz
        stop = (freq_band.freq_max - 1) // self.tile_width_hz + 1
        for tile in range(start, stop):
            yield (-1, tile)

    def _range_tile_range(self, range_idx: int, freq_band: "FrequencyBand") -> Iterator[TileKey]:
        freq_range = self.freq_ranges[range_idx]
        freq_min = int(freq_range.freq_min)
        freq_max = int(freq_range.freq_max)
        interval = int(freq_range.split_interval)
        if interval <= 0:
            return
        start_freq = max(freq_band.freq_min, freq_min)
        stop_freq = min(freq_band.freq_max, freq_max)
        if stop_freq <= start_freq:
            return
        start = (start_freq - freq_min) // interval
        stop = (stop_freq - 1 - freq_min) // interval + 1
        for tile in range(start, stop):
            yield (range_idx, tile)

    def _tile_keys(self, freq_band: "FrequencyBand") -> List[TileKey]:
        if freq_band.freq_max <= freq_band.freq_min:
            return []
        keys: List[TileKey] = []
        for range_idx in range(len(self.freq_ranges)):
            keys.extend(self._range_tile_range(range_idx, freq_band))
        if not keys:
            keys.extend(self._fallback_tile_range(freq_band))
        return keys

    def _index_emission(self, emission: "RadioEmission") -> None:
        for tile in self._tile_keys(emission.freq_band):
            self.tile_map[tile].append(emission)

    def _unindex_emission(self, emission: "RadioEmission") -> None:
        for tile in self._tile_keys(emission.freq_band):
            bucket = self.tile_map.get(tile)
            if not bucket:
                continue
            if bucket[0] is not emission:
                raise ValueError("Radio emission tile queue is out of sync")
            bucket.popleft()
            if not bucket:
                self.tile_map.pop(tile, None)

    def append(self, emission: "RadioEmission") -> None:
        if self and emission.start_time < self[-1].start_time:
            raise ValueError(
                f"Radio emissions are not monotonic by start_time: "
                f"new={emission.start_time}, last={self[-1].start_time}"
            )
        super().append(emission)
        self._index_emission(emission)

    def popleft(self) -> "RadioEmission":
        emission = super().popleft()
        self._unindex_emission(emission)
        return emission

    def prune_before(self, time: float) -> None:
        while self and self[0].end_time <= time:
            self.popleft()

    def iter_overlapping(self, signal: "RadioEmission") -> Iterator["RadioEmission"]:
        seen: set[int] = set()
        for tile in self._tile_keys(signal.freq_band):
            bucket = self.tile_map.get(tile)
            if not bucket:
                continue
            for emission in bucket:
                if emission.start_time >= signal.end_time:
                    break
                emission_id = id(emission)
                if emission_id in seen:
                    continue
                seen.add(emission_id)
                if emission.freq_band.check_overlap(signal.freq_band):
                    yield emission
