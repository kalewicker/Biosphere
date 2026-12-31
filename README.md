# Biosphere

Biosphere is a local artificial life experiment runner in early development. Its first working study launches an external simulator for three seeds, survives a worker crash, and keeps the failed attempt alongside the accepted results. You can rebuild the report without the simulator or the original SQLite index.

Already installed? Follow the [four first runs](docs/walkthroughs.md) to queue a study, connect an external program, recover a campaign and build a count observer. The same guide ships at `share/biosphere/walkthroughs.md`.

The [supplemental product backlog](docs/supplemental.md) maps 127 capabilities to current evidence and gaps. Start with the [offline project commands](docs/project.md#offline-project-lifecycle) and [recipe and recovery examples](docs/recipes.md). The S-series experiments are paused after S05.

Try the [guided Life tutorial](docs/gallery.md#guided-tutorial) to compare two boundaries, edit a checkpoint and restore a glider.

Open [Studio Home](docs/studio.md) with `biosphere studio` to browse the seven [starter projects](docs/gallery.md) or reconnect to a running project. Open [Visual Life](docs/studio.md#visual-life) to paint, follow and bookmark a moving pattern without recording scientific measurements. Use [Museum](docs/studio.md#museum) to preserve it and compare a restored copy with its source.

Use the [research notebook](docs/studio.md#research-notebook) to save an observation, chart and exact sample range with a Markdown note. Reopen the evidence from Studio Home after a rerun.

Choose **Build an experiment** to [edit a recipe](docs/studio.md#experiment-builder) and review its dry run. Select **Laboratory** to inspect a Life grid, Gray–Scott field or ordered hypergraph. Choose [Start interactive](docs/studio.md#interactive-workers) to step through a native run. Use the [Life timeline and region editor](docs/studio.md#life-regions-and-timeline) to replay gaps or fork a saved checkpoint. [Compare branches](docs/studio.md#compare-life-branches) to inspect exact site differences and undo edits in a private draft. Use the [experiment queue](docs/studio.md#experiment-queue) to pause, retry or cancel selected work. [Analysis](docs/studio.md#linked-analysis) links a chart interval to raw samples and saved worlds. The desktop client uses optional Qt 6 bindings.

Plan a [bounded parameter search](docs/project.md#bounded-campaign-designs) with `biosphere project plan examples/design.json`.

Use [`biosphere observe`](docs/instruments.md) to inspect native observation windows and worker costs. Add `--replay` to check the saved Parquet series against committed evidence.

Run the [bounded virtual machine and sparse neural examples](docs/substrates.md) with `biosphere substrate`. Both can resume from a saved result.

See the [consolidated gates and causal baseline](docs/baseline.md) for the current M00–M09 and E01–E13 assessment, reproducible state hashes and sham comparisons.

[H2 birth identities and paired draws](protocols/rng-v2.md) persist growing-edge identities across restores and compare priority draws after suppressing one birth. [CPU random domains](protocols/rng-v1.md) keep these draws stable across worker counts and observer sample sizes. [Environment snapshots](docs/state-snapshots.md) restore pending events, parameter edits and live counters together.

The [v1.0 readiness audit](docs/v1-audit.md) maps the release gates, correctness fixes, hardware evidence and remaining implementation work. See [storage limits and recovery](docs/storage.md) for disk planning, writer statistics and full-volume tests.

[Durable CPU event recordings](docs/event-recording.md) show which ordered rewrites competed for an edge and test what changes when a winning rewrite is suppressed.

[Complexity measurements](docs/complexity.md) separate long dependency chains from constructive reuse and persistent novelty. The two-precursor Life example includes removal controls.

[Planted assembler calibration](docs/assembler.md) checks the measurements against hidden histories in 72 deterministic trials. Run `biosphere project assembler` to reproduce the panel.

[Automated plateau diagnosis](docs/autopsy.md) tests candidate causes with paired interventions and fresh confirmation parents. Run `biosphere project autopsy` for the five planted cases.

[Substrate combination search](docs/combination.md) compares typed connections with solo and shuffled controls. Run `biosphere project combination` to screen and confirm the split assembler.

[Spatial minimal chemistry](docs/chemistry.md) tracks conserved atoms, local heat and reversible assembly. Run `biosphere project chemistry` for paired local and shuffled worlds.

[S01 scaling and saturation](docs/scaling-s01.md) reports 192 paired chemistry trajectories, with the registered decisions and a replayable receipt.

[S02 energy transport and encounters](docs/transport-s02.md) traces level-three assembly in the unmodified chemistry and tests four interventions across 256 trajectories.

[S03 compartments and persistence](docs/compartments-s03.md) tests boundary permeability across 336 trajectories and traces where level-three precursors were born and joined.

[S04 selective exchange](docs/exchange-s04.md) separates whole-chain movement from boundary reactions and traces why level-three types never overlapped in 288 worlds.

[S05 parallel production](docs/coexistence-s05.md) reports 192 trajectories and traces the first observed overlap of distinct level-three types to one chamber.

## Build and run

Use macOS or Linux with a C++20 compiler, CMake 3.25+, Ninja, SQLite 3.38+ with JSON support, and OpenSSL development files. Python 3.10+ enables campaign projects and the integration and lint tests. The CPU build has no GUI or GPU SDK dependency.

For a fresh build, full test run and verified installation, run `python3 scripts/clean.py` from a Git checkout. It installs under `dist/cpu-release`. Use `python3 scripts/clean.py --verify` to check the installed files and replay the controls. The [clean build guide](docs/clean.md) covers prerequisites, local dependency archives and the reproducibility receipt.

The first configure downloads hash-pinned yaml-cpp 0.8.0 and nlohmann/json 3.12.0. For offline builds with both packages installed, add `-DBIOSPHERE_SYSTEM_DEPS=ON` to the configure command. If Ninja is missing, a local option is `uv pip install --target build/tools ninja` followed by `export PATH="$PWD/build/tools/bin:$PATH"`.

```sh
cmake --preset cpu-dev
cmake --build --preset cpu-dev
ctest --preset cpu-dev --output-on-failure
export PATH="$PWD/build/cpu-dev:$PATH"
biosphere version
biosphere run examples/acceptance/E01/study.yaml campaigns/e01 --engine "$PWD/build/cpu-dev/seed-square"
cat campaigns/e01/reports/summary.md
```

Use the [Python client](docs/python-client.md) to plan, run and inspect recipes or compare attempt journals. To schedule several studies together, use the [campaign project runtime](docs/project.md).
The [Level 2 external adapter](docs/external-progress.md) streams time-stamped previews from an example random walk. [Levels 3–5](docs/external-state.md) support pause, checkpoint restoration, inspection and checked edits. [Level 6](docs/external-ports.md) connects external processes to typed environment ports.

The [mixed example](examples/project.json) includes the external worker, all three native engines, a Life intervention and measurements.

```sh
biosphere project submit campaigns/lab examples/project.json
biosphere project run campaigns/lab
cat campaigns/lab/reports/summary.md
```

Use the [offline guide](docs/offline.md) to transfer a study with pinned artifacts, read historical reports without plugins, or install and remove an offline kit.

See [indexed evidence](docs/evidence.md) for range queries and missing observations. Use a fresh directory for every standalone campaign. [E01](examples/acceptance/E01/) should show three completed runs and four attempts. Look for signal 9 on seed 2 and one selected result per seed. Generated campaigns stay out of Git.

```sh
biosphere report campaigns/e01
biosphere reindex campaigns/e01
biosphere query campaigns/e01 0 0 --series square
biosphere resume campaigns/e01 --engine "$PWD/build/cpu-dev/seed-square"
```

Both reporting commands rebuild the catalog and reports under an exclusive campaign lease. Resume checks the executable digest and uses the original attempt budget. Completed runs stay closed. Exit status 0 means success, 1 means the campaign has failed or pending runs, and 2 indicates a command, validation or evidence error.

## Reproduce an existing simulator result

[BS-008](examples/acceptance/BS008/) runs an unmodified Minimal Universe graph kernel through a Python adapter. It checks the whole rewrite history against an archived trial and links the simulator's raw JSON from the campaign report.

## Run and restore a Life experiment

```sh
biosphere validate examples/life.yaml
biosphere plan examples/life.yaml --dry-run
biosphere run examples/life.yaml campaigns/life
biosphere restore campaigns/life 12 campaigns/life-from-12
cat campaigns/life-from-12/reports/summary.md
```

The [Life recipe](examples/life.yaml) expands to two jobs with seed 17. Each seed gets a paired comparison by treatment ID in the Markdown and JSON reports. This example also writes `reports/summary.csv` and `reports/summary.parquet` with one row per planned run. The [Life guide](protocols/life-v1.md) covers retention and pinning. Resolve each job's `model_sha256` in the lock's `models` object to see its effective boundary. The CPU worker advances 48 synchronous ticks. Restore starts separate workers from the tick-12 checkpoints and records 36 more updates. See the [snapshot format and limits](protocols/life-v1.md). The independent [reference data](tests/fixtures/expected.json) cover Life, a field and a rewrite example. [Native Life workers](docs/devices.md) support strict backend selection. Metal has passed the development fixture on an M1 Pro. NVIDIA and AMD execution still need hardware checks.

## View a recording

```sh
python3 apps/viewer/view.py campaigns/life build/life.html
```

Open `build/life.html` in a browser to compare the two gliders and jump to their first recorded grid difference. The [viewer guide](docs/viewer.md) covers attaching before launch with `--follow`, field heatmaps and sampled hypergraphs.

## Fork a Life checkpoint

```sh
biosphere fork campaigns/life examples/life-fork.json campaigns/branches
python3 apps/viewer/view.py campaigns/branches build/comparison.html
biosphere replay campaigns/branches campaigns/replay
```

Compare an unchanged glider, a sham write and a single-cell removal from the same tick-12 checkpoint. The [branching guide](protocols/life-fork-v1.md) covers choosing a cell in the viewer, checking the journal and replaying a fork with the original parent offline.

[Trace CPU dependencies](docs/provenance.md) to compare event identities, follow a newborn cell or edge through a restore, and separate changed ancestry from changed values. For example, follow the tick-12 intervention forward in the example above.

```sh
biosphere project trace campaigns/branches --run intervention --parent campaigns/life --export build/edit.json
biosphere project slice build/edit.json 1287 --direction forward
```

[Test which earlier cell values change an outcome](docs/attribution.md) with individual and paired flips. This example targets a cell at tick 13 from the unedited parent. It tests all nine inputs and their 36 pairs against matched sham writes.

```sh
biosphere project trace campaigns/life --run torus --export build/torus.json
biosphere project attribute build/torus.json 1312 --at 12 --pairs --export build/effects.json
```

[Test object persistence](docs/object-attribution.md) by selecting a live member at tick 24 and removing individual members or pairs at tick 12. Compare `--object component` with `--object glider` to see how the detection rule changes the result.

```sh
biosphere project attribute build/torus.json 2449 --at 12 --object component \
    --members-only --pairs --export build/component-effects.json
```

## Test causal organization and recovery

[Compare a block before and after clearing its surroundings](docs/organization.md).
The intact block follows the same path in both environments. Removing one cell reveals a difference in recovery.

```sh
biosphere run examples/organization.yaml campaigns/organization
biosphere project trace campaigns/organization --run torus --export build/block.json
biosphere project organization build/block.json 420 --at 0 --pairs --export build/block-results.json
```

## Test active regulation and recovery

[Compare delayed feedback, command replay and exposure memory](docs/regulation.md)
under repeated withdrawals, sustained pressure and surplus. Open the local HTML report to compare store trajectories and recovery windows.

```sh
biosphere project regulation examples/regulation.json \
    --export build/reg-results.json --html build/reg-report.html
```

## Run a Gray–Scott field

```sh
biosphere run examples/gray-scott.yaml campaigns/field
biosphere restore campaigns/field 4 campaigns/field-from-4
```

The [field example](examples/gray-scott.yaml) evolves two FP32 channels over 16 steps. Inspect the center values, full grids and restore history in the campaign reports. The [field guide](protocols/gray-scott-v1.md) explains parameter ranges, numerical failures, device selection and the short-horizon error test.

## Run competing hypergraph rewrites

```sh
biosphere run examples/hypergraph.yaml campaigns/hypergraph
cat campaigns/hypergraph/reports/summary.md
```

The [ordered triple example](examples/hypergraph.yaml) accepts (10,20) and (40,50) in one batch. The pair (10,30) loses its claim on edge 10. Follow the report links to inspect every decision and checkpoint. The [hypergraph guide](protocols/hypergraph-v1.md) also shows how to recover a growth run from a capacity stop.

The [recursive growth guide](docs/recursive.md) shows how to forecast a generation, preserve cycles and shared children through a capacity stop, and restore into a new directory with a larger budget.

## Recover a native study

Use `biosphere restore CAMPAIGN latest NEW_CAMPAIGN` to start a child from the newest verified checkpoint shared by every run. Life, Gray–Scott and ordered hypergraphs support [manifest recovery](protocols/checkpoint-recovery.md), including after worker interruption. Numeric requests still require the exact step.

## Measure saved worlds

```sh
python3 -m science.measurements evaluate examples/histograms.json build/histograms
python3 -m science.measurements observe campaigns/branches build/branch-observations
python3 -m science.measurements verify build/branch-observations
```

The [standalone analysis SDK](docs/instruments.md#standalone-analysis-sdk) rebuilds reports from recorded censuses without installing Studio or simulation engines.

The [measurement guide](protocols/measurements-v1.md) explains the structural censuses, diversity metrics, survival windows and evidence behind each regime label. Each export contains long-form data and JSON and Markdown reports. The evaluator runs offline and leaves campaign files untouched.

## Select and validate rules

The [E07 design](protocols/discovery-e07.md) fixes the CPU study at 64 Life-like rules, 432 logical trials and 6,016 grid updates. Run these commands from the repository root after the CPU build.

```sh
python3 -m discovery.e07 plan
python3 -m discovery.e07 run campaigns/selection
python3 -m discovery.e07 verify campaigns/selection
```

Use `python3 -m discovery.e07 resume campaigns/selection` after interruption with the same worker binary. The runner checks the committed prefix before continuing. A worker start without a result consumes its attempt. Exit codes 0, 1 and 2 indicate complete trials, incomplete trials and command or evidence errors respectively.

The local `archive.sqlite` stores ordered events including the worker digest, raw frames, fork edits and selection draws. Read `policy.json` for all scores and exclusions and `report.json` for outcomes by rule and policy. Offline verification recomputes the grid updates in Python and checks both exports without launching the worker. The chain detects inconsistent records within a trusted archive. It does not authenticate authorship.

The [selection receipt](benchmarks/receipts/e07-policy.json) and [CPU restart comparison](benchmarks/receipts/e07-cpu-arm64.json) cover this fixed fixture. Each policy had 40 surviving parents out of 40 at tick 24. The diversity group recorded two retained local pattern discoveries across its parents and the random remainder sample recorded one. Both perturbation groups recorded three. Paired deltas sum perturbation minus control across complete pairs. The short horizon, shared seeds and sparse events leave policy superiority unresolved. Reproduce the interruption test with `ctest --preset cpu-dev -R discovery_e07 --output-on-failure`.

## Connect multiple engines

The [environment guide](docs/environments.md) connects CPU SDK engines through typed signals and exact resource transfers. The [installed example](sdk/templates/environment/project.json) runs three local clocks and restores the complete environment at tick 5.

The [open-system guide](docs/open-systems.md) embeds a controller in a reservoir, gates incoming water and tracks withdrawals, spills and conversion across recovery.

[Fork a coupled experiment](docs/environment-forks.md) to compare control, sham and treatment trajectories after a component edit or a change in resource supply.

[Replicate a causal experiment](docs/replication.md) across founder configurations with randomized paired slots, repeated edits and exact inference for one predeclared endpoint.

[Run a 2×2 factorial experiment](docs/factorial.md) to estimate interactions and differences between baseline groups in separate discovery and confirmation cohorts.

[Plan sample sizes and costs](docs/power.md) before launching paired or factorial experiments. Compare power across plausible scenarios and export a qualifying design under host, disk and tick budgets. [Calibrate from pilot evidence](docs/calibration.md) and score a frozen forecast on held-out founders. [Stress-test designs](docs/robust.md) against pilot uncertainty before submission. [Register a sequential pilot](docs/sequential.md) to decide when further batches are warranted. [Compare candidate batches](docs/allocation.md) by expected information gain and cost.

[Copy a research template](docs/research-templates.md) to explore eight rules, compare intact and shuffled checkpoints or evaluate selected rules on held-out seeds.

[Plan a research portfolio](docs/portfolio.md) under one tick and disk budget. Preview the next choice under alternative outcomes and compare adaptive, fixed and greedy policies. See [identity and replay coverage](docs/causal-readiness.md) before interpreting dependency or lineage evidence.

## Project a planar mesh

Open **Studio → Traces → Mesh and volume** to [inspect a scalar slice or
clip a mesh](docs/studio.md#mesh-and-volume). Try the labeled cube and
pinned sheet, or open a saved mesh report.

Run `build/cpu-dev/biosphere project mesh examples/mesh.json` for a rigid
translation control. The [mesh guide](docs/mesh.md) covers a pinned
sheet, grouped stretch constraints, continuation and failed face masks.

## Couple particles to a resource field

The [E08 guide](protocols/coupled-e08.md) describes the proportional transfer ledger, separate clocks, four ablations and empty-background control. Python runs the exact CPU reference with no additional packages.

```sh
python3 -m engines.coupled run campaigns/coupled --width 4
python3 -m engines.coupled verify campaigns/coupled
python3 -m engines.coupled replay tests/fixtures/e08-checkpoints.json --width 2
```

## Compare developmental and fixed networks

The [E09 guide](docs/neural-e09.md) covers delayed cues, growth and pruning, matched learning controls and held-out testing. Run the native CPU worker, restore all 40 models from episode 40 and check the results offline with Python.

```sh
python3 -m engines.neural run campaigns/neural
python3 -m engines.neural replay campaigns/neural/checkpoint.json
python3 -m engines.neural verify campaigns/neural
```

## Track and restore emergent patterns

The [E10 specimen guide](docs/specimens-e10.md) compares connected components with moving templates and tests field isolation at five halo sizes. Open the generated HTML to inspect both interpretations of a frame and compare the intact and extracted field traces.

```sh
python3 -m science.specimens run campaigns/specimens
python3 -m science.specimens verify campaigns/specimens --html campaigns/specimens/inspector.html
python3 -m science.specimens replay tests/fixtures/e10-specimens.json
```

## Coordinate independent workers

The [E11 guide](protocols/distributed-e11.md) covers enrollment, local and SSH workers, lease recovery and usage accounting. Run the CPU disconnect test after building the CPU preset.

```sh
ctest --preset cpu-dev -R distributed_e11_cpu --output-on-failure
```

CPU and Metal recovery passed on the M1 Pro. The [mixed queue receipt](benchmarks/receipts/e11-mixed-partial.json) has two accepted Metal trials and four unstarted Linux GPU trials.

## Build an external plugin or migrate a Life study

The [composable experiment guide](docs/composition.md) shows how to combine observers, initializers, scheduled edits and feedback controllers with SDK engines.

Use [extension discovery](docs/extensions.md) to select installed C engines and observers by capability and run them through the project queue. Use the [project engine SDK](docs/project-engines.md) to add a trusted Python simulation to the campaign queue with checkpoint recovery and offline reports. The [developer SDK guide](docs/sdk.md) covers installation, C engine and observer scaffolds, [checked read leases](docs/sdk.md#checked-read-leases), [static rule tables](docs/sdk.md#static-rule-tables), [portable expressions](docs/sdk.md#portable-expressions) and read-only migration of the BS-009 campaign. Native plugins execute with the host's permissions. Load only trusted code.

```sh
cmake --install build/cpu-dev --prefix "$PWD/build/installed"
build/installed/bin/biosphere sdk normalize sdk/templates/static-table.json
build/installed/bin/biosphere sdk rule sdk/templates/static-table.json cpu
```

## Exchange checkpoints across devices

```sh
ctest --preset cpu-dev -R '^exchange_e02_cpu$' --no-tests=error --output-on-failure
```

The [E02 exchange guide](protocols/e02.md) covers exporting all three reference worlds, verifying imports on another host and assembling the 48-case matrix. The CPU test replays both archived M1 Pro exports using the local CPU workers.

## Package and test a development build

The [E13 release guide](docs/release.md) covers archive installation, recovery under file-size limits, endurance metrics and outstanding qualification gates.

```sh
cmake --preset cpu-release
cmake --build --preset cpu-release --target package
ctest --preset cpu-release -R release_e13 --no-tests=error --output-on-failure
```

## Scope

- [Study and external engine contract](protocols/README.md) covers the current serial, integer-result adapter and its recovery limits.
- [Device inventory](docs/devices.md) records the Metal probe and Life results and open CUDA and AMD hardware checks.
- [Sprint status](docs/status.md) lists tested behavior and the remaining work before simulation and release qualification.

Only run trusted executables and use trusted campaign directories. A child process runs with the user's permissions. Do not put private inputs or credentials in recipes or logs.
