"""Score the frozen connection against a reference visible only to the benchmark."""

import sys
from pathlib import Path

from engines.assembler import ports
from engines.assembler.world import simulate

from .combination import measure, screen, validate
from .plan import digest, encode, require


def panel():
    profiles = [*ports.SOURCES, *ports.RECEIVERS]
    short = screen(ports, profiles)
    calibration, confirmation = validate(ports, profiles, short)
    winner = short["winner"]
    plan = short["plans"][winner["pair"]]
    for row in confirmation["trials"]:
        seed = row["seed"]
        reference, _ = simulate("intact", seed, 1)
        row["reference"] = digest(reference)
        reverse, _ = ports.connect(
            plan["source"],
            plan["receiver"],
            winner["cable"],
            winner["interval"],
            seed,
            48,
            reverse=True,
        )
        row["reverse"] = measure(reverse, 48)
        rotated, counts = ports.connect(
            plan["source"],
            plan["receiver"],
            row["shuffled_cable"],
            winner["interval"],
            seed,
            48,
            rotate=True,
        )
        require(counts["delivered"] == row["shuffled"]["delivered"], "quota mismatch")
        row["volume_matched"] = {**measure(rotated, 48), **counts}
    rho = calibration["spearman"]
    checks = {
        "split": winner["pair"] == "s1-r2" and winner["interval"] == 1,
        "ranking": rho is not None and rho >= 0.70,
        "replay": all(
            row["reference"] == row["coupled"]["history"] for row in confirmation["trials"]
        ),
        "gain": min(confirmation["means"]) >= 1 and confirmation["wins"] >= 4,
    }
    result = {
        "format": "biosphere.combination.v1",
        "passed": all(checks.values()),
        "checks": checks,
        "screen": short,
        "calibration": calibration,
        "confirmation": confirmation,
    }
    result["digest"] = digest(result)
    return result


def execute(export):
    if export and export.exists():
        raise ValueError("export path exists")
    result = panel()
    if not export:
        return result
    with export.open("x") as stream:
        stream.write(encode(result) + "\n")
    return {
        "passed": result["passed"],
        "digest": result["digest"],
        "checks": result["checks"],
        "winner": result["screen"]["winner"],
        "spearman": result["calibration"]["spearman"],
        "gains": result["confirmation"]["means"],
        "wins": result["confirmation"]["wins"],
    }


if __name__ == "__main__":
    command, folder = sys.argv[1:]
    path = Path(folder) / "report.json"
    result = panel()
    data = encode(result) + "\n"
    if command == "run":
        path.parent.mkdir()
        with path.open("x") as f:
            f.write(data)
    else:
        require(command == "verify" and path.read_text() == data, "combination replay mismatch")
    print(result["digest"])
    raise SystemExit(int(not result["passed"]))
