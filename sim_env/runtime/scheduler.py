from dataclasses import dataclass, field
import heapq
import logging
from itertools import count
from math import isfinite
from typing import Callable, Hashable, Optional


EventHandle = int | tuple[Hashable | None, str]
EventInterval = float | Callable[[], float]
logger = logging.getLogger(__name__)


@dataclass(order=True, slots=True)
class _ScheduledEvent:
    time: float
    priority: int
    sequence: int
    handle: EventHandle = field(compare=False)
    callback: Callable[[], None] = field(compare=False)
    interval: EventInterval | None = field(default=None, compare=False)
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
        name: str | None = None,
    ) -> EventHandle:
        """Replace a pending event with the same owner and name when given a name."""
        return self._schedule(time, callback, priority, owner, None, name)

    def call_every(
        self,
        interval: EventInterval,
        callback: Callable[[], None],
        *,
        start_time: float,
        priority: int = 0,
        owner: Optional[Hashable] = None,
        name: str | None = None,
    ) -> EventHandle:
        """Repeat from the scheduled time, or sample a delay from the granted time.

        Sample callable intervals after the callback if the event remains active.
        """
        if not callable(interval) and (not isfinite(interval) or interval <= 0.0):
            raise ValueError("interval must be finite and positive")
        return self._schedule(start_time, callback, priority, owner, interval, name)

    def _schedule(
        self,
        time: float,
        callback: Callable[[], None],
        priority: int,
        owner: Optional[Hashable],
        interval: EventInterval | None,
        name: str | None,
    ) -> EventHandle:
        handle = next(self._handle_counter) if name is None else (owner, name)
        previous = self._events.get(handle) if name is not None else None
        if previous is not None:
            if (
                previous.time == time
                and previous.priority == priority
                and previous.callback == callback
                and previous.interval == interval
            ):
                return handle
            self.cancel(handle)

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
            "[scheduler] SCHEDULE handle=%s at=%.9f interval=%s priority=%d owner=%s callback=%s",
            handle, time, interval, priority, owner,
            getattr(callback, "__qualname__", type(callback).__name__),
        )
        return handle

    def cancel(self, handle: EventHandle | str, *, owner: Hashable | None = None) -> bool:
        if isinstance(handle, str):
            handle = owner, handle
        event = self._events.get(handle)
        if event is None or event.cancelled:
            return False
        event.cancelled = True
        self._finish(event)
        logger.debug("[scheduler] CANCEL handle=%s owner=%s", handle, event.owner)
        return True

    def cancel_owner(self, owner: Hashable) -> int:
        handles = tuple(self._owner_handles.get(owner, ()))
        return sum(self.cancel(handle) for handle in handles)

    def run_due(self, time: float) -> None:
        while self._heap and self._heap[0].time <= time:
            event = heapq.heappop(self._heap)
            if event.cancelled:
                continue
            scheduled_time = event.time
            try:
                logger.debug(
                    "[scheduler] EXECUTE handle=%s scheduled=%.9f granted=%.9f late=%.9f owner=%s callback=%s",
                    event.handle, scheduled_time, time, time - scheduled_time, event.owner,
                    getattr(event.callback, "__qualname__", type(event.callback).__name__),
                )
                if event.interval is None and isinstance(event.handle, tuple):
                    self._finish(event)
                event.callback()
                if event.interval is not None and not event.cancelled:
                    base = scheduled_time
                    interval = event.interval
                    if callable(interval):
                        base = time
                        interval = interval()
                    next_time = base + interval
                    if not isfinite(next_time) or next_time <= base:
                        raise ValueError("interval must produce a finite, later time")
                    event.time = next_time
            except Exception:
                event.cancelled = True
                self._finish(event)
                logger.exception(
                    "[scheduler] FAILED handle=%s scheduled=%.9f granted=%.9f owner=%s",
                    event.handle, scheduled_time, time, event.owner,
                )
                raise
            if event.interval is None or event.cancelled:
                self._finish(event)
            else:
                event.sequence = next(self._sequence_counter)
                heapq.heappush(self._heap, event)
                logger.debug(
                    "[scheduler] REPEAT handle=%s next=%.9f owner=%s",
                    event.handle, event.time, event.owner,
                )

    @property
    def next_time(self) -> Optional[float]:
        while self._heap and self._heap[0].cancelled:
            heapq.heappop(self._heap)
        return self._heap[0].time if self._heap else None

    def _finish(self, event: _ScheduledEvent) -> None:
        if self._events.get(event.handle) is not event:
            return
        del self._events[event.handle]
        if event.owner is None:
            return
        handles = self._owner_handles.get(event.owner)
        if handles is None:
            return
        handles.discard(event.handle)
        if not handles:
            self._owner_handles.pop(event.owner, None)
