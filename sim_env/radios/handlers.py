from collections import deque
from typing import TYPE_CHECKING, Iterable, Iterator

from .frequency_index import FrequencyTileIndex

if TYPE_CHECKING:
    from ..interactions import RadioEmission
    from .frequency import FrequencyRange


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
        self.freq_index: FrequencyTileIndex["RadioEmission"] = FrequencyTileIndex(
            tile_width_hz=tile_width_hz,
            freq_ranges=freq_ranges,
        )
        for emission in emissions:
            self.append(emission)

    def _index_emission(self, emission: "RadioEmission") -> None:
        self.freq_index.add(emission, emission.freq_band)

    def _unindex_emission(self, emission: "RadioEmission") -> None:
        self.freq_index.remove(emission, emission.freq_band)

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
        for emission in self.freq_index.iter_candidates(signal.freq_band):
            if emission.start_time >= signal.end_time:
                continue
            if emission.freq_band.check_overlap(signal.freq_band):
                yield emission
