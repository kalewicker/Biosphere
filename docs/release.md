# E13 release qualification

**Open.** Biosphere 0.1.0-dev has unsigned POSIX development archives. A
successful run checks a particular package, device and time budget. No run
authorizes promotion to 1.0.

For a fresh local installation from source, see the [clean build and replay procedure](clean.md).

## Install and remove a development archive

Follow the [build prerequisites](../README.md#build-and-run). Use the matching
architecture and OS. SQLite 3.38+ with JSON, the C++ runtime and the linked
OpenSSL libcrypto must be available on the target. On the M1 Pro the executable
uses Homebrew OpenSSL 3 under /opt/homebrew. Accelerator workers need the
corresponding driver and runtime. Check with `otool -L` on macOS or `ldd` on
Linux for a trusted local build.

```sh
cmake --preset cpu-release
cmake --build --preset cpu-release --target package
prefix=$(mktemp -d)
tar -xzf build/cpu-release/Biosphere-*-cpu.tar.gz -C "$prefix" --strip-components=1
"$prefix/bin/biosphere" version
"$prefix/bin/biosphere" run "$prefix/share/biosphere/examples/life.yaml" "$prefix-study"
"$prefix/bin/biosphere" report "$prefix-study"
```

Expect two completed runs and final counts 5 and 4. The CLI, workers, examples,
E01 fixture and SDK travel together. The Python project runtime and its workflow modules ship with the CLI.
The viewer and standalone benchmark scripts still use the checkout. To uninstall, remove only the extracted prefix.
Retain the separate study directory and any original worker binaries needed
for exact continuation. The CLI uses local files without sign-in.

## Reproduce the checks

The [protocol](../examples/acceptance/E13/README.md) fixes the workload,
memory allowance and stop conditions. CTest runs a short version. Each
invocation builds a new TGZ from a configured and built tree, extracts it
into a fresh directory, moves it, and runs from a fresh home with a minimal
PATH. It keeps the host system libraries. Archive hashes identify the exact
test input and may vary across packaging runs.

```sh
ctest --preset cpu-release -R release_e13 --no-tests=error --output-on-failure
python3 benchmarks/e13.py build/cpu-release cpu build/pilot-cpu --seconds 60 --mixed-seconds 60
python3 benchmarks/e13.py build/macos-metal metal build/pilot-metal --seconds 60 --mixed-seconds 60
```

Use a fresh output stem per attempt. JSON and Markdown appear next to each
other. A failed command or mismatch stops the run and records the stage.
Review failed receipts for local paths before sharing. The test uses temporary
campaigns. A 128-byte process file limit exercises a real short write and a
SQLite write failure without filling the host volume. The test checks the old
catalog before deleting its disposable copy, then rebuilds reports without
the original external worker. It also restores Life at tick 12 and inspects
the migrated history after removing the installed workers.

The [CPU pilot](../benchmarks/receipts/e13-cpu-arm64.md) and
[Metal pilot](../benchmarks/receipts/e13-metal-m1-pro.md) record one minute
each of single-process endurance and mixed operation on the M1 Pro.
[CPU JSON](../benchmarks/receipts/e13-cpu-arm64.json) and
[Metal JSON](../benchmarks/receipts/e13-metal-m1-pro.json) include the measured
durations, sample counts, digests and campaign totals.

## SYS27 grid benchmarks

The [B01 and B02 receipt](../benchmarks/receipts/grids-m1-pro.json)
records the first M1 Pro baseline. It took 20.13 seconds on AC power.
macOS reported no recorded thermal warning. Dynamic clock frequencies
were unavailable. All 12 points passed. There is no prior matched
baseline for a regression decision.

| Workload | CPU M updates/s | Metal M updates/s | Metal / CPU | CPU / Metal preview overhead |
|---|---:|---:|---:|---:|
| Life 127 × 131 | 211.07 | 70.44 | 0.33× | +0.78% / +1.59% |
| Life 1024² | 197.69 | 1345.63 | 6.81× | +1.58% / −1.93% |
| Life 4096² | 201.58 | 3653.41 | 18.12× | +1.18% / +19.30% |
| Gray–Scott 512² | 278.61 | 617.28 | 2.22× | — |
| Gray–Scott 2048² | 320.59 | 2701.48 | 8.43× | — |
| Gray–Scott 4096² | 319.06 | 2940.91 | 9.22× | — |

The headless Life lead switched between 127 × 131 and 1024².
Metal led at every measured field size. These observations apply to
this scalar CPU implementation and this GPU. Timing noise can produce
negative paired overhead. The data do not establish a preview speedup.

Run the [driver](../benchmarks/grids.py) with fresh Release Ninja
binaries and a new output path. Omit the accelerator for CPU alone.
Use the same physical machine and power conditions for comparisons.

```sh
cmake --preset macos-metal
cmake --build --preset macos-metal
python3 benchmarks/grids.py build/macos-metal build/grids-repeat.json --accelerator metal \
  --baseline benchmarks/receipts/grids-m1-pro.json
```

A median throughput drop over 10% in headless or preview mode produces a
nonzero exit after saving the report. Repeat under controlled conditions
and investigate any reproducible loss before release. Record the cause
and any accepted tradeoff. An interrupted or failed matrix cannot serve
as a complete baseline.

The [worker harness](../apps/cli/grid_benchmark.hpp) exercises fixed
native backend sizes without campaign I/O. Normal campaign limits still
apply, including the 1024² field limit. Each process records first setup
and one cold step separately, warms each mode, then runs six repetitions
of eight synchronous steps from fresh identical state. The receipt
includes process wall time, all repetitions, medians and extrema.
Setup and validation fall outside the step timings. Square grids repeat
a 32² periodic tile. The odd grid uses its entire torus.

- **B01** records launch through completion for every dispatch, including
  device waits. Median headless CPU / Metal times were 78.8 / 233.0,
  5279.4 / 772.6 and 83180.5 / 3618.4 microseconds in ascending size.
  Preview copies the entire grid into alternating host pages every step.
  The order of headless and preview runs reverses each pair. This measures
  frame capture only. Enqueue-only latency and interactive rendering
  remain unmeasured. The worker checks every final byte, the live count
  and both retained preview frames against an independent Life update.
- **B02** compares both float32 channels at every final site with a
  float64 stencil. The largest absolute error was 1.008 × 10⁻⁷ and
  the largest fraction of the bound was 1.21% using 2 × 10⁻⁶ plus
  2 × 10⁻⁵ times the reference magnitude. Effective traffic counts
  one read and one write per site, 16 bytes total. Metal reached
  9.88, 43.22 and 47.05 GB/s by this convention. This is a logical
  rate, independent of cache behavior. Peak backend grid storage is
  calculated from the two resident buffers, 4, 64 and 256 MiB on
  CPU and Metal. CUDA and ROCm additionally stage one full grid and
  include readback per step. These figures exclude input fixtures,
  reference data, allocator and driver overhead.

SYS27 remains open for B05–B08, additional physical hosts, regression
review and candidate endurance.

## SYS27 ordered rewrites

The [B03 receipt](../benchmarks/receipts/rewrites-m1-pro.json)
records 12 points on the M1 Pro in 12.27 seconds on AC power.
All decisions and resulting edges matched the expected values.
The table gives median rates in millions per second. Each pair of
numbers shows CPU first and Metal second.

| Join pattern | Edges | Candidates/s (M) | Committed/s (M) | Metal / CPU |
|---|---:|---:|---:|---:|
| Regular | 10,000 | 5.616 / 2.562 | 2.808 / 1.281 | 0.46× |
| Regular | 100,000 | 4.031 / 3.562 | 2.015 / 1.781 | 0.88× |
| Regular | 1,000,000 | 3.009 / 2.956 | 1.504 / 1.478 | 0.98× |
| Skewed | 10,000 | 6.163 / 2.877 | 1.183 / 0.552 | 0.47× |
| Skewed | 100,000 | 4.254 / 3.549 | 0.817 / 0.681 | 0.83× |
| Skewed | 1,000,000 | 3.156 / 2.919 | 0.606 / 0.560 | 0.93× |

There was no measured crossover. The CPU led on median throughput
at all six sizes and patterns. The small gap at one million regular
edges is within the trial spread. This is the first matched baseline.
Use a fresh output path to compare a later build on the same host.

```sh
python3 benchmarks/grids.py build/macos-metal build/rewrites-repeat.json \
  --accelerator metal --rewrites --baseline benchmarks/receipts/rewrites-m1-pro.json
```

Each [fixture](../apps/cli/rewrite_benchmark.hpp) uses independent
100-edge blocks. Regular blocks have 25 groups of two incoming
and two outgoing edges. Skewed blocks have one 1-by-63 hub and
nine 2-by-2 groups. Every join satisfies the predicate. Only the
diagonal pairs win in each group. Regular blocks commit 50 of 100
matches (50% conflict), skewed blocks 19 of 99 (80.81% conflict).
These workloads exercise two parallel claim rounds. Longer dependency
chains and concentrated hubs have separate correctness tests.

A point consists of a cold batch, one warm-up and six timed batches.
Every timed batch includes construction of the host join, matching,
arbitration and applying the swaps. Metal also includes packing,
upload, all dispatch waits and readback. Backend setup and full result
checks are separate. The paired rate comparison and 10% regression
gate use committed rewrites per second.

Peak scratch excludes caller input and returned edges, pairs and
marks. It counts the sort index on CPU (4 bytes per edge) and both
host and device work buffers on Metal (about 120 bytes per regular
edge or 119.6 per skewed edge). With results included, the regular
million-edge batch requires 29,000,000 CPU or 148,000,008 Metal
payload bytes. These sizes follow from simultaneously live array
lengths and exclude allocator, stack and driver overhead.

The [sparse path](../protocols/hypergraph-v1.md#sparse-ordered-rewrites)
is currently available through the backend API and benchmark worker.
Campaign limits remain unchanged. Device-side join construction,
tiled execution, planner cost estimates and CUDA/ROCm measurements
remain open.

## SYS27 bounded growth

The [B04 receipt](../benchmarks/receipts/growth-m1-pro.json) covers
H2 doubling on CPU and Metal and [SUB10](recursive.md) recursive
growth on CPU. The M1 Pro was on AC power and reported no recorded
thermal warning. Clock frequencies were unavailable. The matrix took
20.31 seconds. Each point includes a cold run, a separate warm-up and
six timed repetitions in fresh processes. All 72 forecasts matched
generation, stop reason, live count, payload and checkpoint size.
Every child matched a fresh uninterrupted reference. H2 matched
across backends, including the ordered event-derived birth IDs.

| Growth | Backend | Cap | Live count | Peak live bytes | Plan ms | Grow ms | Recover ms |
|---|---|---:|---:|---:|---:|---:|---:|
| H2 | CPU | 20 | 16 | 768 | 13.57 | 39.34 | 43.47 |
| H2 | Metal | 20 | 16 | 768 | 65.40 | 145.42 | 141.14 |
| H2 | CPU | 300 | 256 | 12,288 | 12.91 | 52.20 | 70.53 |
| H2 | Metal | 300 | 256 | 12,288 | 69.01 | 166.52 | 177.18 |
| H2 | CPU | 2,048 | 2,048 | 98,304 | 13.42 | 158.63 | 315.84 |
| H2 | Metal | 2,048 | 2,048 | 98,304 | 71.58 | 271.95 | 438.94 |
| Recursive | CPU | 20 | 17 | 544 | 4.45 | 5.67 | 6.24 |
| Recursive | CPU | 300 | 257 | 8,224 | 4.03 | 5.78 | 5.90 |
| Recursive | CPU | 2,048 | 1,025 | 32,800 | 4.10 | 5.33 | 5.81 |

Times are medians. The receipt preserves every process duration and
the minimum and maximum. Plan runs the CLI forecast. Grow stops before
an unaffordable generation. Recover starts a new process, verifies and
restores the saved state, advances exactly one generation under a larger
cap and publishes the child. H2 includes campaign accounting and worker
placement. Recursive runs use a standalone CPU executable command.
Compare backends within the same workload. H2 showed no crossover.
These timings include process and filesystem overhead.

Peak live bytes count committed state at the largest complete generation
before the stop. H2 counts a 16-byte triple record with ID plus the 32
ASCII bytes of its birth ID. Its checkpoint byte count covers the binary
file alone. Recursive growth counts 32-byte arena rows. The metric
excludes scratch, checkpoints, allocator overhead, device copies and
process RSS. The receipt also records the recursive workspace forecasts.

Run the [driver](../benchmarks/growth.py) in an otherwise idle Release
build. This is a first baseline. A later matched run flags a median
latency increase over 10% for investigation.

```sh
python3 -B benchmarks/growth.py build/macos-metal build/growth-repeat.json \
  --accelerator metal --baseline benchmarks/receipts/growth-m1-pro.json
```

## Remaining gates

For a future candidate, build each preset on its actual host following the
[device instructions](devices.md). Reserve the host and monitor available
storage and power. These commands are long-running operator checks.

```sh
python3 benchmarks/e13.py build/macos-metal metal build/metal-day --seconds 86400
python3 benchmarks/e13.py build/linux-cuda cuda build/cuda-day --seconds 86400
python3 benchmarks/e13.py build/linux-rocm rocm build/rocm-day --seconds 86400
python3 benchmarks/e13.py build/macos-metal metal build/mixed-72h --mixed-seconds 259200
```

- Require 24 hours per GPU family and 72 hours of mixed operation. The mixed
  loop tests serial CPU and accelerator jobs on one host. Multi-host recovery
  is tracked separately in [E11](../protocols/distributed-e11.md).
- Qualify native installers on fresh machines, including Windows once supported.
  Verify uninstall, upgrades and access to earlier projects. Run a human
  walkthrough of the documentation and record known limitations in release notes.
- Extend the [isolated HFS+ exhaustion and recovery tests](storage.md) beyond macOS CPU workers to other target filesystems and accelerators.
  File-size limits do not establish ENOSPC or power-loss durability. Publication
  now uses private temporary files and removes failed writes before returning
  an error. A forced kill can still leave an uncommitted temporary file.
- Complete the [backend and exchange matrix](status.md), including real CUDA
  and ROCm receipts. Review model coverage, precision, budgets, visible failures,
  export provenance, source links and migration compatibility before promotion.
