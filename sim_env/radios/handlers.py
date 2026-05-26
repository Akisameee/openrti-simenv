from collections import defaultdict, deque
from typing import TYPE_CHECKING, DefaultDict, Iterable, Iterator

if TYPE_CHECKING:
    from ..interactions import RadioEmission
    from .base import FrequencyBand


class RadioEmissionHandler(deque):
    def __init__(
        self,
        emissions: Iterable["RadioEmission"] = (),
        tile_width_hz: int = 100_000,
    ) -> None:
        super().__init__()
        if tile_width_hz <= 0:
            raise ValueError("tile_width_hz must be positive")
        self.tile_width_hz = tile_width_hz
        self.tile_map: DefaultDict[int, deque["RadioEmission"]] = defaultdict(deque)
        for emission in emissions:
            self.append(emission)

    def _tile_range(self, freq_band: "FrequencyBand") -> range:
        if freq_band.freq_max <= freq_band.freq_min:
            return range(0, 0)
        start = freq_band.freq_min // self.tile_width_hz
        stop = (freq_band.freq_max - 1) // self.tile_width_hz + 1
        return range(start, stop)

    def _index_emission(self, emission: "RadioEmission") -> None:
        for tile in self._tile_range(emission.freq_band):
            self.tile_map[tile].append(emission)

    def _unindex_emission(self, emission: "RadioEmission") -> None:
        for tile in self._tile_range(emission.freq_band):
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
        for tile in self._tile_range(signal.freq_band):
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
                if emission.freq_band.overlaps(signal.freq_band):
                    yield emission
