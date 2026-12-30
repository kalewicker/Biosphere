"""One trusted learner invocation, with no project or evaluator arguments."""

import json
import resource
import runpy
import sys

if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_FSIZE, (1048576, 1048576))
    request = json.load(sys.stdin)
    model = runpy.run_path("model.py")
    if "config" in request:
        result = model["initial"](request["config"])
    elif "reset" in request:
        result = model["reset"](request["state"], request["reset"])
    else:
        state = request["state"]
        result = []
        for signal, feedback in request["samples"]:
            state, prediction = model["step"](state, signal, feedback)
            # Snapshot before a plugin can mutate the same object on its next step.
            result.append(json.loads(json.dumps([state, prediction], allow_nan=False)))
    json.dump(result, sys.stdout, allow_nan=False)
