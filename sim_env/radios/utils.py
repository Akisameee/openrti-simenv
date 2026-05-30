from collections import deque
from collections.abc import Iterable, MutableSequence
from typing import TypeVar

T = TypeVar("T")


def contains_identity(items: Iterable[T], item: T) -> bool:
    return any(existing is item for existing in items)


def remove_identity(items: MutableSequence[T] | deque[T], item: T) -> bool:
    for idx, existing in enumerate(items):
        if existing is item:
            del items[idx]
            return True
    return False
