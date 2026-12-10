from collections import deque
from dataclasses import dataclass
import heapq
from typing import TYPE_CHECKING, Iterable, Iterator

from .utils import FrequencyTileIndex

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


class RadioSignalHandler:
    def __init__(
        self,
        signals: Iterable[PendingRadioSignal] = (),
        tile_width_hz: int = 100_000,
        freq_ranges: Iterable["FrequencyRange"] = (),
    ) -> None:
        super().__init__()
        if tile_width_hz <= 0:
            raise ValueError("tile_width_hz must be positive")
        # 频率索引：保存仍可能作为干扰源的全部 pending，用于按频段查候选。
        self.freq_index: FrequencyTileIndex[PendingRadioSignal] = FrequencyTileIndex(
            tile_width_hz=tile_width_hz,
            freq_ranges=freq_ranges,
        )
        # 按结算顺序保存仍可能干扰其他信号的历史记录。
        self.processed_signals: deque[PendingRadioSignal] = deque()
        # 最小开始时间堆：只保存有接收候选的 pending，用于决定已结束干扰源最早能清理到哪里。
        self.start_heap: list[tuple[float, int, PendingRadioSignal]] = []
        # 堆有效性集合：标记 start_heap 中仍未判收的 pending，heap 中间元素用懒删除处理。
        self.live_pending: set[PendingRadioSignal] = set()
        for pending in signals:
            self.append(pending)

    def _index_signal(self, pending: PendingRadioSignal) -> None:
        self.freq_index.add(pending, pending.signal.freq_band)

    def _unindex_signal(self, pending: PendingRadioSignal) -> None:
        self.freq_index.remove(pending, pending.signal.freq_band)

    def prune_before(self, time: float) -> None:
        while self.processed_signals and self.processed_signals[0].end_time <= time:
            self._unindex_signal(self.processed_signals.popleft())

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
        self._index_signal(pending)
        if not pending.rx_candidates:
            return
        self.live_pending.add(pending)
        heapq.heappush(self.start_heap, (pending.start_time, id(pending), pending))

    def mark_processed(self, pending: PendingRadioSignal) -> None:
        self.live_pending.discard(pending)
        self.processed_signals.append(pending)
    
    def min_start_time(self) -> float | None:
        while self.start_heap and self.start_heap[0][2] not in self.live_pending:
            heapq.heappop(self.start_heap)
        if not self.start_heap:
            return None
        return self.start_heap[0][0]
