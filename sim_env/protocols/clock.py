from math import isfinite
from typing import Callable


class ProtocolClock:
    """由 RTI 时间驱动、具有固定偏差的终端本地时钟，单位为秒。"""

    def __init__(self, time_provider: Callable[[], float], *, offset: float = 0.0) -> None:
        if not isfinite(offset):
            raise ValueError('clock offset must be finite')
        self._time_provider = time_provider
        self._offset = offset

    @property
    def time(self) -> float:
        return self.to_local(self._time_provider())

    def to_local(self, time: float) -> float:
        return time + self._offset

    def to_sim(self, time: float) -> float:
        return time - self._offset

    def set_time(self, time: float) -> None:
        offset = time - self._time_provider()
        if not isfinite(offset):
            raise ValueError('clock offset must be finite')
        self._offset = offset
