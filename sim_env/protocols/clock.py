from math import isfinite
from typing import Callable


class ProtocolClock:
    """由 RTI 时间驱动的终端时钟；网络时刻可校准，单调计时不受校时影响。"""

    def __init__(self, time_provider: Callable[[], float], *, offset: float = 0.0) -> None:
        if not isfinite(offset):
            raise ValueError('clock offset must be finite')
        self._time_provider = time_provider
        self._offset = offset

    @property
    def time(self) -> float:
        """网络时刻，单位秒，用于 TDMA 和报文时间声明。"""
        return self.to_local(self._time_provider())

    @property
    def monotonic_time(self) -> float:
        """单调计时，单位秒，用于间隔和超时；当前与 RTI 时间同速。"""
        return self.to_monotonic(self._time_provider())

    def to_monotonic(self, time: float) -> float:
        """将 RTI 事件时刻转换为单调计时，保持其发生时刻而非处理时刻。"""
        return time

    def to_local(self, time: float) -> float:
        return time + self._offset

    def to_sim(self, time: float) -> float:
        return time - self._offset

    def set_time(self, time: float) -> None:
        offset = time - self._time_provider()
        if not isfinite(offset):
            raise ValueError('clock offset must be finite')
        self._offset = offset
