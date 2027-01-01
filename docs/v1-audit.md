# Biosphere v1.0 readiness audit

See the [consolidated gates and causal baseline](baseline.md) for the current M00–M09 and E01–E13 assessment, reproducible state hashes and sham comparisons.

**Decision — v0.1 and v1.0 remain unqualified.** The strongest reusable path is
a headless run, saved evidence, report reconstruction and a matched Life fork.
The four-backend exchange requirement already blocks v0.1. Later experiments
demonstrate useful individual capabilities, but a researcher still needs
separate programs and data layouts to design, run, investigate and preserve
one study. Adding two GPU hosts would leave substantial product work.

This review compares design revision 1.0 of 19 December 2026
(`biosphere_implementation_plan.md`, SHA-256
`9d807b9f168d1468cd184e28afedfee3f3b9a51a7e07218475fe82c87e77af0d`)
with [c890e63](https://github.com/kalewicker/Biosphere/tree/c890e630dfc47cede3431038e02920a3dfe7789f).
Section numbers refer to that revision. The plan defines the target. Proposed
commands, technologies and examples alone provide no execution evidence.
This audit adds probes and documentation and leaves runtime behavior unchanged.

## Follow-up on the five correctness findings

The [post-repair CPU observations](../benchmarks/receipts/correctness-cpu-arm64.json)
and [regression suite](../tests/contract/correctness.py) supersede the five
findings below for current builds. Duplicate contrasts fail before launch,
multi-seed results are paired by ID and seed, CSV and Parquet are available,
retention honors explicit pins, and missing CPU workers fail planning.
See the [Life contract](../protocols/life-v1.md) for the supported policies
and historical reporting behavior. The remainder of this document records
the original audit at c890e63. The release and hardware gates remain open.

## Follow-up on shared campaign execution

The [project runtime](project.md) now covers local submission, scheduling,
resource reservations, recovery and catalog reconstruction. Its
[contract](../tests/contract/project.py) exercises the Life and external
reuse case below, including a later fork, and runs the E06–E11 reference
profiles. The original gaps below describe the audited commit. Desktop
attachment, remote scheduling across profiles, storage pressure guarantees
and general checkpoint recovery remain open.

## Follow-up on checkpoint publication

[Native recovery](../protocols/checkpoint-recovery.md) extends E03 publication
to Life and Gray–Scott. Recovery selects a shared boundary for paired runs.
The grid fault suite exercises partial writes using a per-file size limit.
General cross-component recovery remains open.

## Follow-up on storage pressure

[Bounded native writes and project admission](storage.md) add disk projections,
backpressure, protective checkpoints and explicit observation gaps. The
[isolated volume test](../benchmarks/receipts/storage-pressure-cpu-arm64.json)
recovered all three native CPU profiles after actual exhaustion on HFS+.
Other filesystems and accelerator exhaustion remain untested. The findings
below retain the original audit scope.

## Follow-up on engine extensibility

The [project engine SDK](project-engines.md) supports a fourth engine
through ordinary study and restore tasks. The installed test also defines
a new engine outside the installation and runs it alongside Life. This
covers CPU Python modules with JSON state and one integer measure.
[Extension discovery](extensions.md) now resolves C and Python providers in
project plans. [Composable studies](composition.md) add typed observers,
Python initializers, scheduled interventions and feedback controllers to
both CPU SDK profiles. Recovery tests cover controller memory, chronological
decisions and mixed C and Python observations. Additional C schemas,
stateful observers, device providers and external protocol levels 2–6 remain open.

## Follow-up on multi-engine environments

[Project environments](environments.md) reuse E08 proportional clearing for
closed accounts and add declared couplers, multi-rate clocks and joint
checkpoint publication to CPU SDK studies. Tests cover exact water transfers,
grid-to-sandpile signals and failed-interval recovery. [Open systems](open-systems.md)
add cumulative flow budgets, gated disturbances, conversion and nested
single-engine assemblies. Tests exercise controller memory, local edit
timing and failed budget recovery. Deeper nesting, device execution and
distributed exchanges remain open.

[Environment forks](environment-forks.md) now compare one nested action or
resource pulse across three matched arms. Tests include a native grid
coupled to a Python sandpile and suppression of invalid comparisons.
[Replication](replication.md) adds repeated interventions and paired
randomization inference for one predeclared endpoint. Independent founder
sampling and population-level generalization still require study-specific
evidence.

[Factorial studies](factorial.md) test two scheduled factors and a fixed
baseline split on separate discovery and confirmation founders. The
example exercises recovery and multiplicity handling. Larger designs,
external holdout custody and population validation remain open.

[Prospective power planning](power.md) sizes paired and factorial designs
within existing founder pools and declared resource limits. [Pilot calibration](calibration.md) now resamples observed founder contrasts
and scores predictions against disjoint held-out studies. The open-water
fixture exposes an overconfident prediction. [Robust planning](robust.md)
withholds that design under explicit stress and completion checks. [Sequential pilots](sequential.md)
now screen remaining budgets before launching another batch. [Adaptive allocation](allocation.md)
ranks alternative batches by expected reduction in estimation error after cost.
[Portfolio planning](portfolio.md) extends this to competing questions.
[CPU provenance replay](provenance.md) implements part of M08 with bounded dependency slices and matched birth identities. [Life attribution](attribution.md) tests binary edits within one trajectory. [Object attribution](object-attribution.md) measures E10 pattern presence, unique overlap tracks and structural recovery.
[Organization assays](organization.md) compare damage recovery across
initial contexts in periodic Life. [Active regulation](regulation.md) tests an explicit store controller in E08. See [coverage limits](causal-readiness.md). Independent population sampling
and validation across multiple studies remain open.

## Recommended order of work

1. Repair treatment matching and preflight. Use the [five observations](#findings-that-affect-existing-users)
   below as regressions and keep the stock E04 result unchanged.
2. In parallel, secure one Linux NVIDIA and one Linux AMD host, run the
   native suites and exchange fresh bundles. Start the operation catalog
   with the three reference worlds. Keep new operations experimental until
   their target rows pass.
3. Prove reuse before expanding the desktop. Submit one ordinary Life and
   one external study through the same project interface. Disconnect the
   client, interrupt a worker, reconnect, reconstruct both reports and
   fork only the capable engine. Verify one selected result per logical
   trial and explain any missing evidence without a custom script.
4. Integrate the later experiments in dependency order.
   Run long qualification on a frozen candidate after short gates pass.
   A meaningful completion percentage needs a stable operation inventory
   and agreed costs for the missing subsystems.

## Findings that affect existing users

The [observations](../benchmarks/receipts/audit-c890e63.json) come from
disposable CPU campaigns based on [Life](../examples/life.yaml). The stock
study correctly yields 5 and 4 live cells. Counts diverge at tick 25 and
the first differing recorded grids are at 28. That result stands.

| Priority | Reproduced behavior | Required regression before closing |
|---|---|---|
| P0 · wrong contrast | Change only `analysis.compare` to `[torus, torus]`. The run succeeds and still reports differences at 25 and 28. [Validation](../core/recipe/compile.cpp) checks membership. [Summarization](../engines/lattice/life.cpp) compares the two selected traces by position. | Reject duplicate or unsupported contrasts before launch. Resolve by treatment ID and seed. Reverse treatment order, add an unrelated arm and test an incomplete pair. Publish the actual IDs, seed and missingness. |
| P0 · missing contrast | Change seeds to [17, 18]. All four jobs complete, yielding 5, 5, 4, 4. The comparison disappears because the summary requires exactly two planned jobs. | Emit two paired rows or reject this design at planning. Never count these deterministic repeats as independent evidence. |
| P1 · output contract | The starter requests Markdown, Parquet and CSV. Only JSON and Markdown appear. The [report](../io/reports/summary.cpp) discloses the limitation after execution. | Implement and round-trip the named formats or reject unsupported requests before work. Preserve the original recipe and document migration. |
| P1 · retention | Set `keep: [latest]` and observe grids every eight ticks. Files at 12 and 36 survive despite being checkpoint-only. All five checkpoints remain. | Estimate retained bytes. Honor retention with dependency pins and a verified last-good predecessor, or explicitly reject the policy. Protect forks and specimens under pressure. |
| P1 · preflight | Copy the CLI without its CPU Life worker. Dry-run planning exits 0 and launch exits 2. [Placement](../core/placement.cpp) returns the CPU path before checking executability. | Fail planning with a named missing operation and worker. Exercise incomplete packages for every engine and backend. |

Until repaired, use the original two-treatment, one-seed layout for automatic
Life comparisons. Inspect individual run IDs and trajectories for other
designs. Budget for every scheduled checkpoint. These findings concern the
analysis and planning paths, independent of the underlying Life update test.

## Release experiments (§19)

**Fixture** means the stated small case has executable evidence within the
scope shown. **Partial** means a material part of the demonstration is
missing. Neither designation certifies a whole milestone.

| Gate | Evidence at review | Boundary or missing demonstration |
|---|---|---|
| [E01](../tests/contract/check.py) | Fixture. 1, 4, 9 selected from four attempts. Seed 2 kill, retry, interrupted coordinator and catalog rebuild exercised. | Local serial batch. Preserve this as the external compatibility baseline. |
| [E02](../protocols/e02.md) | Partial. 12/48 passed, 0 failed, 36 unstarted. L1 and H1 exact. F1 bounded. | All ordered pairs touching CUDA or ROCm. Rebuild one consistent candidate matrix. |
| [E03](../tests/contract/e03.py) | Fixture. Cap 20 stops at 16 edges, child cap 40 reaches 32. Kills either side of publication recover batches 4 and 5. | CPU writer injection. Extend durable publication to other state types and test power and storage failures separately. |
| [E04](viewer.md) | Fixture. Headless and attached CPU reader match all 49 counts and 13 frames per arm. Invalid override rejected. | HTML generation tested without browser input. The automatic comparison defect above lies outside this fixture. |
| [E05](../tests/contract/e05.py) | Fixture. CPU and Metal control, sham, intervention, corner edit and detached replay. | One cell at a saved Life boundary. Viewer exports a plan, CLI launches it. No complete no-code path. |
| [E06](../protocols/measurements-v1.md) | Fixture. Seven histograms and 32 controls, missingness, abstention and untouched input files. | CPU analysis of CPU and Metal recordings. Independently qualify detectors and test online isolation. |
| [E07](../protocols/discovery-e07.md) | Fixture. 192 discovery, 80 fresh-seed parents and 160 children. Restart after pick 12 matches policy and archive. | Both policies saw 40/40 surviving parents. Two versus one retained discoveries cannot establish superiority. Control suffixes and restart are repeated evidence. |
| [E08](../tests/contract/e08.py) | Fixture. 1.5 units each under both orders and widths 1, 2, 4. Six arms, 144 exchanges, 1,536 unique transfers and tick-12 replay through 24. | Exact CPU fixture. No full recovery observed. General typed coupling, moving particles and device replay remain open. |
| [E09](neural-e09.md) | Fixture. Five arms × eight founders, 40 exact continuations, frozen scoring on distinct full cues. | Shared signal patterns and shared test examples limit independence. One founder exceeds the aggregate B advantage. No general learning claim. |
| [E10](specimens-e10.md) | Fixture. Competing tracks, twin gliders, beacon split/rejoin, four detached restorations and ten field transplants including failed isolation. | Forecast and detector change together. Overlapping control regions limit interpretation. Arbitrary campaign import and Atlas missing. |
| [E11](../protocols/distributed-e11.md) | Partial. CPU 2/2 and Apple 4/4 are separate queues. Mixed 2/6, with late and duplicate delivery recorded. | Four Linux GPU jobs unstarted. SSH loopback and additional names on one host do not establish heterogeneous operation. |
| [E12](sdk.md) | Partial. Out-of-tree C engine and observer, ABI rejection, two rules on CPU and Metal, one historical CPU Life migration. | Locally authored templates use a dedicated SDK path. Exercise independent fourth-engine campaign integration, previous supported SDK, both Linux GPUs and broader migrations. |
| [E13](release.md) | Partial. Relocated archives, file-size faults, rebuilt reports and historical inspection. Archived one-minute CPU and Metal pilots plus 1,392 CPU-only and 522 CPU/Metal mixed campaigns. | No fresh-OS installer result, actual volume exhaustion, 24-hour family runs or 72-hour mixed campaign. CTest uses short smoke durations. |

Evidence is scattered across tests, protocols and [receipts](../benchmarks/receipts/).
Only E01 and E13 have numbered [acceptance directories](../examples/acceptance/).
Index recipes, fixtures, budgets, assertions, JSON and Markdown per gate,
preferably by linking canonical files. Preserve failures and unstarted rows.

## Hardware and operation coverage (§§6–7, 17–18)

The audited [CPU jobs](https://github.com/kalewicker/Biosphere/actions/runs/50694167065)
passed on hosted macOS and Ubuntu, including the live Minimal Universe
regression. The [Linux accelerator jobs](https://github.com/kalewicker/Biosphere/actions/runs/50694167068)
compiled SM 80 and gfx90a with testing disabled. No supported release matrix
can be inferred from those builds.

| Track | Available evidence | Work to qualify |
|---|---|---|
| CPU | macOS arm64 and Linux CI, scalar reference workers | Threaded production path, scheduling-order checks, Windows x64 and installed runtime tests on all three OS families |
| Metal | M1 Pro, macOS 15.8.3. Real probe and ten hardware tests | Second Apple GPU family, bundled shaders, profiling, pressure and endurance |
| CUDA | Linux compile only | NVIDIA Linux first. Include a consumer GPU, multiple architectures across the pool and Windows CUDA |
| ROCm | Native HIP Linux compile only | AMD Linux first. Cover a supported Radeon and an Instinct-class device, including subgroup-width tests |
| Windows HIP | No build path | Independently inventory supported device, compiler and runtime, implement portable alternatives and run the complete suite |
| Mixed | E11 partial queue | Apple coordinator plus actual Linux workers. Separately test NVIDIA and AMD runtimes on one Linux host with physical-device deduplication |

For each candidate record OS build, CPU and device architecture, model and
physical ID, driver, SDK, compiler and flags, package and worker digests,
operations, numeric mode, date, outcome and limitations. Keep unavailable,
unsupported, untested and failed distinct. The [build presets](../CMakePresets.json)
select one provider and [CMake](../CMakeLists.txt) presently requires POSIX.

**E02 accounting.** Three worlds × four sources × four destinations.
The four CPU/Metal pairs pass. Adding NVIDIA to that pool would permit five
more pairs (15 cases), then AMD seven (21 cases), including both Linux
directions. Local CPU+GPU tests on each host alone cannot fill the matrix.
Use one source bundle per backend, transfer data between hosts, verify every
destination and run `matrix --require-complete`. The fresh matrix matched
every archived case record, but all six local worker hashes changed.
[Assembly](../benchmarks/e02.py) rejects inconsistent workers. Re-export
from pinned binaries for a candidate and keep historical receipts separate.
F1 diverged between CPU and Metal from step 2 within tolerance. The full
FP64 comparisons cover steps 1 and 16, not an arbitrary future horizon.

**E11 accounting.** Preserve the partial queue. Two Metal treatments were
accepted across three attempts and 144 reported steps. Run both treatments
on each enrolled Linux device. Verify six distinct accepted trials,
replacement generation, late receipt, one duplicate without double charge,
all attempt costs, empty unreconciled list and mixed evidence. Repeat on a
frozen candidate if binaries differ. E13's serial mixed loop cannot fill E11.

### Missing common operations

There is no authoritative `compute/operations/catalog.json`. The per-engine
[interfaces](../compute/api/) and [native builds](../cmake/Probe.cmake) are a
starting point. Require per-operation inputs, shape limits, aliasing, memory,
precision, replay class, oracle, device trace and negative test on all four
targets. Generate coverage from that inventory and fail on missing mandatory
entries. A stable operation denominator is currently unknown.

| Bundle | Implemented subset | Remaining critical work |
|---|---|---|
| K0 | 257-word probe, Life count, engine-specific buffers | Shared fills, copies, bounds, reductions, random vectors, error and synchronization primitives |
| K1 | Life L1/L2, F1/F2 field stencils | Resident multi-step scheduling, preview tiles, histograms, transfer and staging accounting |
| K2 | [Directed view](../engines/graph/view.hpp), explicit triple projection, greedy conflict parity | Scan, stable grouping, compaction, segmented operations and tiled joins. [Dispatch](../compute/common/hypergraph_dispatch.hpp) reads quadratic marks back each round. |
| K3 | Birth/survival tables, Life patch and offline bins | Bounded interpreter, masks, patch and changed-site kernels, device measurements and rule ancestry |
| K4 | CPU coupling and neural fixtures | Particle, agent, reaction, VM, learning, sparse communication and evolution operations |
| K5 | CPU tracking and descriptors | Recursive frontiers, symbolic matching, motif, trace and descriptor kernels |
| K6 | No mesh pack | Adjacency, projection, large-index tests and full catalog review |

Today strict native recipes exercise selected workers and reject missing GPU
workers. Add operation-level strict execution with designated CPU kernels
disabled, input perturbations, missing-kernel and lost-device tests. Implement
explicitly allowed alternatives for prefer, calibrated auto placement and
costed hybrid plans. Reserve host and device pools including concurrent
scratch, staging, retained frames, previews and recovery headroom.

## Implementation roadmap by dependency (§§2–5, 8–16, 20–21)

These are proposed work packages and exit tests. Run hardware acquisition
alongside software repairs. Keep the existing fixture results as regression
baselines. Each row builds on the earlier runtime, even where a later
experiment already passes locally.

| Milestone | Reuse | Work and exit demonstration |
|---|---|---|
| M00 | Presets, pinned source dependencies, CI, [probes](devices.md) | Establish the Linux GPU hosts now. Reproduce all three native probes with padded sentinel checks and machine inventories. |
| M01 | [Compiler](../core/recipe/compile.cpp), external adapter, IDs, E01 | Three-seed demonstration works. Fix the comparison and output contracts above. Add resolved assets, plugin digests, sweep expansion, previewed overrides, work estimates and isolated smoke IDs. |
| M02 | [Life](../protocols/life-v1.md), [field](../protocols/gray-scott-v1.md), [hypergraph](../protocols/hypergraph-v1.md) and graph view | Publish common RNG, clock and replay contracts. Verify raw words across targets, disjoint observer and search streams, paired fork correspondence, interrupted restore and worker-order invariance. |
| M03 | Native builds and E02 harness | Close K0–K2, memory admission, profiling and four-target reference parity. Require 48/48 in one candidate matrix. |
| M04 · v0.1 | [Campaign loop](../io/catalog/campaign.cpp), E01–E04, viewer and archives | Deliver reusable queue, project catalog, bounded writer and recovery below. Run the installed headless workflow including failure, restart and attached viewing across the initial matrix. |
| M05 · v0.2 | Fork journals, viewer plan export and E05 | Add service, common CLI/Python commands and Studio. A user must inspect, branch, edit, compare and save without invoking the CLI. Reattach after closing Studio. |
| M06 · v0.3 | Offline measures and the [E07 archive](../discovery/archive.py) | Expose queryable instruments, search and validation cohorts through the common runner. Reproduce policy receipts after interruption, including blocked descendants and all exclusions. |
| M07 · v0.4 | E08 and E09 controls | Add typed multi-clock composition, remaining physical, computational and evolutionary packs and K4 coverage. Replay ledger and held-out learning controls on qualified targets. |
| M08 · v0.5 | Specimen cards, [CPU traces](provenance.md) and [lease queue](../distributed/queue.py) | Complete Museum, Atlas, causal tools, recursive and symbolic packs, K5 and real E11. Reopen an arbitrary recorded specimen, reproduce its context comparison and submit a randomized follow-up. |
| M09 · v1.0 | C ABI, historical export and release harness | Add mesh, K6, Windows, full operation inventory, E12/E13, clean installations and promotion evidence below. |

### Shared infrastructure before more model-specific runners

1. **Project and scheduling.** [The CLI](../apps/cli/main.cpp) dispatches
   directly. The study compiler recognizes external batch, Life, Gray–Scott
   and ordered hypergraph. E07–E11 have separate execution paths. Introduce
   one project lease and local service with bounded messages and leased bulk
   data. Give CLI, Python, Studio and scoped automation the same validate,
   estimate, submit, status, pause, resume, cancel, retry and inspect methods.
   Test priorities, quotas, disconnect and idempotent command IDs. Use
   campaign + run + attempt identity across projects. Preserve original locks.
2. **Replay and storage.** [SQLite](../io/catalog/catalog.cpp) rebuilds
   runs, attempts, branches and checkpoint rows within a campaign. Add
   project-wide campaigns, non-overlapping segments, commands, selections,
   metrics, specimens and report manifests. Generalize the [hypergraph
   writer](../io/checkpoint/publication.cpp) to coherent manifest-last commits
   with verified fallback, dependency pins, event/RNG state, controller and
   observer high-water marks. Test interrupted publication at each phase,
   backpressure, explicit sample gaps, budget warnings and recovery on an
   isolated full volume. A per-file limit exercises a different failure.
3. **Extensions.** The [ABI](../sdk/include/biosphere.h) supplies host
   services, leased views and optional restore for a fixed 16×16 domain.
   Integrate capability discovery into normal planning, including an engine
   without entities. Support typed initializers, rules, couplers, sensors,
   actuators, detectors, interventions, controllers, archives, views, exports
   and providers. Demonstrate a fourth engine through ordinary queue,
   checkpoint, failure and report paths with zero core edits. Keep external
   level 1 usable. Negotiate levels 2–6 for progress, checkpoints, views,
   commands and ports without inferring features from logs.
4. **Research workflow.** Add a reusable task graph, paired seed blocks,
   scheduled and conditional interventions and nulls. Separate observe,
   recommend and budgeted act. Generalize beyond one promotion policy to
   random/grid, stratified, novelty, quality-diversity and adaptive proposals.
   Version cost, units, windows, missingness, bias and validity per metric.
   Extend structure, information, dynamics, ecology, learning, resource,
   causal and retention measures. Preserve distinct dependency, prediction
   and intervention evidence. Report independent units, effect uncertainty,
   censoring, unresolved costs, counterexamples and links to exact intervals.
   Demand prespecified margins before claiming distributional equivalence.
5. **Studio and preservation.** The [viewer](viewer.md) has a 2,000,000-byte
   source limit and refreshes previews once a second. A single two-channel
   1024² FP32 state needs 8 MiB before its header. Build a tiled, lossy
   preview path separate from required observations. Test the M1 Pro 30 fps
   target and p95 input below 100 ms under load. Cover Home, Builder,
   Laboratory, Experiments, Analysis and Timeline with schema-based controls,
   labelled frame provenance, navigation and reconnect. Museum needs
   searchable cards, dependency resolution and compatible restore. Atlas
   needs versioned descriptors, missingness, exact neighbors, reproducible
   projections, filtering, source links and controlled resubmission.

### Model packs and migration

Each §14 family needs a starter, oracle, serialization, inspector, budget
estimate, null, deliberate failure and four-target operation evidence.
The following groups account for all twelve families and the higher-level packs.

| Families | Current boundary | Next falsifiable fixture |
|---|---|---|
| Lattice, continuous field | Dense Life and periodic Gray–Scott | Portable edited rule and tiled field at benchmark sizes, with exact or bounded restore |
| Graph, hypergraph | Arity-two view and ordered triples | Typed payload permutation invariance, skewed joins and capped recovery |
| Particle, agent, artificial chemistry | E08 fixed ports, two radii and processing ledger | Moving neighbors versus all-pairs, synchronous reorder, independent reaction graph and zero-stock refusal |
| Neural and learning | CPU delayed cues, pruning, frozen tests | Native sparse recurrent update with explicit resets, inheritance and matched workload controls |
| Virtual machine and evolution | No general VM, genomes or ancestry pack | Quota, invalid instruction, reproduction trace, mutation-off identity, sampled rates, two-parent and sterile lineage tests |
| Recursive and symbolic | No general cyclic arena or term engine | Self-membership and shared-child restore, bounded traversal, normal form and repeated subterms |
| Mesh | No triangle solver | Translation invariance, degenerate face rejection and bounded projection |

The [Minimal Universe adapter](../examples/acceptance/BS008/README.md)
preserves one full feedback trace. The SDK migrates one specific CPU Life
study. The histogram, ledger, control and learning fixtures provide reusable
tests, without establishing historical equivalence for other projects.
For §16, inventory baseline availability for each proposed integration.
Prioritize a real evaluator import, a recursive growth/restart export and
a paired historical learning assay. Track complexity comparisons, field and
tissue visualizations, transport, thermodynamic accounting, bottlenecks,
morphogenesis and relational update-order tests separately. Keep originals,
compare matched outputs and costs and label missing baselines. The plan
does not require porting every legacy simulator to declare v1.0.

## Qualification work still to budget (§§17–19)

- **Conformance and cadence.** Add per-change RNG and contract checks,
  affected-device runs, nightly randomized differential, threaded and
  cross-device restore tests, weekly growth, migration, device pressure and
  disconnect runs. Test instrumentation on/off and dropped previews at
  fixed work. Store failure receipts and surface skipped devices.
- **Benchmarks.** No complete B01–B08 suite was found. B01 Life needs
  127×131 through 4096² and B02 field 512² through 4096². [Field
  preflight](../engines/field/field.cpp) caps grids at 1024². B03 needs
  10k–1M edges against a [worker](../engines/hypergraph/hypergraph.cpp)
  capped at 128 initial edges and 4,096 capacity. Redesign joins and memory
  forecasts before raising limits. Add B04 recursive growth, B05 1,000
  external versus native trials, B06 checkpoint cadence, B07 coupled viewer
  overhead and B08 sparse neural/VM imbalance. Record cold start, warm-up,
  five or more synchronized repetitions, raw times, median, spread, errors,
  bytes, hardware, power and toolchain. Investigate repeatable regressions
  over 10% and measure the under-5% median runtime overhead target.
  Later [SYS27 evidence](release.md#campaign-overhead) covers B01–B08
  and a separate paired comparison. All four bounded campaign overhead
  medians exceeded the target. Longer workloads remain outstanding.
- **Product trials.** Time a fresh two-arm study under 15 minutes, a new
  count observer under 30 minutes, a four-target rule under one hour and
  an unfamiliar external adapter within one working day. Verify failure
  classification and report recreation without manual joins. No timed human
  acceptance evidence was found.
- **Distribution.** Unsigned TGZ packages still require host libraries.
  Supply a macOS application and CLI, Linux headless and desktop packages
  and Windows installer with selectable workers. Include manifests,
  diagnostics, self-tests, dependency inventory and license review, signing,
  locked offline builds, update, removal and rollback tests. Exercise
  corrupt provider isolation and previous SDK, recipe, state, observer and
  remote protocol compatibility on clean hosts.

### Promotion decision against all seven checks

| Check | State and closure evidence |
|---|---|
| Stable operations | Blocked. Generate coverage, complete physical matrix and endurance receipts with the candidate package. |
| Strict failures | Partial. Require missing-operation diagnostics, complete CPU preflight and tested loss, memory and synchronization failures. |
| Scientific evidence | Partial. Resolve the contrast defects, exports, missingness, precision, selection, failed attempts and resource stops across packs. |
| Historical access | Partial. Expand E12 beyond BS-009. Verify all linked artifacts after relocation and migration with obsolete plugins removed. |
| Human tutorials | Open. Run installed first-use and external-adapter walkthroughs. Verify every shipped command, including troubleshooting, worker operation, recovery and export. |
| Release notes | Open. Publish exact configurations, regression decisions, exclusions and deferred work for the candidate. |
| Local operation | Demonstrated for the current CLI subset. Repeat the full installed workflow offline without an account, cloud service or model. |

Keep multi-host partitioning of one world, speculative rollback, collaboration,
a public registry and unrestricted new engine types outside the v1.0 critical
path (§1.3). Optional libraries and bridges need their own adoption evidence.

## Reproduce this audit

The CPU release and macOS Metal trees were rebuilt on the M1 Pro. All 22 CPU
release tests and 10 hardware-labelled tests passed. The Appendix A generator
matched [reference.py](../tests/fixtures/reference.py) after trimming outer
whitespace. The lint test compared its output with the frozen oracle. The
one-minute values above come from prior pilot receipts. This review did
not run day-scale campaigns or test another GPU family.

```sh
cmake --preset cpu-release
cmake --build --preset cpu-release
ctest --preset cpu-release --no-tests=error --output-on-failure
python3 benchmarks/audit.py build/cpu-release/biosphere
cmake --preset macos-metal
cmake --build --preset macos-metal
ctest --preset macos-metal -L hardware --no-tests=error -V
```

For the [full snapshot](../benchmarks/receipts/audit-c890e63.json), append
`--exchange DIRECTORY` to the Python command using the fresh directory printed
after `E02 artifacts` by the hardware test. The [probe](../benchmarks/audit.py)
reassembles exchange evidence, reads the published mixed queue snapshot and
exercises disposable studies. Exit zero means collection completed. Review
the observations themselves. Preserve this dated baseline when fixes land.
