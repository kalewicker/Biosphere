"""Museum playback and native confirmation of the pinned E10 field controls."""

import subprocess
from copy import deepcopy

from .frames import decode
from .museum import SCHEMA
from .plan import digest, require


def card(binary=None, archive=None):
    from science.specimens import study

    f = study.F
    start = f["capture"]
    reference = study.sources(None)["field"][start]
    initial = reference if archive is None else bytes.fromhex(archive["intact"][0])
    require(initial == reference, "Changed E10 field checkpoint")
    intact = study.field(initial, start, binary)
    values = study.values(initial)
    peak = values.index(max(values))
    playback = []
    trials = study.transplants(intact, peak, binary, playback=playback)
    return {
        "schema": SCHEMA,
        "kind": "field",
        "selector": "maximum-v-v1",
        "origin": {
            "source": "E10 Gray–Scott",
            "interval": [start, f["stop"]],
            "checkpoint_sha256": study.digest(initial),
            "license": "Bundled example",
        },
        "context": {
            "dependencies": ["biosphere-field"],
            "profile": deepcopy(f),
            "background": [1, 0],
        },
        "intact": [r.hex() for r in intact],
        "playback": playback,
        "trials": trials,
    }


def frame(data, index, trial=None):
    frames = data["intact"] if trial is None else data["playback"][trial]
    return decode(
        "field", bytes.fromhex(frames[index]), data["origin"]["interval"][0] + index, None
    )


def restore(store, key):
    """Repeat the entire matched panel, including failures of persistence."""
    try:
        data = store.get(key)
        binary = store.library.binary
        require(
            data["kind"] == "field" and data["context"]["dependencies"] == ["biosphere-field"],
            "Required field context unavailable",
        )
        require((binary / "biosphere-field").is_file(), "Missing biosphere-field · playback only")
        actual = card(binary, data)
        require(digest(data) == digest(actual), "Field context or replay mismatch")
    except (
        KeyError,
        IndexError,
        TypeError,
        ValueError,
        OSError,
        subprocess.SubprocessError,
    ) as exc:
        store.record(key, "rejected", {"reason": str(exc), "operation": "field context"})
        raise
    store.record(
        key,
        "restored",
        {
            "target": "",
            "operation": "field context",
            "panel_sha256": digest(actual),
            "trials": [
                {k: t[k] for k in ("selector", "center", "halo", "outcome", "sha256")}
                for t in actual["trials"]
            ],
        },
    )
    return actual
