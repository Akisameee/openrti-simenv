"""Link16 固定专用资源的槽位计算与本机发射预约。"""

from bisect import insort
from math import ceil, isfinite

from ..clock import ProtocolClock
from .config import Link16Resource


class Link16Schedule:
    def __init__(self, clock: ProtocolClock, *, time_origin: float) -> None:
        self.clock = clock
        self.time_origin = time_origin
        # 已提交的 RTI 区间；Clock 调整和组件 reset 都不能撤回这些交互。
        self._reservations: list[tuple[float, float]] = []

    def find_slot(
        self, resource: Link16Resource, earliest: float, now: float, *, word_count: int = 1,
    ) -> tuple[int, float, float]:
        if not isfinite(earliest):
            raise ValueError('Link16 earliest transmit time must be finite')
        if not 0 < word_count <= resource.word_capacity:
            raise ValueError(
                f'Link16 NPG {resource.npg}: {word_count} J-words exceed '
                f'resource capacity {resource.word_capacity}'
            )
        self._reservations = [(start, end) for start, end in self._reservations if end > now]
        slot, start, end = self._next_slot(resource, earliest)
        for reserved_start, reserved_end in self._reservations:
            if start >= reserved_end:
                continue
            if end <= reserved_start:
                break
            slot, start, end = self._next_slot(resource, reserved_end)
        return slot, start, end

    def reserve(self, start: float, end: float) -> None:
        """仅在帧成功提交后记录整个槽，未用完的字容量不再追加独立帧。"""
        insort(self._reservations, (start, end))

    def _next_slot(self, resource: Link16Resource, earliest: float) -> tuple[int, float, float]:
        local_tick = (self.clock.to_local(earliest) - self.time_origin) * 128
        phase, period = resource.phase_slot, resource.period_slots
        recurrence = max(0, ceil((local_tick - phase) / period))
        slot = phase + recurrence * period
        start = self.clock.to_sim(self.time_origin + slot / 128)
        # 换算可能在浮点边界舍入；以实际 RTI 时刻比较，绝不提前发射。
        if start < earliest:
            slot += period
            start = self.clock.to_sim(self.time_origin + slot / 128)
        elif recurrence > 0:
            previous = self.clock.to_sim(self.time_origin + (slot - period) / 128)
            if previous >= earliest:
                slot -= period
                start = previous
        end = self.clock.to_sim(self.time_origin + (slot + 1) / 128)
        return slot, start, end
