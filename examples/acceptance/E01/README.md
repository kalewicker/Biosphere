# E01 · One accepted square per seed

Run the [quick start](../../../README.md#build-and-run) from the repository root. The fixture raises SIGKILL in its own process on the first attempt for seed 2. The budget allows five seconds per attempt and one retry after a crash. The three planned trials are fixed before execution.

| Seed | Attempts | Expected outcome |
|---:|---:|---|
| 1 | 1 | 1 |
| 2 | 2 | Signal 9 retained, then 4 |
| 3 | 1 | 9 |

The machine receipt is `reports/summary.json`. Its Markdown companion links the original study, lock, results and attempt logs. The [contract test](../../../tests/contract/check.py) checks the exact values and attempts, SQL selection, idempotent resume and byte-for-byte report reconstruction. A second scenario kills the coordinator and recovers pending work. These are engineering checks with deterministic inputs.
