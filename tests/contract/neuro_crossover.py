"""Exercise the benchmark's numerical and evidence rejection paths offline."""

import json
import sys
from copy import deepcopy
from pathlib import Path

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "benchmarks"))
from check_crossover import audit, bracket
from neuro_crossover import compare


def rejects(check, *args):
    try:
        check(*args)
    except ValueError:
        return
    raise AssertionError("corruption accepted")


reference = {
    "phase": "done",
    "start_us": 0,
    "arrivals": [],
    "dropped": [],
    "emissions": [{"cell": 0, "emission_us": 125, "crossing_us": 100.0}],
    "frames": [{"time_us": 125, "voltage_mV": [-65.0], "injected_fC": [0.0]}],
    "checkpoint": {"body": {"current_pA": [0.0], "voltage_mV": [-65.0], "pending": []}},
}
assert not any(compare(reference, reference).values())
for stream, key, value in [
    ("frames", "time_us", 126),
    ("frames", "injected_fC", [0.00011]),
    ("frames", "voltage_mV", [-65.006]),
    ("emissions", "crossing_us", 106),
    ("emissions", "emission_us", 250),
]:
    changed = deepcopy(reference)
    changed[stream][0][key] = value
    rejects(compare, reference, changed)
changed = deepcopy(reference)
changed["checkpoint"]["body"]["current_pA"] = [0.0021]
rejects(compare, reference, changed)
changed["checkpoint"]["body"]["current_pA"] = [0]
changed["checkpoint"]["body"]["pending"] = [1]
rejects(compare, reference, changed)
if len(sys.argv) > 1:
    main, extra = (json.loads(Path(p).read_bytes()) for p in sys.argv[1:])
    audit(main)
    bracket(main, extra)
    for mutate in (
        lambda c: c["rows"].pop(),
        lambda c: c["rows"][1].update(mode="cpu"),
        lambda c: c["placement"]["128"].update(fallback=True),
        lambda c: c["errors"].update(current_pA=0.003),
        lambda c: c["summary"]["cpu"]["wall_ms"].reverse(),
    ):
        bad = deepcopy(main)
        mutate(bad["cases"]["P01-257-independent"])
        rejects(audit, bad)
    extra["cases"]["257"]["rows"].pop()
    rejects(bracket, main, extra)
