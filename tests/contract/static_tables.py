"""RUL01. Compare the finite table compiler with an independent cell census."""

import itertools
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

CLI = Path(sys.argv[1]).resolve()
TEMPLATES = Path(__file__).resolve().parents[2] / "sdk/templates"
table = json.loads((TEMPLATES / "static-table.json").read_bytes())


def sdk(*args, error=None):
    p = subprocess.run([CLI, "sdk", *args], text=True, capture_output=True, timeout=15, check=False)
    if error:
        assert p.returncode == 2 and error in p.stderr, (args, p.stderr)
        return None
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def write(**patch):
    path.write_text(json.dumps({**table, **patch}))
    return path


if not __debug__:
    raise RuntimeError("run with assertions enabled")

with TemporaryDirectory() as directory:
    path = Path(directory) / "table.json"
    expected = sdk("normalize", TEMPLATES / "rule.json")
    assert expected["birth_mask"] == 72 and expected["survival_mask"] == 12
    for rows in itertools.permutations(table["entries"]):
        assert sdk("normalize", write(entries=rows, cells=table["cells"][::-1])) == expected
    # Renaming local bindings and repeating a consistent row preserve semantics.
    aliases = [
        {"when": {"count": 3}, "emit": True},
        {"when": {"count": 2}, "emit": {"var": "state"}},
        {"when": {"state": False, "count": 6}, "emit": True},
        {"when": {"state": False, "count": 3}, "emit": True},
    ]
    assert (
        sdk(
            "normalize",
            write(bindings={"count": "moore8.count", "state": "self.alive"}, entries=aliases),
        )
        == expected
    )
    assert sdk("normalize", write(entries=[], default=True))["survival_mask"] == 511
    path.write_text(json.dumps(expected["normalized"]))
    assert sdk("normalize", path) == expected
    assert sdk("rule", path, "cpu") == sdk("rule", write(), "cpu")
    assert sdk("rule", path, "cpu")["rule_sha256"] == expected["rule_sha256"]

    # Every possible self state and neighbor count, with one exceptional row.
    neighbors = [[x, y] for x in (6, 7, 8) for y in (6, 7, 8) if (x, y) != (7, 7)]
    for alive, n in itertools.product((False, True), range(9)):
        cells = neighbors[:n] + ([[7, 7]] if alive else [])
        entry = {"when": {"alive": alive, "n": n}, "emit": not alive}
        write(entries=[entry], cells=cells, steps=1, default=alive)
        result = sdk("rule", path, "cpu")
        assert result["frames"][1]["bits"][7 * 16 + 7] == str(int(not alive))
        for state, mask in [(False, "birth_mask"), (True, "survival_mask")]:
            assert result[mask] == ((511 if alive else 0) ^ ((1 << n) if state == alive else 0))

    for entries, reason in (
        ([{"when": {"x": 0}, "emit": True}], "unbound match"),
        ([{"when": {}, "emit": {"var": "x"}}], "unbound output"),
        ([{"when": {}, "emit": {"var": "n"}}], "Boolean output"),
        ([{"when": {"n": 9}, "emit": True}], "neighbor count"),
        ([{"when": {"alive": 1}, "emit": True}], "Boolean cell"),
        ([{"when": {}, "emit": True}] * 65, "invalid table"),
    ):
        sdk("normalize", write(entries=entries), error=reason)
    conflict = [{"when": {"alive": True}, "emit": False}, {"when": {"n": 1}, "emit": True}]
    for rows in (conflict, conflict[::-1]):
        sdk("rule", write(entries=rows), "cpu", error="conflicting table entries")
    sdk(
        "normalize", write(bindings={"a": "self.alive", "b": "self.alive"}), error="duplicate input"
    )
    sdk("normalize", write(bindings={"n": "unknown"}), error="unknown table input")
    path.write_text(
        json.dumps(table).replace('"n": "moore8.count"', '"n":"self.alive","n":"moore8.count"')
    )
    sdk("normalize", path, error="duplicate")
