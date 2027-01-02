# NeuroLab · Apple baseline

See the [109-item specification audit](progress.md) and [evidence ledger](progress.csv) for the post-Step 10 review.

R00 is open. The baseline uses an isolated Git archive of `3fc39ff4ed196d0ebe7c9605e835143de958b2af` with no local edits. The shared checkout had concurrent field and build changes. This measurement does not cover subsequent revisions. The plan revision of 31 December 2026 has 109 items across 12 supplements. Its scope file has SHA-256 `2da04f80d6454341749fc11e393630d7e63e89c1aab054e472fc4eb36e943c17`. The supplied archive stays local.

| Item | Status | Evidence or next check |
|---|---|---|
| CORE01 | Implemented | [Inherited inventory](audit.csv) and [host results](../../benchmarks/receipts/neuro-r00-3fc39ff.json). Independent review outstanding. |
| CORE02 | Implemented | CPU and Metal Release install, strict placement refusals and Apple E02 checks. Independent review outstanding. |
| CORE03 | Implemented | [Point circuit v1](point.md) resolves scoped identities, units, clocks and frame. The installed test pins the legacy sparse checkpoint. Independent review outstanding. |
| MTL01 | Implemented | [Installed point library and machine probe](../../benchmarks/receipts/neuro-point-metal-m1-pro.json) exercised all specified lengths and offset guards. Independent review outstanding. |

Codex owns these baseline observations. No item has independent sign-off. In the inventory, demonstrated refers only to the named CTest fixture, partial narrows its interpretation, and unavailable means this build supplied no corresponding test. The [legacy register](../supplemental.csv) gives implementation and test locations by ID. Qt display behavior is outside the headless checks. The baseline records installed binaries without user plugins.

## Circuit progress

[Run the example](point.md) to pause with a delayed signal in flight, resume and compare the original, sham and suppressed traces. [CPU evidence](../../benchmarks/receipts/neuro-circuit-cpu-v1.json) covers the first point model and a single pending event intervention. CELL02 and SYN01 remain open. The [Metal comparison](point.md#metal-membrane-reference) covers the membrane and all four restart routes at 28 ms. The [resident batch](point.md#resident-metal-batches) now runs delayed delivery and exponential contact currents on the GPU. The [installed scheduler check](../../tests/contract/point_batch.py) exercises full ring reuse and all four cross-device paths. [Local learning](learning.md) now covers pair, triplet and reward rules on CPU and resident Metal, four mask controls and a retirement journal. The [Studio current-clamp demo](studio.md) now compares individual deliveries. The [M1 Pro crossover measurements](crossover.md) cover the current LIF implementation. The [five-site reader](five-site.md) accepts a pinned two-copy recording. Historical source verification remains open. The separate [V4-062 reader](learning-archive.md) audits recorded learning comparisons across fixed and mixed histories.

| Item | Status | Evidence and limit |
|---|---|---|
| CORE04 | Implemented for point v1 | [Wraparound evidence](../../benchmarks/receipts/neuro-batch-m1-pro.json) includes 64 simultaneous sources, four delay classes, six interrupted boundaries and ordered restoration. Independent review outstanding. |
| CORE05 | Active | State, receptor traces, masks and pending arrivals transfer across devices. Corruption is rejected before execution. Durable multi-generation publication remains open. |
| CELL07 | Partial | [Passive cable and differential electrode](cable.md) cover pair decay, pulse charge, dense Y comparison, spatial refinement and restart on CPU. CELL05, general morphology and independent review remain open. |
| RED01 | Partial | [Installed playback contract](../../tests/contract/neuro_five_site.py) passed on synthetic data. The V4-041 source, calibration and independent review remain outstanding. |
| UX01–02 | Partial | Installed scratch rig, linked samples and single-event suppression on CPU and Metal. Full instrument coverage, managed histories, accessibility review and prerequisites remain open. |
| SYN04 | Partial | [Timing and reward tests](../../tests/contract/neuro_learning.py) cover two-cell current contacts. SYN02 and independent review remain open. |
| SYN09 | Partial | Retirement cancels in-flight delivery and survives restart. Relocation, custom rules and prerequisites remain open. |
| MTL02 | Active | Shared and private state with a synchronous timestamped trace tile. Asynchronous slow-reader and stale-generation injection tests remain open. |
| MTL03 | Active | Two device passes use fixed contact slots and incoming adjacency. The scan-based alternative and other synapse mechanisms remain open. |
| MTL04 | Active | [P01 and P02 measurements](crossover.md) include 18 workloads, a refined independent-cell bracket and a forced missing kernel. AdEx, larger shapes, competing scheduling strategies and independent review remain open. |

## Reproduce the original baseline

From a working copy containing this directory, choose a fresh working directory outside the source tree. Use CMake, Ninja, the macOS SDK and the dependencies in [the build guide](../clean.md). The original run supplied the two hash-checked archives via BIOSPHERE_ARCHIVES. Default configuration fetches the same pins.

```sh
repo=$PWD
work=$(mktemp -d)
git archive 3fc39ff | tar -x -C "$work"
awk -F, 'NR>1 && $4!="-" {print $4}' docs/neuro/audit.csv | sort -u > "$work/selection"
cd "$work"
cmake --preset macos-metal
cmake --build --preset macos-metal -j 7
cmake --install build/macos-metal --prefix "$work/install"
ctest --test-dir build/macos-metal --tests-from-file "$work/selection" -j 3 --output-on-failure
python3 "$repo/tests/contract/neuro_baseline.py" "$work/install/bin"
python3 "$repo/benchmarks/apple_e02.py" build/macos-metal/e02-metal-*/*-*.json
```

Use CTest 3.29 or newer for file selection. The [Apple E02 evaluator](../../benchmarks/apple_e02.py) revalidates raw exchange receipts through the frozen v1 harness. Require four ordered CPU/Metal routes for each of L1, F1 and H1. The remaining 36 routes stay visible as deferred for this profile. Exit 2 indicates an unmet Apple requirement and 1 indicates invalid evidence. The [historical protocol](../../protocols/e02.md) remains unchanged. A required unavailable provider must fail before campaign creation. Explicit alternatives in older recipes retain their original semantics.

## Integration findings

The [installed probe](../../tests/contract/neuro_baseline.py) drives the original examples. The [CLI](../../apps/cli/main.cpp) dispatches sparse rates to the [FP64 interpreter](../../engines/neural/sparse.cpp) or the [Metal worker](../../compute/metal/neural.mm). Each integer tick reads old activity in target and edge order, commits new activity and then updates traces and weights when modulation is present. No physical time unit is assumed. The two steps agree exactly in activity. Weight tolerance is 1e-6. With delay two, the initial signal reaches unit 2 on tick three. Reading the tick-one snapshot in a separate consumer leaves the resumed checkpoint unchanged. This tests an external reader only. The [native regression](../../tests/contract/neural.py) rejects a cross-profile restore. Portable rate snapshots remain open.

Life uses the recipe compiler, placement, campaign catalog and summary report. At tick 48 the periodic world retains five live cells and the wall world four. Both backends agree on every count and common frame digest at snapshot strides two and four. A third observation failed the two-observer preflight in [Life](../../engines/lattice/life.cpp). Timing samples include process launch and storage and support no speedup claim.

The sparse CLI returns activity and a checkpoint directly. It lacks a managed study with indexed traces and interactive intervention forks. Keep the [project service](../../runtime/project.py), [instruments](../instruments.md) and [Studio](../studio.md) as the integration path. Life already exercises matched branches and linked analysis. The separate E09 integer learner and sparse v1 update must retain their distinct semantics.
