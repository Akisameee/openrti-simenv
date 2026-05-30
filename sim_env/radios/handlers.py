from collections import deque
from typing import TYPE_CHECKING, Iterable, Iterator

from .frequency_index import FrequencyTileIndex

if TYPE_CHECKING:
    from ..interactions import RadioSignal
    from .frequency import FrequencyRange


class RadioSignalHandler(deque):
    def __init__(
        self,
        signals: Iterable["RadioSignal"] = (),
        tile_width_hz: int = 100_000,
        freq_ranges: Iterable["FrequencyRange"] = (),
    ) -> None:
        super().__init__()
        if tile_width_hz <= 0:
            raise ValueError("tile_width_hz must be positive")
        self.freq_index: FrequencyTileIndex["RadioSignal"] = FrequencyTileIndex(
            tile_width_hz=tile_width_hz,
            freq_ranges=freq_ranges,
        )
        for signal in signals:
            self.append(signal)

    def _index_signal(self, signal: "RadioSignal") -> None:
        self.freq_index.add(signal, signal.freq_band)

    def _unindex_signal(self, signal: "RadioSignal") -> None:
        self.freq_index.remove(signal, signal.freq_band)

    def append(self, signal: "RadioSignal") -> None:
        insert_idx = len(self)
        while insert_idx > 0 and signal.end_time < self[insert_idx - 1].end_time:
            insert_idx -= 1
        self.insert(insert_idx, signal)
        self._index_signal(signal)

    def popleft(self) -> "RadioSignal":
        signal = super().popleft()
        self._unindex_signal(signal)
        return signal

    @property
    def next_signal_end_time(self) -> float | None:
        if not self:
            return None
        return self[0].end_time

    def pop_ready(self, time: float) -> list["RadioSignal"]:
        signals = []
        while self and self[0].end_time <= time:
            signals.append(self.popleft())
        return signals

    def prune_before(self, time: float) -> None:
        while self and self[0].end_time <= time:
            self.popleft()

    def iter_overlapping(self, signal: "RadioSignal") -> Iterator["RadioSignal"]:
        for candidate_signal in self.freq_index.iter_candidates(signal.freq_band):
            if candidate_signal.start_time >= signal.end_time:
                continue
            if candidate_signal.freq_band.check_overlap(signal.freq_band):
                yield candidate_signal
