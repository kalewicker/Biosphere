"""Check S01 without launching another scientific cohort."""

import json
import sys
from concurrent.futures import Future
from pathlib import Path
from time import monotonic

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from benchmarks import scaling
from benchmarks.scaling_analysis import decide, summarize
from engines.chemistry import world
from runtime.chemistry import single


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("invalid S01 input accepted")


# The exact lower and upper tails have different critical counts.
for gains, expected in (
    (1, "finite_window_saturation"),
    (2, "unresolved"),
    (12, "unresolved"),
    (13, "continued_record_growth"),
):
    decision = decide([0] * 32, [1] * gains + [0] * (32 - gains))
    assert decision["late"]["status"] == expected
    assert decision["spatial"]["p_upper"] == 1
assert not decide([1] * 15 + [0] * 17, [0] * 32)["spatial"]["material_gain"]
assert decide([1] * 16 + [0] * 16, [0] * 32)["spatial"]["material_gain"]
assert not decide([4] * 4 + [0] * 28, [0] * 32)["spatial"]["material_gain"]
reject(decide, [0] * 31, [0] * 32)
reject(decide, [0] * 32, [-1] * 32)


class Immediate:
    def submit(self, worker, key):
        future = Future()
        if key == (0,):
            future.set_exception(ValueError("injected failure"))
        else:
            future.set_result({"key": list(key)})
        return future


keys = [(i,) for i in range(8)]
journal = []
reject(scaling.schedule, Immediate(), keys, journal.append, monotonic() + 10)
assert sum(r["state"] == "failed" for r in journal) == 1
assert sum(r["state"] == "completed" for r in journal) == 3
assert [r["key"] for r in journal if r["state"] == "started"] == keys[:4]
journal = []
reject(scaling.schedule, Immediate(), keys, journal.append, 0)
assert journal == [{"state": "deadline"}]

# Compare every common checkpoint with the standard P11 path outside S01.
for shuffled in (False, True):
    extended = scaling.trajectory((901, 8, shuffled))
    for reading in extended["readings"][:3]:
        ref = single(world.parameters(901, 8, 36, reading["tick"], shuffled))
        assert reading["depth"] == ref["reuse_depth"]["maximum"]
        assert reading["novelty"] == ref["persistent_novelty"]
        assert reading["bonds"] == ref["ledger"][-1]["bonds"]
        assert reading["joins"] == ref["operations"]["bond"]
        assert reading["cuts"] == ref["operations"]["cleave"]

receipt = ROOT / "benchmarks/receipts/scaling-s01.json"
scaling.verify(receipt, False)
rows = json.loads(receipt.read_bytes())["rows"]
reject(summarize, rows[:-1])
reject(summarize, [rows[1], *rows[1:]])
rows[1]["initial"] = "mismatch"
reject(summarize, rows)
rows[1]["initial"] = rows[0]["initial"]
rows[0]["readings"].pop()
reject(summarize, rows)
