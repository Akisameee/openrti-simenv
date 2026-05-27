from collections import defaultdict, deque
from typing import TYPE_CHECKING, DefaultDict, Iterable, Iterator, List, Tuple

if TYPE_CHECKING:
    from ..interactions import RadioEmission
    from .base import FrequencyBand
    from .frequency import FrequencyRange

TileKey = Tuple[int, int]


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
