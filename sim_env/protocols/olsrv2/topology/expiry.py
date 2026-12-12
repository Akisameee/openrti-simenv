"""Deadline tracking for fixed hold times and independently renewed groups."""
from collections import OrderedDict
from math import inf


class HoldTimes(OrderedDict):
    """Insertion order is expiry order for one fixed hold time and monotonic clock."""

    def remember(self, key, expires: float) -> bool:
        if key in self:
            return False
        self[key] = expires
        return True

    def refresh(self, key, expires: float):
        self[key] = expires
        self.move_to_end(key)

    @property
    def next_expiry(self) -> float:
        return next(iter(self.values()), inf)

    def expire(self, now: float):
        while self.next_expiry <= now:
            self.popitem(last=False)


class Deadlines[K]:
    """Index links or originators by their next deadline. Renewal replaces the old deadline."""

    def __init__(self):
        self._times: dict[K, float] = {}
        self._groups: dict[float, set[K]] = {}
        self._next: float | None = inf

    @property
    def next_expiry(self) -> float:
        if self._next is None:
            self._next = min(self._groups, default=inf)
        return self._next

    def set(self, key: K, deadline: float):
        if self._times.get(key) == deadline:
            return
        self.discard(key)
        self._times[key] = deadline
        self._groups.setdefault(deadline, set()).add(key)
        if self._next is not None and deadline < self._next:
            self._next = deadline

    def discard(self, key: K):
        deadline = self._times.pop(key, None)
        if deadline is None:
            return
        group = self._groups[deadline]
        group.remove(key)
        if not group:
            del self._groups[deadline]
            if self._next == deadline:
                self._next = None

    def due(self, deadline: float) -> tuple[K, ...]:
        """Topology visits every distinct deadline in order, including on a time jump."""
        return tuple(self._groups.get(deadline, ()))
