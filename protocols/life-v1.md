# BS-009 · CPU Life and canonical state

The [example](../examples/life.yaml) uses Conway B3/S23 on an 11 by 9 grid. Each update reads one grid and writes another. Cell (0, 0) is the top left. The periodic treatment wraps both axes. Fixed-zero treats all exterior cells as dead. The rule is deterministic and does not consume the replicate seed.

## Execution

Keep `biosphere-life` beside `biosphere`. The CLI locates that worker automatically and records its digest. Each logical job uses a fresh process with one attempt and the recipe's wall timeout. The [backend interface](../compute/api/life.hpp) accepts a logical grid, advances one complete tick per call and exposes a read-only byte view until the next step. Dispatch is synchronous. GPU queues, fences and device-qualified kernels remain future work.

The current execution profile requires one per-tick count series, one regularly sampled grid series and one final count endpoint. It retains the start, end and all scheduled checkpoints, even when a recipe requests pruning. The reference path produces Markdown and JSON. CSV and Parquet export are pending. Execution preflights at most 64 jobs, 256 ticks, 16 Mi cells per grid, five bytes per cell against the host buffer budget and 128 Mi cell states across the full study. The latter includes tick zero. These are reference implementation limits, separate from the recipe schema.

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

`biosphere restore PARENT TICK NEW_CAMPAIGN` requires a committed successful attempt for each job and a listed checkpoint at the requested tick. The CLI checks the attempt identity, evidence, digest, format, shape, tick, boundary and binary cells before creating the child. The new campaign retains its own copies of the starting snapshots, the parent campaign ID and per-run hashes. The worker checks its input again, observes the saved state and starts updating at the following tick. Reports cover the child interval only. This is a replay of a completed study. Recovery of an interrupted Life writer and automatic fallback to older checkpoints are still open.

The [contract test](../tests/contract/life.py) checks both the default four-tick observation cadence and a dense trace against the independent frozen coordinates. It also loads alternate states into the worker, including a block in the bottom-right corner and a period-two oscillator. In the default study, counts first differ at tick 25 and sampled grids at tick 28. At tick 48 the periodic grid has five live cells and the fixed-zero grid has four.
