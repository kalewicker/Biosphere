"""Bounded single-publication previews with generation-checked read leases."""

from dataclasses import dataclass
from threading import Condition


@dataclass(frozen=True)
class Lease:
    slot: int
    generation: int
    owner: object


class PreviewRing:
    """One pending page, up to three concurrent readers. Publish never waits on a reader."""

    def __init__(self, limit=16 * 1024 * 1024):
        if limit <= 0:
            raise ValueError("invalid preview capacity")
        self.limit = limit
        self._condition = Condition()
        self._owner = object()
        self._pages = [None] * 3
        self._held = [None] * 3
        self._pending = None
        self._closed = False
        self.offered = self.dropped = self.consumed = 0

    def publish(self, page):
        if not isinstance(page, bytes) or len(page) > self.limit:
            raise ValueError("invalid preview page")
        with self._condition:
            if self._closed:
                raise ValueError("preview closed")
            self.offered += 1
            if self._pending is not None:
                slot = self._pending.slot
                self.dropped += 1
            else:
                try:
                    slot = self._pages.index(None)
                except ValueError:
                    self.dropped += 1
                    return False
            self._pages[slot] = page
            self._pending = Lease(slot, self.offered, self._owner)
            self._condition.notify()
            return True

    def acquire(self):
        with self._condition:
            self._condition.wait_for(lambda: self._pending is not None or self._closed)
            lease = self._pending
            if lease is not None:
                self._pending = None
                self._held[lease.slot] = lease
            return lease

    def _check(self, lease):
        if (
            not isinstance(lease, Lease)
            or not 0 <= lease.slot < 3
            or lease.owner is not self._owner
            or self._held[lease.slot] != lease
        ):
            raise ValueError("stale preview lease")

    def read(self, lease):
        with self._condition:
            self._check(lease)
            return self._pages[lease.slot]

    def release(self, lease):
        with self._condition:
            self._check(lease)
            self._held[lease.slot] = None
            self._pages[lease.slot] = None
            self.consumed += 1

    def close(self):
        with self._condition:
            self._closed = True
            self._condition.notify_all()
