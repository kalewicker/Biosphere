"""Three readers retain immutable pages through saturation, reuse and shutdown."""

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps/viewer"))
from preview import PreviewRing


def refused(action, *args):
    try:
        action(*args)
    except ValueError:
        return
    raise AssertionError("unexpected preview access")


ring = PreviewRing(limit=16)
other = PreviewRing()
release = Event()
ready = [Event() for _ in range(3)]


def delayed(index):
    lease = ring.acquire()
    ready[index].set()
    assert release.wait(10)
    assert ring.read(lease) == bytes([index])
    refused(other.read, lease)
    ring.release(lease)
    return lease


with ThreadPoolExecutor(max_workers=3) as pool:
    readers = []
    try:
        for i in range(3):
            assert ring.publish(bytes([i]))
            readers.append(pool.submit(delayed, i))
            assert ready[i].wait(5)
        for i in range(10000):
            assert not ring.publish(b"discard")
        assert ring.dropped == 10000
    finally:
        release.set()
    old = [f.result(timeout=5) for f in readers]
    assert {token.slot for token in old} == {0, 1, 2}
    # Reuse every slot before checking the obsolete generations.
    current = []
    for i in range(3):
        assert ring.publish(bytes([i + 3]))
        current.append(ring.acquire())
    for stale, active in zip(old, current, strict=True):
        assert stale.slot == active.slot and stale.generation < active.generation
        refused(ring.read, stale)
        refused(ring.release, stale)
        assert ring.read(active) == bytes([active.slot + 3])
        ring.release(active)
    for i in range(10000):
        assert ring.publish(str(i).encode())
    refused(ring.publish, b"x" * 17)
    refused(ring.publish, bytearray(b"mutable"))
    ring.close()
    newest = ring.acquire()
    for token in old:
        refused(ring.read, token)
        refused(ring.release, token)
    assert newest.generation == 20006 and ring.read(newest) == b"9999"
    ring.release(newest)
    refused(ring.release, newest)
    refused(ring.publish, b"late")
    assert ring.acquire() is None
    assert ring.consumed == 7 and ring.offered == ring.dropped + ring.consumed
    waiting = pool.submit(other.acquire)
    other.close()
    assert waiting.result(timeout=5) is None
