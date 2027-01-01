# BS-009 and BS-010 · Life and canonical state

The [example](../examples/life.yaml) uses Conway B3/S23 on an 11 by 9 grid. Each update reads one grid and writes another. Cell (0, 0) is the top left. The periodic treatment wraps both axes. Fixed-zero treats all exterior cells as dead. The rule is deterministic and does not consume the replicate seed.

## Execution

Keep `biosphere-life` and any selected GPU worker beside `biosphere`. The CLI locates that worker automatically and records its digest. Each logical job uses a fresh process with one attempt and the recipe's wall timeout. The [backend interface](../compute/api/life.hpp) accepts a logical grid, advances one complete tick per call and exposes a read-only byte view until the next step. Dispatch is synchronous. The [hardware procedure](../docs/devices.md) describes the development GPU workers and their evidence.

The current execution profile requires one per-tick count series, one regularly sampled grid series and one final count endpoint. Execution allows up to 1,000 jobs, 16,448 count samples across all jobs, 16 Mi cells per grid and seven bytes per cell against the host buffer budget. Counts and work include tick zero.

| Horizon | Maximum cell states processed per study | Additional output bounds |
|---|---:|---|
| 1–256 ticks | 134,217,728 | Existing short-run schedule |
| 257–4,096 ticks | 2,147,483,648 | 257 scheduled frames per job and 134,217,728 cells across scheduled writes |

The longer horizon trades recording frequency for compute. A scheduled write counts once at tick zero, the endpoint or any tick selected by either the snapshot or checkpoint cadence. A rolling checkpoint counts even when later retired. Protective checkpoints can interrupt the schedule under storage pressure. The storage plan separately reserves rolling slots and includes up to nine extra bytes per tick for the population prefix in each long-run manifest. Count queries remain indexed in chunks of 64 samples. The extended horizon applies to native Life campaigns. Causal recording and other engine limits are unchanged.

## Paired comparisons and exports

For an ordinary study, set `analysis.compare` to exactly two distinct treatment
IDs. Additional treatments still run. The report pairs only the two named
treatments within each seed, in the requested order. The dedicated
[fork protocol](life-fork-v1.md) uses its own control, sham and intervention
analysis. Life ignores the replicate seed, so repeating seeds provides no
independent evidence of an effect.

`reports/summary.json` contains one `comparisons` entry per seed with the two
treatment IDs, run IDs, states, status and first differences. A complete pair
with no observed difference has null difference ticks. A missing member gives
`status: missing` and null ticks for the pair. The individual states explain
which member is unavailable. Counts are per tick. Grid differences use only
sampled observations. The legacy `comparison` object remains for a complete
two-job study. Reindexing an older invalid contrast reports
`comparison_error` and preserves its run evidence.

Markdown and JSON are always available. Request `csv` or `parquet` in
`analysis.outputs` for the corresponding `reports/summary.csv` or
`reports/summary.parquet`. Both contain the same endpoint table with one row
per planned run, including failed and pending runs. Pair fields appear on
both members. Filter to `comparison_role = left` to count pairs once. Those
fields are empty for unrelated runs and dedicated three-arm forks. Missing
values are blank in CSV and null in Parquet. The full traces, attempts and
fork journals remain in JSON. The CLI writes these small tables locally
without an external runtime. CI also reads them with PyArrow.

## Checkpoint retention

`biosphere plan examples/life.yaml --dry-run` lists retained ticks per job,
total final snapshot bytes and a conservative upper bound allowing two extra
rolling files for the serial campaign. These sizes include the snapshot header.
Other evidence, reports, filesystem overhead and copies in descendants are
outside this estimate.

- Include `latest` in `record.keep`. It retains the final checkpoint. On a
  successful run, `[latest]` permits restore only at the last tick.
- Add `initial` to retain the starting checkpoint, including the start of a restored suffix.
- Add `pinned` to retain scheduled checkpoints coinciding with recorded grids.
  For checkpoint-only times, also specify `record.pinned_ticks` with distinct
  scheduled ticks. For example, with checkpoints every 12 ticks, grids every
  eight and a stop at 48, `keep: [initial, latest, pinned]` and
  `pinned_ticks: [12]` retain 0, 12, 24 and 48.

The worker reads back, verifies and decodes each replacement before retiring
the previous unpinned checkpoint-only file from its own attempt. Observations
remain available even when they do not qualify for restore. Fork and restore
use the checkpoint list in the committed evidence and copy the chosen state.
No retention pass deletes files from an existing parent or specimen. Reindex
uses the evidence as written, including checkpoints saved by older workers.

## Binary snapshot

Each attempt writes `output/<tick>.life` once when either a grid observation or checkpoint is due. The v1 header has no padding. Integers use unsigned little-endian encoding.

| Offset | Bytes | Meaning |
|---:|---:|---|
| 0 | 8 | ASCII `BSLIFE01` identifies the version and rule |
| 8 | 4 | Width |
| 12 | 4 | Height |
| 16 | 4 | Boundary, 0 for fixed zero and 1 for periodic |
| 20 | 8 | Committed tick |
| 28 | width × height | One byte per cell, 0 or 1, index y × width + x |

Evidence lists the sampled frame ticks, checkpoint ticks, SHA-256 digests of complete files, count samples from the start tick onward, backend and dispatch count. The terminal outcome binds that evidence. State comparison between treatments excludes the header because the boundary field itself differs. Replay within a treatment compares all bytes.

## Restore and scope

`biosphere restore PARENT TICK NEW_CAMPAIGN` requires a committed successful attempt for each job and a listed checkpoint at the requested tick. The CLI checks the attempt identity, evidence, digest, format, shape, tick, boundary and binary cells before creating the child. The new campaign retains its own copies of the starting snapshots, the parent campaign ID and per-run hashes. The worker checks its input again, observes the saved state and starts updating at the following tick. Reports cover the child interval only. For interrupted studies, use [latest common checkpoint recovery](checkpoint-recovery.md). A missing manifest in one treatment can force all paired runs back to a previous retained tick.

The [contract test](../tests/contract/life.py) checks both the default four-tick observation cadence and a dense trace against the independent frozen coordinates. It also loads alternate states into the worker, including a block in the bottom-right corner and a period-two oscillator. In the default study, counts first differ at tick 25 and sampled grids at tick 28. At tick 48 the periodic grid has five live cells and the fixed-zero grid has four.

## Strict placement

Set `execution.backend` to `cpu`, `metal`, `cuda` or `rocm`. Only `placement: require` is implemented. Validation checks the recipe. Planning, running and restoring a native study require a successful worker preflight on CPU as well as GPU. This launches an isolated worker with a 30-second deadline, allocates buffers at the requested dimensions and checks a three-cell pattern becoming a block. A missing worker, wrong backend, failed readback or device budget excess stops launch. A later device failure fails the attempt. There is no CPU fallback.

The device budget covers two byte grids and one 32-bit live counter. Runtime and driver overhead are excluded. One initial dispatch counts the supplied grid without advancing time. Each subsequent dispatch reads one grid, writes the other, and atomically counts live output cells. The worker synchronizes before reporting the count or reading a snapshot. The host initializes the grid, schedules updates and handles serialization, hashing and reporting.

The trace's `placement` object records device and runtime information, group geometry, kernel, logical buffer bytes, count backend and completed update count. The initial count contributes to `count_samples` only. These are worker receipts from completed dispatches, without a vendor profiler trace. The v1 snapshot bytes are unchanged. Existing CPU campaigns without placement metadata remain readable. A restore uses the parent recipe's backend, so this test does not certify cross-device restore.


## Regressions

The [correctness suite](../tests/contract/correctness.py) covers reordered
treatments, missing pairs, explicit pins, interrupted writes, exported rows,
reindex and unavailable workers. The optional reader check uses PyArrow
only in the test process.

```sh
ctest --preset cpu-release -R experimental_correctness --no-tests=error --output-on-failure
uv run --with pyarrow==19.0.1 python tests/contract/correctness.py build/cpu-release/biosphere --pyarrow
```
