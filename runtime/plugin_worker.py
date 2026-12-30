"""One trusted SDK call in a fresh interpreter. No project imports or registry."""

import json
import resource
import runpy
import sys
from pathlib import Path


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def main():
    request = json.loads(sys.stdin.buffer.read())
    resource.setrlimit(resource.RLIMIT_FSIZE, (2**20, 2**20))
    api = runpy.run_path(sys.argv[1])
    for key in ("validate", "initial", "advance", "observe"):
        if not callable(api.get(key)):
            raise TypeError("missing engine function " + key)
    config = request["config"]
    original = canonical(config)
    if api["validate"](config) is not True:
        raise ValueError("engine rejected configuration")
    response = {"valid": True}
    if "first" in request:
        state = request["state"] if "state" in request else api["initial"](config)
        samples = []
        for tick in range(request["first"], request["last"] + 1):
            if tick > request["first"]:
                state = api["advance"](state, tick, config)
            encoded = canonical(state)
            if len(encoded) > request["state_bytes"]:
                raise ValueError("engine state exceeds declared bound")
            state = json.loads(encoded)
            sample = api["observe"](json.loads(encoded))
            if request.get("dated_events"):
                block = canonical(sample)
                if not isinstance(sample, list) or len(sample) > 4 or len(block) > 512:
                    raise ValueError("event budget exceeded")
                sample = json.loads(block)
            elif type(sample) is not int or not -(2**63) <= sample < 2**63:
                raise ValueError("expected signed 64-bit observation")
            samples.append(sample)
        response.update(state=state, samples=samples)
    if canonical(config) != original:
        raise ValueError("engine changed configuration")
    Path(sys.argv[2]).write_text(canonical(response))


if __name__ == "__main__":
    main()
