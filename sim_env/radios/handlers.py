from collections import defaultdict, deque
from typing import TYPE_CHECKING, DefaultDict, Deque, Iterable

if TYPE_CHECKING:
    from ..interactions import RadioEmission


class RadioEmissionHandler(deque):
    def __init__(self, emissions: Iterable["RadioEmission"] = ()) -> None:
        super().__init__()
        self.freq_map: DefaultDict[int, Deque["RadioEmission"]] = defaultdict(deque)
        for emission in emissions:
            self.append(emission)

    def append(self, emission: "RadioEmission") -> None:
        if self and emission.start_time < self[-1].start_time:
            raise ValueError(
                f"Radio emissions are not monotonic by start_time: "
                f"new={emission.start_time}, last={self[-1].start_time}"
            )
        super().append(emission)
        self.freq_map[emission.freq].append(emission)

    def popleft(self) -> "RadioEmission":
        emission = super().popleft()
        if emission.freq not in self.freq_map:
            raise ValueError(f"Frequency {emission.freq} not found in freq_map")
        self.freq_map[emission.freq].popleft()
        if not self.freq_map[emission.freq]:
            self.freq_map.pop(emission.freq, None)
        return emission

    def pop(self) -> "RadioEmission":
        emission = super().pop()
        if emission.freq not in self.freq_map:
            raise ValueError(f"Frequency {emission.freq} not found in freq_map")
        self.freq_map[emission.freq].pop()
        if not self.freq_map[emission.freq]:
            self.freq_map.pop(emission.freq, None)
        return emission

    def prune_before(self, time: float) -> None:
        while self and self[0].end_time < time:
            self.popleft()

    def remove(self, emission: "RadioEmission") -> None:
        super().remove(emission)
        if emission.freq not in self.freq_map:
            raise ValueError(f"Frequency {emission.freq} not found in freq_map")
        self.freq_map[emission.freq].remove(emission)
        if not self.freq_map[emission.freq]:
            self.freq_map.pop(emission.freq, None)

    def clear(self) -> None:
        super().clear()
        self.freq_map.clear()
