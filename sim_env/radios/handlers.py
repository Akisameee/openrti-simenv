from dataclasses import dataclass
import heapq
from typing import TYPE_CHECKING, Iterable, Iterator

from .frequency_index import FrequencyTileIndex

if TYPE_CHECKING:
    from ..interactions import RadioSignal
    from .frequency import FrequencyRange
    from .devices import RadioReceiver


@dataclass(slots=True, eq=False)
class PendingRadioSignal:
    signal: "RadioSignal"
    start_time: float
    end_time: float
    rx_candidates: tuple["RadioReceiver", ...]

    def time_overlap_duration(self, other: "PendingRadioSignal") -> float:
        overlap_start = max(self.start_time, other.start_time)
        overlap_end = min(self.end_time, other.end_time)
        return max(0.0, overlap_end - overlap_start)

    def time_overlap_ratio(self, other: "PendingRadioSignal") -> float:
        duration = self.signal.duration
        if duration <= 0.0:
            return 0.0
        return self.time_overlap_duration(other) / duration

    def time_overlaps(self, other: "PendingRadioSignal") -> bool:
        return self.time_overlap_duration(other) > 0.0


class PendingRadioSignalHandler:
    def __init__(
        self,
        signals: Iterable[PendingRadioSignal] = (),
        tile_width_hz: int = 100_000,
        freq_ranges: Iterable["FrequencyRange"] = (),
    ) -> None:
        super().__init__()
        if tile_width_hz <= 0:
            raise ValueError("tile_width_hz must be positive")
        self.freq_index: FrequencyTileIndex[PendingRadioSignal] = FrequencyTileIndex(
            tile_width_hz=tile_width_hz,
            freq_ranges=freq_ranges,
        )
        self.active_by_end: list[PendingRadioSignal] = []
        self.next_prune_idx = 0
        self.pending_by_end: list[PendingRadioSignal] = []
        self.start_heap: list[tuple[float, int, PendingRadioSignal]] = []
        self.live_pending: set[PendingRadioSignal] = set()
        self.next_emit_idx = 0
        for pending in signals:
            self.append(pending)

    def __bool__(self) -> bool:
        return self.next_emit_idx < len(self.pending_by_end)

    def _index_signal(self, pending: PendingRadioSignal) -> None:
        self.freq_index.add(pending, pending.signal.freq_band)

    def _unindex_signal(self, pending: PendingRadioSignal) -> None:
        self.freq_index.remove(pending, pending.signal.freq_band)

    def _compact_active(self) -> None:
        if self.next_prune_idx <= 128 or self.next_prune_idx * 2 <= len(self.active_by_end):
            return
        del self.active_by_end[:self.next_prune_idx]
        self.next_prune_idx = 0

    def _compact_pending(self) -> None:
        if self.next_emit_idx <= 128 or self.next_emit_idx * 2 <= len(self.pending_by_end):
            return
        del self.pending_by_end[:self.next_emit_idx]
        self.next_emit_idx = 0

    def _append_active(self, pending: PendingRadioSignal) -> None:
        insert_idx = len(self.active_by_end)
        while (
            insert_idx > self.next_prune_idx
            and pending.end_time < self.active_by_end[insert_idx - 1].end_time
        ):
            insert_idx -= 1
        self.active_by_end.insert(insert_idx, pending)
        self._index_signal(pending)

    def prune_before(self, time: float) -> None:
        while (
            self.next_prune_idx < len(self.active_by_end)
            and self.active_by_end[self.next_prune_idx].end_time <= time
        ):
            pending = self.active_by_end[self.next_prune_idx]
            self.next_prune_idx += 1
            self._unindex_signal(pending)
        self._compact_active()

    def iter_overlapping(self, pending: PendingRadioSignal) -> Iterator[PendingRadioSignal]:
        signal = pending.signal
        for candidate in self.freq_index.iter_candidates(signal.freq_band):
            if not pending.time_overlaps(candidate):
                continue
            if candidate.signal.freq_band.check_overlap(signal.freq_band):
                yield candidate

    def append(
        self,
        pending: PendingRadioSignal,
    ) -> None:
        self._append_active(pending)
        if not pending.rx_candidates:
            return
        insert_idx = len(self.pending_by_end)
        while (
            insert_idx > self.next_emit_idx
            and pending.end_time < self.pending_by_end[insert_idx - 1].end_time
        ):
            insert_idx -= 1
        self.pending_by_end.insert(insert_idx, pending)
        self.live_pending.add(pending)
        heapq.heappush(self.start_heap, (pending.start_time, id(pending), pending))

    @property
    def next_signal_end_time(self) -> float | None:
        if self.next_emit_idx >= len(self.pending_by_end):
            return None
        return self.pending_by_end[self.next_emit_idx].end_time

    @property
    def min_start_time(self) -> float | None:
        while self.start_heap and self.start_heap[0][2] not in self.live_pending:
            heapq.heappop(self.start_heap)
        if not self.start_heap:
            return None
        return self.start_heap[0][0]

    def pop_ready(self, time: float) -> list[PendingRadioSignal]:
        signals: list[PendingRadioSignal] = []
        while (
            self.next_emit_idx < len(self.pending_by_end)
            and self.pending_by_end[self.next_emit_idx].end_time <= time
        ):
            pending = self.pending_by_end[self.next_emit_idx]
            self.next_emit_idx += 1
            self.live_pending.discard(pending)
            signals.append(pending)
        self._compact_pending()
        return signals
