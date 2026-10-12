from dataclasses import dataclass, field
import heapq
import logging
from itertools import count
from typing import Callable, Hashable, Optional


EventHandle = int
logger = logging.getLogger(__name__)


@dataclass(order=True, slots=True)
class _ScheduledEvent:
    time: float
    priority: int
    sequence: int
    handle: EventHandle = field(compare=False)
    callback: Callable[[], None] = field(compare=False)
    interval: Optional[float] = field(default=None, compare=False)
    owner: Optional[Hashable] = field(default=None, compare=False)
    cancelled: bool = field(default=False, compare=False)


class LogicalTimeScheduler:
    def __init__(self) -> None:
        self._heap: list[_ScheduledEvent] = []
        self._events: dict[EventHandle, _ScheduledEvent] = {}
        self._owner_handles: dict[Hashable, set[EventHandle]] = {}
        self._handle_counter = count()
        self._sequence_counter = count()

    def call_at(
        self,
        time: float,
        callback: Callable[[], None],
        *,
        priority: int = 0,
        owner: Optional[Hashable] = None,
    ) -> EventHandle:
        return self._schedule(time, callback, priority, owner, None)

    def call_every(
        self,
        interval: float,
        callback: Callable[[], None],
        *,
        start_time: float,
        priority: int = 0,
        owner: Optional[Hashable] = None,
    ) -> EventHandle:
        if interval <= 0.0:
            raise ValueError("interval must be positive")
        return self._schedule(start_time, callback, priority, owner, interval)

    def _schedule(
        self,
        time: float,
        callback: Callable[[], None],
        priority: int,
        owner: Optional[Hashable],
        interval: Optional[float],
    ) -> EventHandle:
        handle = next(self._handle_counter)
        event = _ScheduledEvent(
            time=time,
            priority=priority,
            sequence=next(self._sequence_counter),
            handle=handle,
            callback=callback,
            interval=interval,
            owner=owner,
        )
        self._events[handle] = event
        if owner is not None:
            self._owner_handles.setdefault(owner, set()).add(handle)
        heapq.heappush(self._heap, event)
        logger.debug(
            "[scheduler] SCHEDULE handle=%d at=%.9f interval=%s priority=%d owner=%s callback=%s",
            handle, time, interval, priority, owner,
            getattr(callback, "__qualname__", type(callback).__name__),
        )
        return handle

    def cancel(self, handle: EventHandle) -> bool:
        event = self._events.get(handle)
        if event is None or event.cancelled:
            return False
        event.cancelled = True
        self._finish(event)
        logger.debug("[scheduler] CANCEL handle=%d owner=%s", handle, event.owner)
        return True

    def cancel_owner(self, owner: Hashable) -> int:
        handles = tuple(self._owner_handles.get(owner, ()))
        return sum(self.cancel(handle) for handle in handles)

    def run_due(self, time: float) -> int:
        count_run = 0
        self._discard_cancelled_head()
        while self._heap and self._heap[0].time <= time:
            event = heapq.heappop(self._heap)
            if event.cancelled:
                self._discard_cancelled_head()
                continue
            try:
                logger.debug(
                    "[scheduler] EXECUTE handle=%d scheduled=%.9f granted=%.9f late=%.9f owner=%s callback=%s",
                    event.handle, event.time, time, time - event.time, event.owner,
                    getattr(event.callback, "__qualname__", type(event.callback).__name__),
                )
                event.callback()
            except Exception:
                event.cancelled = True
                self._finish(event)
                logger.exception(
                    "[scheduler] FAILED handle=%d scheduled=%.9f granted=%.9f owner=%s",
                    event.handle, event.time, time, event.owner,
                )
                raise
            count_run += 1
            if event.interval is None or event.cancelled:
                self._finish(event)
            else:
                event.time += event.interval
                event.sequence = next(self._sequence_counter)
                heapq.heappush(self._heap, event)
                logger.debug(
                    "[scheduler] REPEAT handle=%d next=%.9f owner=%s",
                    event.handle, event.time, event.owner,
                )
            self._discard_cancelled_head()
        return count_run

    @property
    def next_time(self) -> Optional[float]:
        self._discard_cancelled_head()
        return self._heap[0].time if self._heap else None

    def _discard_cancelled_head(self) -> None:
        while self._heap and self._heap[0].cancelled:
            heapq.heappop(self._heap)

    def _finish(self, event: _ScheduledEvent) -> None:
        self._events.pop(event.handle, None)
        if event.owner is None:
            return
        handles = self._owner_handles.get(event.owner)
        if handles is None:
            return
        handles.discard(event.handle)
        if not handles:
            self._owner_handles.pop(event.owner, None)
