"""Independent ordered H1 arbitration and matched native suppression replays."""

import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from .plan import digest, require
from .provenance import read

RULE = "swap_middle.v1"


def initial(model):
    return {
        e["id"]: {"site": e["id"], "value": e["nodes"], "version": 0, "producer": None}
        for e in sorted(model["initial"]["edges"], key=lambda e: e["id"])
    }


def arbitrate(state, tick, remove=None):
    """Matches read the pre-batch snapshot. Claims are visible in candidate order."""
    claims = {}
    result = dict(state)
    records = []
    incidence = []
    for i, left in state.items():
        a, b, c = left["value"]
        neighbors = [j for j, r in state.items() if r["value"][0] == c]
        incidence.append({"left": i, "node": c, "outgoing": neighbors})
        for j in neighbors:
            right = state[j]
            _, d, e = right["value"]
            key = [tick, i, j]
            reads = [left, right]
            rivals = []
            if b >= d or len({a, b, c, d, e}) != 5:
                decision = "miss"
            elif key == remove:
                decision = "suppressed"
            else:
                rivals = [{"site": k, "winner": claims[k]} for k in (i, j) if k in claims]
                decision = (
                    ("blocked_left" if i in claims else "blocked_right") if rivals else "accept"
                )
            eid = digest([RULE, key, reads, decision, rivals])
            writes = []
            if decision == "accept":
                for old, other in ((left, d), (right, b)):
                    site = old["site"]
                    x, _, z = old["value"]
                    new = {
                        "site": site,
                        "value": [x, other, z],
                        "version": old["version"] + 1,
                        "producer": eid,
                    }
                    writes.append({"before": old, "after": new})
                    result[site] = new
                    claims[site] = eid
            records.append(
                {
                    "key": key,
                    "id": eid,
                    "rule": RULE,
                    "decision": decision,
                    "reads": reads,
                    "writes": writes,
                    "rivals": rivals,
                    "births": [],
                    "deaths": [],
                    "draws": [],
                }
            )
    return result, {"events": records, "incidence": incidence, "committed": bool(claims)}


def native(binary, folder, edit, mode):
    """Replay the attempt using the instrumented CPU kernel. Never edit the source."""
    job = read(folder / "input.json")
    start = job.get("restore", {}).get("tick", 0)
    tick, i, j = edit
    with TemporaryDirectory() as tmp:
        out = Path(tmp) / "output"
        out.mkdir()
        env = os.environ.copy()
        env.pop("BIOSPHERE_WRITER_POLICY", None)
        p = subprocess.run(
            [binary, "hg", folder / "input.json", out, mode, str(tick - start), str(i), str(j)],
            capture_output=True,
            env=env,
            timeout=60,
            check=False,
        )
        require(p.returncode == 0, "native arbitration failed " + p.stderr.decode()[:400])
        if mode == "sham":
            for f in out.iterdir():
                if f.name != "writer.json":
                    require(
                        f.read_bytes() == (folder / "output" / f.name).read_bytes(),
                        "native sham drift",
                    )
        evidence = read(out / "evidence.json")
        lines = iter(p.stdout.decode().splitlines())
        steps = {}
        n = len(job["model"]["initial"]["edges"])
        for t in range(start + 1, start + 1 + len(evidence["decisions"])):
            decisions = []
            edges = []
            for line in lines:
                op, *fields = line.split()
                if op == "edge":
                    edges.append(list(map(int, fields)))
                    if len(edges) == n:
                        break
                else:
                    require(not edges, "interleaved arbitration trace")
                    decisions.append([op, *map(int, fields)])
            require(len(edges) == n, "incomplete arbitration trace")
            steps[t] = (decisions, edges, t <= evidence["end"])
        require(next(lines, None) is None, "extra arbitration output")
        return steps


def check_step(layer, state, observed):
    expected = [[r["decision"], *r["key"][1:]] for r in layer["events"]]
    edges = [[site, *v["value"]] for site, v in state.items()]
    require(observed == (expected, edges, layer["committed"]), "candidate replay mismatch")


def differences(control, treated, edit):
    changes = []
    for a, b in zip(control["events"], treated["events"], strict=True):
        require(a["key"] == b["key"], "different candidate address")
        if a == b:
            continue
        causes = []
        if a["key"] == edit:
            causes.append("suppression")
        if a["reads"] != b["reads"]:
            causes.append("input")
        if a["rivals"] != b["rivals"]:
            causes.append("rival")
        require(causes, "unexplained candidate difference")
        changes.append(
            {"key": a["key"], "before": a["decision"], "after": b["decision"], "causes": causes}
        )
    return changes


def layers(graph, folder, binary, start, through, edit):
    state = initial(graph.origin["model"])
    batches = {e["key"][0]: e for e in graph.events if e["key"][1] in ("swap", "quiescence")}
    if edit:
        tick, i, j = edit
        require(
            start < tick <= through
            and tick in batches
            and ["accept", i, j] in batches[tick]["decisions"],
            "suppression requires an accepted pair in the window",
        )
        sham = native(binary, folder, edit, "sham")
        alternate = native(binary, folder, edit, "suppress")
        require(
            set(sham) == {t for t in batches if t > graph.sources[-1]["start"]}, "incomplete sham"
        )
        require(alternate and max(alternate) >= tick, "missing suppression")
    branch = None
    if start == 0:
        yield 0, {"events": [], "boundary": list(state.values())}
    for t, e in batches.items():
        if t > through:
            break
        old = state
        state, layer = arbitrate(old, t)
        committed = e["key"][1] == "swap"
        edges = (
            [[w["site"], *w["value"]] for w in e["writes"]]
            if committed
            else [[s, *r["value"]] for s, r in old.items()]
        )
        check_step(layer, state, (e["decisions"], edges, committed))
        if t == start:
            yield t, {"events": [], "boundary": list(state.values())}
        if t <= start:
            continue
        if edit:
            check_step(layer, state, sham[t])
            if t == edit[0]:
                layer["journal"] = [
                    {
                        "operation": "suppress",
                        "key": edit,
                        "arm": arm,
                        "applied": arm == "treatment",
                    }
                    for arm in ("sham", "treatment")
                ]
            if t in alternate:
                branch, other = arbitrate(old if branch is None else branch, t, edit)
                check_step(other, branch, alternate[t])
                layer["changes"] = differences(layer, other, edit)
                layer["treatment"] = other
            else:
                require(
                    t > edit[0] and branch is not None and not alternate[max(alternate)][2],
                    "missing treatment",
                )
                layer["treatment"] = {"status": "terminated"}
        yield t, layer


def explain(report, pair):
    """Resolve candidate links in a single verified control or treatment layer."""
    require("segment" in report, "--pair requires --at")
    segment = report["segment"]
    key = [segment["tick"], *pair]

    def lookup(layer):
        if layer.get("status") == "terminated":
            return {"status": "terminated"}
        by_id = {e["id"]: e for e in layer["events"]}
        matches = [e for e in by_id.values() if e["key"] == key and e["rule"] == RULE]
        require(len(matches) == 1, "no such ordered candidate in this segment")
        event = matches[0]
        return {
            "event": event,
            "blocked_by": [
                {"edge": r["site"], "key": by_id[r["winner"]]["key"]} for r in event["rivals"]
            ],
            "blocks": [
                {"edge": r["site"], "key": other["key"]}
                for other in by_id.values()
                for r in other["rivals"]
                if r["winner"] == event["id"]
            ],
        }

    result = {"head": report["head"], "status": report["status"], "control": lookup(segment)}
    if "treatment" in segment:
        result["treatment"] = lookup(segment["treatment"])
        result["changes"] = (
            [r for r in segment["changes"] if r["key"] == key] if "changes" in segment else []
        )
    return result
