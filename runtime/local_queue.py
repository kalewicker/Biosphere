"""Run the E11 CPU queue with a local enrolled worker and its normal receipt path."""

import json
import sys
from pathlib import Path

from distributed.protocol import describe
from distributed.queue import initialize, transact
from distributed.worker import work


def main(action, root, binary):
    queue = root / "queue"
    if action == "run":
        initialize(queue, "cpu", 60)
        name = "local"
        transact(
            queue, name, {"op": "enroll", "descriptor": describe(binary, "cpu", 64)}, admin=True
        )
        while (
            work(binary, "cpu", 64, name, root / "spool", lambda msg: transact(queue, name, msg))[
                "status"
            ]
            != "idle"
        ):
            pass
        (root / "report.json").write_text(json.dumps(transact(queue), sort_keys=True))
    report = transact(queue)
    if not report["complete"] or json.loads((root / "report.json").read_text()) != report:
        raise ValueError("incomplete or inconsistent worker receipts")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
