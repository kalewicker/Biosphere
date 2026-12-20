"""Fixed training schedule, checkpoint continuation and read-only scoring."""

import json
import subprocess
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .model import CFG, initial, lesion, oracle, require, split, targets


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(obj):
    return sha256(encode(obj).encode()).hexdigest()


def execute(jobs, worker):
    expected = [oracle(job) for job in jobs]
    if worker is None:
        return expected
    raw = subprocess.run(
        [worker], input=encode(jobs), capture_output=True, text=True, timeout=30, check=True
    )
    actual = json.loads(raw.stdout)
    require(encode(actual) == encode(expected), "native actions or learning state diverged")
    return actual


def founders():
    return [initial(f, a) for f in CFG["founders"] for a in CFG["arms"]]


def train(states, cues, task, worker):
    # Only the four fixed training segments and the uninterrupted A block are legal.
    deck = split()
    cut = CFG["checkpoint"]
    allowed = {
        (0, "A"): [deck["train_A"], deck["train_A"][:cut]],
        (cut, "A"): [deck["train_A"][cut:]],
        (64, "B"): [deck["train_B"]],
        (128, "B"): [deck["repair_B"]],
    }
    require(
        states and all(cues in allowed.get((s["episode"], task), []) for s in states),
        "training split or schedule violation",
    )
    feedback = targets(cues, task)
    return execute([{"state": s, "cues": cues, "feedback": feedback} for s in states], worker)


def states(results):
    return [r["state"] for r in results]


def continuation(payload, data, worker):
    start = CFG["checkpoint"]
    a = train(payload["states"], data["train_A"][start:], "A", worker)
    b = train(states(a), data["train_B"], "B", worker)
    return {"after_A": a, "after_B": b}


def replay(payload, worker):
    data = split()
    prefix = train(founders(), data["train_A"][: CFG["checkpoint"]], "A", None)
    require(
        isinstance(payload, dict)
        and set(payload) == {"design", "split_sha256", "states", "suffix_sha256"}
        and encode(payload["design"]) == encode(CFG)
        and payload["split_sha256"] == digest(data)
        and encode(payload["states"]) == encode(states(prefix)),
        "invalid episode-40 checkpoint",
    )
    suffix = continuation(payload, data, worker)
    require(digest(suffix) == payload["suffix_sha256"], "restored continuation differs")
    return suffix


def learn(data, worker):
    base = founders()
    prefix = train(base, data["train_A"][: CFG["checkpoint"]], "A", worker)
    a = train(base, data["train_A"], "A", worker)
    b = train(states(a), data["train_B"], "B", worker)
    suffix = {
        "after_A": [{"state": r["state"], "actions": r["actions"][CFG["checkpoint"] :]} for r in a],
        "after_B": b,
    }
    require(
        all(p["actions"] == r["actions"][: CFG["checkpoint"]] for p, r in zip(prefix, a)),
        "checkpoint prefix differs",
    )
    checkpoint = {
        "design": CFG,
        "split_sha256": digest(data),
        "states": states(prefix),
        "suffix_sha256": digest(suffix),
    }
    restored = replay(json.loads(encode(checkpoint)), worker)
    require(restored == suffix, "continuation mismatch")
    intact = states(b)
    damaged = [lesion(s) for s in intact]
    repair = train(damaged, data["repair_B"], "B", worker)
    sham = train(intact, data["repair_B"], "B", worker)
    snapshots = {
        "initial": base,
        "after_A": states(a),
        "after_B": intact,
        "lesion": damaged,
        "repaired": states(repair),
        "sham_repaired": states(sham),
    }
    actions = {
        k: [r["actions"] for r in batch]
        for k, batch in (("A", a), ("B", b), ("repair", repair), ("sham", sham))
    }
    return checkpoint, snapshots, actions


def evaluate(snapshots, data, worker):
    # Freeze every training and repair outcome before any held-out prediction.
    tests = data["test_A"] + data["test_B"]
    jobs = [{"state": s, "cues": tests} for phase in snapshots.values() for s in phase]
    results = iter(execute(jobs, worker))
    truth = targets(data["test_A"], "A") + targets(data["test_B"], "B")
    scores = [{} for _ in snapshots["initial"]]
    predictions = {}
    for phase, models in snapshots.items():
        predictions[phase] = []
        for i, s in enumerate(models):
            result = next(results)
            require(result["state"] == s, "evaluation changed learning state")
            outputs = result["actions"]
            predictions[phase].append(outputs)
            match = [x == y for x, y in zip(outputs, truth, strict=True)]
            scores[i][phase] = {"A": sum(match[:256]), "B": sum(match[256:])}
    return scores, predictions


def report(scores, snapshots, checkpoint, predictions):
    rows = []
    for i, q in enumerate(scores):
        s = snapshots["after_B"][i]
        rows.append(
            {
                "founder": s["founder"],
                "arm": s["arm"],
                "scores": q,
                "work": s["work"],
                "size": len(s["units"]),
                "repair_work": snapshots["repaired"][i]["work"] - s["work"],
                "sham_work": snapshots["sham_repaired"][i]["work"] - s["work"],
                "transfer": q["after_A"]["B"] - q["initial"]["B"],
                "forgetting": q["after_A"]["A"] - q["after_B"]["A"],
                "recovery": q["repaired"]["B"] - q["lesion"]["B"],
                "sham_change": q["sham_repaired"]["B"] - q["after_B"]["B"],
            }
        )
    groups = {}
    for arm in CFG["arms"]:
        block = [r for r in rows if r["arm"] == arm]
        totals = {
            key: sum(r[key] for r in block)
            for key in ("transfer", "forgetting", "recovery", "sham_change")
        }
        totals["scores"] = {
            phase: {task: sum(r["scores"][phase][task] for r in block) for task in ("A", "B")}
            for phase in snapshots
        }
        totals["B_by_founder"] = [r["scores"]["after_B"]["B"] for r in block]
        totals["work_per_founder"] = block[0]["work"]
        groups[arm] = totals
    summary = {
        "schema": CFG["schema"],
        "founders": CFG["founders"],
        "per_task_per_founder": 256,
        "per_task_per_arm": 256 * len(CFG["founders"]),
        "arms": groups,
        "predictions_sha256": digest(predictions),
        "checkpoint_sha256": digest(checkpoint),
        "split_sha256": checkpoint["split_sha256"],
        "rows_sha256": digest(rows),
    }
    return rows, summary


def study(worker):
    data = split()
    checkpoint, snapshots, actions = learn(data, worker)
    scores, predictions = evaluate(snapshots, data, worker)
    rows, summary = report(scores, snapshots, checkpoint, predictions)
    return {
        "splits": data,
        "checkpoint": checkpoint,
        "states": snapshots,
        "training_actions": actions,
        "predictions": predictions,
        "founders": rows,
        "report": summary,
    }


def load(path):
    require(path.stat().st_size <= 4_000_000, "oversized E09 artifact")

    def unique(pairs):
        require(len(dict(pairs)) == len(pairs), "duplicate key")
        return dict(pairs)

    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def run(root, worker):
    require(not root.exists(), "destination exists")
    root.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root.parent) as tmp:
        staging = Path(tmp) / "study"
        staging.mkdir()
        data = study(worker)
        for key, value in data.items():
            (staging / f"{key}.json").write_text(json.dumps(value, sort_keys=True, indent=2) + "\n")
        staging.rename(root)
    return data["report"]


def verify(root):
    data = study(None)
    for key, value in data.items():
        require(encode(load(root / f"{key}.json")) == encode(value), f"invalid {key} evidence")
    return data["report"]
