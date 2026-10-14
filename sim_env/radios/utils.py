from collections import defaultdict, deque
from collections.abc import Iterable, Iterator, MutableSequence
from typing import TYPE_CHECKING, DefaultDict, Generic, List, Tuple, TypeVar

if TYPE_CHECKING:
    from .common import FrequencyBand
    from .frequency import FrequencyRange

T = TypeVar("T")
TileKey = Tuple[int, int]


def contains_identity(items: Iterable[T], item: T) -> bool:
    return any(existing is item for existing in items)


def remove_identity(items: MutableSequence[T] | deque[T], item: T) -> bool:
    for idx, existing in enumerate(items):
        if existing is item:
            del items[idx]
            return True
    return False


class FrequencyTileIndex(Generic[T]):
    def __init__(
        self,
        tile_width_hz: int = 100_000,
        freq_ranges: Iterable["FrequencyRange"] = (),
    ) -> None:
        if tile_width_hz <= 0:
            raise ValueError("tile_width_hz must be positive")
        self.tile_width_hz = tile_width_hz
        self.freq_ranges: List["FrequencyRange"] = list(freq_ranges)
        self.tile_map: DefaultDict[TileKey, deque[T]] = defaultdict(deque)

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

    def tile_keys(self, freq_band: "FrequencyBand") -> List[TileKey]:
        if freq_band.freq_max <= freq_band.freq_min:
            return []
        keys: List[TileKey] = []
        for range_idx in range(len(self.freq_ranges)):
            keys.extend(self._range_tile_range(range_idx, freq_band))
        if not keys:
            keys.extend(self._fallback_tile_range(freq_band))
        return keys

    def add(self, item: T, freq_band: "FrequencyBand") -> None:
        for tile in self.tile_keys(freq_band):
            self.tile_map[tile].append(item)

    def remove(self, item: T, freq_band: "FrequencyBand") -> None:
        for tile in self.tile_keys(freq_band):
            bucket = self.tile_map.get(tile)
            if not bucket:
                continue
            if bucket[0] is item:
                bucket.popleft()
            else:
                remove_identity(bucket, item)
            if not bucket:
                self.tile_map.pop(tile, None)

    def iter_candidates(self, freq_band: "FrequencyBand") -> Iterator[T]:
        seen: set[int] = set()
        for tile in self.tile_keys(freq_band):
            bucket = self.tile_map.get(tile)
            if not bucket:
                continue
            for item in bucket:
                item_id = id(item)
                if item_id in seen:
                    continue
                seen.add(item_id)
                yield item
