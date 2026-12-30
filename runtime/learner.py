"""Capability negotiation and replay for trusted CPU learning modules."""

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from .extensions import resolve
from .plan import digest, encode, file_id, name, read, require, unique
from .publication import publish_report

RESET = {
    "episode": {
        "encoding": "keep",
        "development": "keep",
        "learned": "keep",
        "transient": "initial",
    },
    "founder": {
        "encoding": "keep",
        "development": "initial",
        "learned": "initial",
        "transient": "initial",
    },
}
UNSUPPORTED = ["gradients", "optimizer_state"]


def descriptor(path, data):
    require(
        set(data) == {"api", "id", "version", "state_schema", "module", "reset"}
        and data["reset"] == RESET,
        "invalid learner reset contract or manifest",
    )
    for key in ("id", "version", "state_schema", "module"):
        name(data[key])
    module = (path.parent / data["module"]).resolve(strict=True)
    require(
        module.parent == path.parent.resolve()
        and module.is_file()
        and module.stat().st_size <= 65536,
        "invalid learner module",
    )
    info = {k: v for k, v in data.items() if k != "module"}
    info.update(
        kind="learner",
        operation="binary_sequence",
        backend="cpu",
        sha256=file_id(module),
        capabilities=["local_learning", "frozen_probe", "reset", "checkpoint"],
        unsupported=UNSUPPORTED,
    )
    return info, info, module


def sign(x):
    return type(x) is int and x in (-1, 1)


def validate(protocol):
    require(
        isinstance(protocol, dict)
        and set(protocol) == {"training", "probes", "config"}
        and isinstance(protocol["config"], dict)
        and len(encode(protocol)) <= 16384,
        "invalid learner study",
    )
    training, probes = protocol["training"], protocol["probes"]
    require(
        isinstance(training, list)
        and 2 <= len(training) <= 32
        and all(
            isinstance(row, list) and len(row) == 2 and all(map(sign, row)) for row in training
        ),
        "invalid training sequence",
    )
    require(
        isinstance(probes, list) and 1 <= len(probes) <= 32 and all(map(sign, probes)),
        "invalid frozen probes",
    )


def bind(registry, query, path):
    if isinstance(query, dict) and isinstance(query.get("capabilities"), list):
        for cap in UNSUPPORTED:
            require(cap not in query["capabilities"], "unsupported learner capability: " + cap)
    info, _, module = resolve(registry, "learner", query)
    protocol = json.loads(read(path), object_pairs_hook=unique)
    validate(protocol)
    source = Path(module).read_bytes()
    require(hashlib.sha256(source).hexdigest() == info["sha256"], "learner changed during planning")
    return {"provider": info, "protocol": protocol, "source": source.decode()}


def invoke(source, **request):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "model.py").write_bytes(source)
        with (root / "reply").open("w+b") as reply:
            proc = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    Path(__file__).with_name("learner_worker.py").resolve(),
                ],
                cwd=root,
                input=encode(request).encode(),
                stdout=reply,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )
            require(proc.returncode == 0, "learner invocation failed")
            reply.seek(0)
            return json.load(reply, object_pairs_hook=unique)


def check(state):
    require(
        isinstance(state, dict)
        and state.keys() == RESET["episode"].keys()
        and len(encode(state)) <= 16384,
        "invalid learner channels",
    )


def run(config):
    info = config["provider"]
    source = config["source"].encode()
    require(
        hashlib.sha256(source).hexdigest() == info["sha256"] and info["reset"] == RESET,
        "changed learner binding",
    )
    protocol = config["protocol"]
    validate(protocol)
    initial = invoke(source, config=protocol["config"])
    check(initial)

    def steps(start, samples, frozen=False):
        rows = invoke(source, state=start, samples=samples)
        require(isinstance(rows, list) and len(rows) == len(samples), "incomplete learner trace")
        for state, prediction in rows:
            check(state)
            require(sign(prediction), "invalid prediction")
            for key in ("encoding", "development"):
                require(encode(state[key]) == encode(initial[key]), "changed frozen " + key)
            if frozen:
                require(
                    encode(state["learned"]) == encode(start["learned"]),
                    "learning during frozen probe",
                )
        return rows

    samples = protocol["training"]
    training = steps(initial, samples)
    cut = len(samples) // 2
    resumed = steps(training[cut - 1][0], samples[cut:])
    require(encode(resumed) == encode(training[cut:]), "learner checkpoint divergence")
    trained = training[-1][0]
    for key in ("learned", "transient"):
        require(encode(trained[key]) != encode(initial[key]), "unexercised reset channel: " + key)
    resets = {}
    for policy, actions in RESET.items():
        expected = {
            k: (trained if action == "keep" else initial)[k] for k, action in actions.items()
        }
        after = invoke(source, state=trained, reset=policy)
        require(encode(after) == encode(expected), "incorrect " + policy + " reset")
        probes = steps(after, [[x, None] for x in protocol["probes"]], True)
        resets[policy] = {"before": digest(trained), "after": after, "probes": probes}
    return {
        "provider": info,
        "unit": "learning_trajectory",
        "protocol": digest(protocol),
        "initial": initial,
        "training": training,
        "checkpoint": cut,
        "resets": resets,
    }


if __name__ == "__main__":
    publish_report(
        sys.argv[1],
        Path(sys.argv[2]),
        run(json.loads(read(Path(sys.argv[3])), object_pairs_hook=unique)),
        "Learner",
    )
