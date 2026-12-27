"""SYS07. Check every cut in an equal-time tie, including across serialization."""

import json
import subprocess
import sys
from itertools import permutations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from runtime.clock import MAX_TIME, Event, EventQueue
from runtime.environment import CLOCK, restore_queue, scheduled, verify_clock


def rejects(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError(args)


if not __debug__:
    raise RuntimeError("run with assertions enabled")

ordered = [
    Event(1, 9, "z", 9),
    Event(2, 0, "z", 8),
    Event(2, 1, "a", 2),
    Event(2, 1, "a", 10),
    Event(2, 1, "b", 0),
    Event(MAX_TIME, 0, "a", 0),
]
for arrival in permutations(ordered):
    queue = EventQueue()
    for key in arrival:
        queue.schedule(key)
    for key in ordered:
        record = json.loads(json.dumps(queue.snapshot()))
        queue = EventQueue.restore(record)
        assert queue.snapshot() == record
        assert queue.peek() == queue.dispatch() == key
    assert queue.peek() is None

queue = EventQueue()
queue.schedule(ordered[2])
rejects(queue.schedule, ordered[2])
queue.dispatch()
queue = EventQueue.restore(queue.snapshot())
rejects(queue.dispatch)
rejects(queue.schedule, ordered[1])
rejects(queue.schedule, ordered[2])
queue.schedule(ordered[3])
assert queue.dispatch() == ordered[3]
for key in (
    [-1, 0, "a", 0],
    [True, 0, "a", 0],
    [MAX_TIME + 1, 0, "a", 0],
    [3, 0, "", 0],
    [3, 0, "a", 1.5],
    [3, "1", "a", 0],
):
    rejects(queue.schedule, key)
for pending in ([ordered[1]], [ordered[4], ordered[4]], [ordered[5], ordered[4]]):
    rejects(EventQueue.restore, dict(queue.snapshot(), pending=pending))
rejects(EventQueue.restore, dict(queue.snapshot(), version=True))

# The general queue accepts many schedules that a periodic world must reject.
plugin = {"clock": CLOCK, "periods": {"slow": 3, "fast": 2}, "stop": 9}
record = scheduled(plugin, 5)
assert record["pending"] == [
    [6, 0, "settle", 6],
    [6, 1, "fast", 3],
    [6, 1, "slow", 2],
    [6, 2, "commit", 6],
]
state = {"tick": 5, "clocks": {"fast": 2, "slow": 1}}
rejects(restore_queue, plugin, state, 5)
rejects(restore_queue, plugin, dict(state, queue=record, clocks={"fast": 2, "slow": True}), 5)
for invalid in (dict(record, pending=record["pending"][1:]), dict(record, last=None)):
    rejects(restore_queue, plugin, dict(state, queue=invalid), 5)
prior = plugin.copy()
del prior["clock"]
assert restore_queue(prior, state, 5).snapshot() == record
reply = {
    "state": {"tick": 6, "clocks": {"fast": 3, "slow": 2}, "queue": scheduled(plugin, 6)},
    "exchanges": [{"tick": 6, "events": record["pending"]}],
}
verify_clock(plugin, reply, 5, 6)
reply["exchanges"][0]["events"].reverse()
rejects(verify_clock, plugin, reply, 5, 6)

for example, unit in (("life", "tick"), ("gray-scott", "step"), ("hypergraph", "batch")):
    plan = json.loads(
        subprocess.check_output(
            [sys.argv[1], "plan", ROOT / "examples" / (example + ".yaml")], timeout=30
        )
    )
    assert plan["clock"] == {
        "unit": unit,
        "origin": 0,
        "order": ["logical_time"],
        "stop_boundary": "committed_" + unit,
    }
