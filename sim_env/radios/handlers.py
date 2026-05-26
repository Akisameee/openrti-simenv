from collections import deque
from typing import TYPE_CHECKING, Iterable

if TYPE_CHECKING:
    from ..interactions import RadioEmission


class RadioEmissionHandler(deque):
    def __init__(self, emissions: Iterable["RadioEmission"] = ()) -> None:
        super().__init__()
        for emission in emissions:
            self.append(emission)

    def append(self, emission: "RadioEmission") -> None:
        if self and emission.start_time < self[-1].start_time:
            raise ValueError(
                f"Radio emissions are not monotonic by start_time: "
                f"new={emission.start_time}, last={self[-1].start_time}"
            )
        super().append(emission)

    def prune_before(self, time: float) -> None:
        while self and self[0].end_time <= time:
            self.popleft()
