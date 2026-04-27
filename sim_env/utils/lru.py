from collections import OrderedDict
from collections.abc import Iterator
from typing import Any, Optional, Generic, TypeVar

T = TypeVar("T")

class LRUContainer(Generic[T]):
    """A lightweight ordered-set style LRU container for arbitrary items."""

    def __init__(self) -> None:
        self._data: OrderedDict[T, None] = OrderedDict()

    def __contains__(self, item: object) -> bool:
        return item in self._data

    def __iter__(self) -> Iterator[T]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)

    def add(self, item: T) -> None:
        self._data[item] = None
        self._data.move_to_end(item)

    def remove(self, item: T) -> None:
        self._data.pop(item, None)

    def set_used(self, item: T) -> None:
        if item not in self._data:
            raise KeyError(f"{item!r} is not tracked by the LRU container")
        self._data.move_to_end(item)

    def get_least_recent(self) -> Optional[T]:
        if not self._data:
            return None
        return next(iter(self._data))
