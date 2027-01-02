# Development device inventory

| Backend | Runner | Evidence |
|---|---|---|
| CPU | macOS arm64, Apple Clang 17 | CPU Life, Gray–Scott, hypergraph, recovery and external batch tests |
| CPU | Ubuntu 24.04.5 LTS x86-64, Intel Xeon Platinum 8573C | [Installed reference operations](../benchmarks/receipts/hardware/linux-x86_64-cpu.json) |
| CPU | Windows Server 2025 x64, AMD EPYC 7763 | [Installed reference operations](../benchmarks/receipts/hardware/windows-x64-cpu.json) |
| Metal | Apple M1 Pro, macOS 15.8.3 | [Probe](../benchmarks/receipts/metal-m1-pro.json), [Life parity](../benchmarks/receipts/life-metal-m1-pro.json), [Gray–Scott](../benchmarks/receipts/field-metal-m1-pro.json) and [hypergraph](../benchmarks/receipts/hypergraph-metal-m1-pro.json) passed |
| CUDA | NVIDIA Linux host needed | [NVIDIA 12.8.93 build passed](https://github.com/kalewicker/Biosphere/actions/runs/52240394170/job/161548291865) for SM 80. Execution untested |
| ROCm | AMD Linux host needed | [HIP Clang 19 build passed](https://github.com/kalewicker/Biosphere/actions/runs/52240394170/job/161548292132) for gfx90a. Execution untested |

The three optional probes have the same v1 contract. Dispatch five groups of 64 lanes, update the first 257 unsigned words in place from index i to 3i + 7, and leave 63 padded sentinel words untouched. The host checks every word after synchronization. Standard output carries a JSON receipt with the backend, operation, shape, status, detected device details and successful output or an error. Missing hardware and failures return nonzero. The check covers this operation only. No backend has release qualification.

```sh
cmake --preset macos-metal
cmake --build --preset macos-metal --target biosphere-probe-metal
build/macos-metal/biosphere-probe-metal
```

The development probe compiles Metal source through the device runtime. Offline shader packaging remains open. For Linux, supply the runner's actual architecture when configuring the corresponding native toolchain.

```sh
cmake --preset linux-cuda -DCMAKE_CUDA_ARCHITECTURES="$NVIDIA_ARCH"
cmake --build --preset linux-cuda --target biosphere-probe-cuda
build/linux-cuda/biosphere-probe-cuda

cmake --preset linux-rocm -DCMAKE_HIP_ARCHITECTURES="$AMD_ARCH"
cmake --build --preset linux-rocm --target biosphere-probe-rocm
build/linux-rocm/biosphere-probe-rocm
```

Each preset includes a CTest test labeled `hardware`. CPU CI runs without these tests. The lint check only verifies the contents of the stored receipt.

## BS-010 · Native Life

Use one of the configure commands above, then build the entire preset. The following example targets Metal. On Linux substitute `linux-cuda` or `linux-rocm` and set the recipe backend accordingly. The test suite requires Python 3.10+ and real hardware. Confirm the probe and the Life, field and hypergraph tests run.

```sh
cmake --build --preset macos-metal
ctest --preset macos-metal -L hardware --output-on-failure
sed 's/backend: cpu/backend: metal/' examples/life.yaml > build/life-metal.yaml
build/macos-metal/biosphere run build/life-metal.yaml campaigns/life-metal
build/macos-metal/biosphere restore campaigns/life-metal 12 campaigns/life-metal-from-12
```

The Life test writes `build/<preset>/life-<backend>.json` on success. It runs periodic and fixed-zero grids at the normal and dense recording intervals. It compares each sampled grid against the frozen oracle, compares the uninterrupted CPU and GPU snapshot digests, and checks every saved grid from the restored suffix against the original run. It also tests empty, oscillator and corner-block inputs, including the last byte of the partial workgroup. The dense tests cover 98 uninterrupted and 74 restored grids across both boundaries. The normal cadence checks overlapping states and does not add independent trials.

The Metal development worker uses runtime-compiled MSL, shared buffers and the pipeline's execution width. CMake generates separate CUDA and HIP translation units from the [common kernel source](../compute/common/life_gpu.cpp.in). These select device zero, use a non-default stream and synchronize each count. HIP requires the AMD toolchain. The [Linux workflow](../.github/workflows/accelerators.yml) checks compilation only. Use an architecture matching the actual GPU for execution.

## Metal preflight reuse

Install the CLI and Metal workers from the same build. For native Life,
Gray–Scott and ordered hypergraph campaigns, the CLI can hand the first
fresh attempt to the process that qualified the selected Metal provider.
That process retains the device, library, pipeline and command queue.
It releases probe buffers and creates fresh simulation state and counters.
The worker meter starts with the attempt backend. Whole campaign timings
include the earlier preflight and pipeline compilation.

A standalone plan still exits after preflight. During execution, the
coordinator checks placement, reserves terminal storage and publishes
the attempt input and start record before transferring the directory
and open campaign lock over a private socket. The start record marks
the intended handoff with `prepared_worker` set to `metal.v1`. The
worker requires pipeline reuse for successful completion. It exits
after that attempt. Additional treatments and retries have independent
processes. No worker stays resident between commands.

An unused probe is reaped on rejection or cancellation. If the coordinator
dies during execution, the worker retains the lock until it finishes.
Recovery must wait for the lock. The [handoff tests](../tests/contract/prepared_metal.py)
cover abandoned probes, timeout, coordinator loss, restore and a two-treatment run.

## Gray–Scott F1/F2

The same presets build the field worker. The hardware test writes `build/<preset>/field-<backend>.json`. See the [field guide](../protocols/gray-scott-v1.md) for the per-value bounds, replay scope and CPU comparison. The Linux compile jobs cannot qualify either GPU.

## Ordered hypergraph

The [Linux compile checks](https://github.com/kalewicker/Biosphere/actions/runs/50558520081) build the CUDA and HIP workers. The hardware suite exercises the [shared integer kernel](../compute/common/ordered.h) through each native worker. It writes `build/<preset>/hypergraph-<backend>.json` after checking matches, multi-round claims, canonical checkpoints, growth and recovery. The [protocol](../protocols/hypergraph-v1.md) describes the fixtures and limits.

## Checkpoint interoperability

The [E02 harness](../protocols/e02.md) runs as part of the hardware suite for each configured backend. The M1 Pro passed all 12 CPU and Metal combinations. Each Linux GPU still needs its native worker runs and artifact exchanges with the other hosts.

## Threaded CPU grids

To run Life or Gray–Scott on four CPU threads, add `cpu_threads: 4` to
the recipe's existing `execution` block with `backend: cpu` and
`placement: require`. Leave `max_workers: 1` in place. It limits
campaign processes. The thread count includes the calling thread and
ranges from 1 through the smaller of 32 and the grid height. Omitting it
keeps the scalar path and the previous recipe identity. Explicit counts
participate in experiment identity, preflight, placement, worker input,
and terminal evidence. A missing thread receipt fails validation.

Each worker creates its helper threads once. Every update reads the old
grid, writes disjoint contiguous row ranges and waits for all threads
before swapping buffers. Life sums integer counts in row-range order.
Gray–Scott keeps the same per-cell FP32 operation order and host checks
before sample publication. Checkpoint bytes are independent of the thread
count. The diagnostic event tracer stays scalar to preserve event order.

### Ordered hypergraph rewrites

The hypergraph and growth recipes accept the same CPU placement with
`cpu_threads: 4`. Counts from 1 to 32 are valid even for a single seed
edge. Threads with empty ranges wait for the next batch. H1 partitions
matching by left edge and resolves conflicts in ascending edge ID order
on one thread. H2 assigns two output slots per parent in that same order,
preserving child IDs and birth records. Restore retains the pinned count.
Capacity and ID limits still stop the batch before it changes state.
External studies do not accept this setting.

### Grid example

```sh
awk '{print} /^  backend: cpu$/ {print "  cpu_threads: 4"}' examples/life.yaml > build/threaded-life.yaml
build/cpu-release/biosphere plan build/threaded-life.yaml
build/cpu-release/biosphere run build/threaded-life.yaml build/threaded-life
ctest --preset cpu-release -R '^threaded_grids$' --output-on-failure
python3 -B benchmarks/threaded_grids.py build/cpu-release build/threaded-grids.json
```

The [M1 Pro campaign comparison](../benchmarks/receipts/threaded-grids-m1-pro.json)
used a Release build with blocking condition variables. The earlier
[barrier version](../benchmarks/receipts/threaded-grids-barrier-m1-pro.json)
at `4f8e612` was faster locally but its 32-thread Life campaign
[timed out on hosted macOS](https://github.com/kalewicker/Biosphere/actions/runs/53197402637).
Helpers now sleep between dispatches and check the generation number
when they wake. The stress case retains its 45-second timeout.

Each engine ran eight alternating
one-thread and four-thread pairs, excluding first use and warm-up from
timing summaries. The clock covers CLI launch through completion,
including preflight, worker startup and reporting. All pairs matched on
sample histories and recorded snapshot digests. Final snapshots matched
the earlier [scalar CPU reference](../benchmarks/receipts/overhead-m1-pro.json).

| 256-step CPU campaign | Median paired speedup | Range |
|---|---:|---:|
| Life, 496², both boundaries | 2.72× | 2.68–2.77× |
| Gray–Scott, 352² | 1.68× | 1.59–1.73× |

These ratios measure elapsed campaign times on one machine. SYS27
compares campaigns with minimal loops at matched settings and retains
its separate 5% target.

## Native placement receipts

Life, Gray–Scott and ordered hypergraph recipes can set the following
fields under `execution` alongside their existing budgets and stop rules.

```yaml
  backend: metal
  placement: auto
  alternatives: [cpu]
  required_operations: [readback]
```

* `require` checks only the requested backend and rejects alternatives.
* `prefer` tries the backend then each explicit alternative in order.
* `auto` probes the same pool and picks the lowest elapsed probe time.
  Ties follow declaration order. Without alternatives the pool has one entry.

All three require the engine's operations when the optional
`required_operations` list is omitted. Life checks step, count and
readback. Gray–Scott checks a step and readback. Ordered hypergraphs
require the chosen rewrite and readback. Unsupported requirements,
insufficient device buffer budget, a missing executable or a failed
probe disqualify a candidate. Host scheduling, control, file I/O and
offline analysis cannot satisfy a device operation.

The calibration is one elapsed sample inside each worker, including setup,
data movement and result checks. Life and Gray–Scott use the requested
grid size. The graph probe runs competition and growth on three edges.
This is a selection heuristic. It cannot predict full campaign throughput
or establish physical device qualification. Separate dry runs may rank
providers differently. Hybrid multi-process placement remains open.

Inspect `placement` in the plan, `study.lock.json` or `reports/summary.json`
for the pool results, reason, device name, worker digest and operation list.
A standalone run plans afresh unless passed `--placement-lock` with the
plan's placement object as one JSON argument. Project submission saves
the decision for resource admission and passes it to execution. Each
attempt binds the receipt digest. Resume and fork recheck the pinned
provider, binary and device name without ranking again. Restore does the
same for auto and prefer. A new strict restore campaign requalifies its
requested backend and checks the original device name. Its restore
record includes the parent binary digest so a changed build is visible. A device
name cannot distinguish two identical cards. A failed attempt never
switches backend. Reindex checks the recorded decision offline. Older
strict locks retain their original backend and input format.

## SYS26 operation coverage

Browse the [generated Markdown reference](operations.md) or run
`biosphere operations` to print the compiled
[operation catalog](../compute/operations/catalog.json). It supplies the
required operations for the native Life, Gray–Scott and ordered hypergraph
profiles. The packaged copy lives under `share/biosphere/operations`.
Each declaration includes layout, boundary and aliasing rules, scratch
requirements, precision, replay expectations, reference code, test
vectors and backend implementations. The entries describe the current
reference profiles. A listed implementation still needs device evidence.

After editing the catalog, run `python3 scripts/operation_catalog.py`
and rebuild. The `hardware_receipts` test checks the generated reference,
source paths, compiled declarations and placement requirements together.

### Collect on each physical host

Use a matching checkout and complete build. Run the following from the
repository root with fresh output paths on an Apple silicon Mac.

```sh
python3 benchmarks/qualification.py collect build/macos-metal cpu build/cpu.json
python3 benchmarks/qualification.py collect build/macos-metal metal build/metal.json
python3 benchmarks/qualification.py matrix build/cpu.json build/metal.json
```

Use `build/cpu-release cpu`, `build/linux-cuda cuda` or
`build/linux-rocm rocm` on the corresponding Linux hosts. The
[collector](../benchmarks/qualification.py) creates an offline kit,
installs it in an empty directory and compares its catalog to the source.
It records the package inventory digest, worker and fixture hashes, host
and compiler details, UTC test time, strict placement plans and actual
worker results. Accelerator runs include the partial-group probe, GPU
identity and SDK. Metal records the highest reported Apple family
through Apple10 and the active AGX driver's bundle version. Linux uses
the loaded driver module version or source version with the kernel
release, plus the probe's runtime and driver API versions.

On Windows install the full x64 CPU kit, then run this command from the
matching checkout with the installation directory in `$prefix`.

```powershell
python -I -B benchmarks/qualification.py windows-installed "$prefix" windows-x64-cpu.json
```

The Windows collector runs the installation diagnostic and requires
all three workers. It records the component inventory, its canonical
JSON digest and the exact build metadata checked against that inventory.
The installer test performs this collection before removing the full kit.

The harness runs both Life treatments with dense and sampled observation
and checkpoint continuation, checks all Gray–Scott F1 cells against
the frozen bounds and runs F2 controls. It checks competing rewrites,
capacity stops, growth continuation and birth identities. Graph placement
names the rule. Both GPU rules use the catalog's `rewrite` kernel.
A GPU Life step and its count share a kernel. Readback is checked through
the observed data. These tests do not measure bus traffic or certify
every driver path.

### Interpret the matrix

The [macOS CPU](../benchmarks/receipts/hardware/macos-arm64-cpu.json)
and [Metal](../benchmarks/receipts/hardware/macos-arm64-metal.json)
receipts come from the same M1 Pro package. The
[Linux CPU receipt](../benchmarks/receipts/hardware/linux-x86_64-cpu.json)
was collected by the [Ubuntu release build](https://github.com/kalewicker/Biosphere/actions/runs/52240394159/job/161548291671).
The [Windows x64 receipt](../benchmarks/receipts/hardware/windows-x64-cpu.json)
comes from a [hosted Windows Server 2025 installation](https://github.com/kalewicker/Biosphere/actions/runs/53195236769/job/164731934881)
using MSVC 19.52 and an AMD EPYC 7763. It establishes scalar execution
on that runner. The four records share the operation catalog, recipes,
oracles and numerical limits. The Windows test scripts preserve executable
suffixes and explicitly close SQLite. The validator accepts the exact
earlier pair of Life and field script hashes only for macOS and Linux.

These receipts cover four of twelve platform and family checks. Several checks can
depend on the same physical machine.

The three CPU runs produced identical final Gray–Scott frame digests.
The Metal digest differed. All four passed the per-cell F1 bounds
at steps 1 and 16 with no nonfinite values. At step 16 each run's
largest absolute error was approximately 1.36 × 10⁻⁷. This evidence
supports bounded numerical replay across these devices.

To check all published rows, run the following.

```sh
python3 benchmarks/qualification.py matrix benchmarks/receipts/hardware/*.json --require-coverage
```

A missing platform or device class gives exit status 1 with that flag.
Without it, a valid partial inventory prints successfully. Invalid
receipts, failed tests, mismatched fixture or catalog hashes and changed
placement records are errors in either mode. Collection writes a failure
record if a worker is unavailable. Keep it for diagnosis and use a new
path on the next attempt. Review diagnostics for local paths before
sharing. Checksums detect accidental damage within trusted inputs.
They do not authenticate a worker.

The matrix tracks scalar CPU OS coverage, the M1 Pro and a second Apple
family, Linux and Windows CUDA with multiple architectures and a consumer
card, Linux Radeon and Instinct devices, and Windows AMD HIP. Model-name
checks for GeForce, Radeon and Instinct are conservative. Verify product
class, operating system support and driver eligibility manually before
promotion. Windows CUDA and HIP remain open. Separate release checks still
include broader threaded CPU and device conformance, the 48-route
[exchange matrix](../protocols/e02.md), multi-host worker recovery and
[endurance](release.md). This report cannot certify a release.

## Directed graph reduction

The standalone SUB03 path accepts the [multigraph example](../examples/graph.json).
Use an accelerator build and select its installed provider explicitly.
For Linux builds substitute `cuda` or `rocm` for `metal`.

```sh
biosphere substrate examples/graph.json --backend metal
biosphere project families --plan SUB03 --backend metal
biosphere project families --run SUB03 --backend metal
```

Omitting the backend runs the CPU reference. Studio lists installed
graph workers under **Substrate examples → SUB03 Graph**. A missing
device, unavailable worker or failed dispatch fails the selected run.
The family check compares both valid arms against a separate CPU run
and checks the invalid endpoint diagnostic.

The host validates stable IDs and packs two segments per vertex in
ascending ID order. Incoming links sort by source then link ID. Outgoing
links sort by destination then link ID. One device lane per segment
computes its degree and the sum of link IDs multiplied by their one-based
positions modulo 2³². The positional sum helps detect ordering mistakes
but can collide. A loop contributes once in each direction. The input
occupies `4 × (2V + 1 + 2E)` bytes and output occupies `16V` bytes.
Placement records logical buffer sizes, device, runtime, dispatch count
and threadgroup width. These sizes exclude driver and allocation overhead.

The [contract](../tests/contract/graph.py) checks an independent serial
oracle, reversed storage, relabeling with sparse IDs, empty segments,
a partial threadgroup, and 65,536 links entering a single vertex. It
also rejects an absent endpoint, duplicate ID, negative ID and excess
link count. The [arm64 CPU](../benchmarks/receipts/graph-cpu-arm64.json)
and [M1 Pro Metal](../benchmarks/receipts/graph-metal-m1-pro.json)
receipts have matching input and result digests for all six valid cases.
Run the corresponding hardware test with the following command.

```sh
ctest --preset macos-metal -R '^graph_metal$' --output-on-failure
```

This evidence covers the standalone integer reduction. Adjacency
construction stays on the host. Arbitrary weighted reducers, topology
edits, campaign placement and the SYS26 hardware matrix remain outside
this test. CUDA and HIP require their own builds and physical runs.
