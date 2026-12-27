"""Deterministic discrete events. The owning world stores process state separately."""

import heapq
from typing import NamedTuple

from .plan import integer, name, require

MAX_TIME = 2**64 - 1
CAPACITY = 65536


class Event(NamedTuple):
    logical_time: int
    phase: int
    process_id: str
    event_sequence: int


def checked(key):
    require(isinstance(key, (list, tuple)) and len(key) == 4, "invalid event key")
    tick, phase, process, sequence = key
    return Event(
        integer(tick, 0, MAX_TIME),
        integer(phase, 0, MAX_TIME),
        name(process),
        integer(sequence, 0, MAX_TIME),
    )


class EventQueue:
    """Unique keys in lexicographic order. Only the owner assigns sequence numbers."""

    def __init__(self):
        self._heap = []
        self._pending = set()
        self._last = None

    def schedule(self, event):
        event = checked(event)
        require(self._last is None or event > self._last, "event precedes dispatch frontier")
        require(event not in self._pending, "duplicate event key")
        require(len(self._heap) < CAPACITY, "event queue capacity exceeded")
        self._pending.add(event)
        heapq.heappush(self._heap, event)

    def peek(self):
        return self._heap[0] if self._heap else None

    def dispatch(self):
        require(self._heap, "empty event queue")
        self._last = heapq.heappop(self._heap)
        self._pending.remove(self._last)
        return self._last

    def snapshot(self):
        return {
            "version": 1,
            "last": list(self._last) if self._last else None,
            "pending": [list(event) for event in sorted(self._heap)],
        }

    @classmethod
    def restore(cls, record):
        require(
            isinstance(record, dict)
            and set(record) == {"version", "last", "pending"}
            and type(record["version"]) is int
            and record["version"] == 1
            and isinstance(record["pending"], list)
            and len(record["pending"]) <= CAPACITY,
            "invalid event queue checkpoint",
        )
        result = cls()
        if record["last"] is not None:
            result._last = checked(record["last"])
        previous = None
        for raw in record["pending"]:
            key = checked(raw)
            require(previous is None or previous < key, "noncanonical event order")
            result.schedule(key)
            previous = key
        return result
