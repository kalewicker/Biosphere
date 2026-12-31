# Starter gallery

For the M07 hybrid campaign, see the [resource demonstration and four ablations](resource-panel.md).

From Studio Home choose **Starter gallery**, pick a question and select
**Create project**. Choose a fresh directory. Under **Project actions**
choose **Run queued tasks**, then **Check starter results** after the
scheduler finishes. Opening a card or creating its private copy leaves
execution queued. Each illustration is a schematic.

The same installed examples work without Qt or network access.

```sh
biosphere gallery list
biosphere gallery create retry campaigns/retry
biosphere project run campaigns/retry
biosphere gallery verify campaigns/retry
```

Read `reports/summary.md` in the project for individual runs and failures.
Verification returns expected and observed values in JSON. Run
`biosphere project reindex campaigns/retry` and verify again to check
reconstruction from the journal. Changing a private recipe leaves the
submitted task intact. Verification requires the original private card,
recipe and matching bundled revision. Submit edits as a new study.

| Slug | Question | Evidence checked |
|---|---|---|
| boundary | Does wrapping the grid affect a glider? | All 49 counts and 13 frames per boundary. Counts first differ at tick 25, saved frames at 28. At 48 the torus has five live cells and the wall has four. |
| pulse | Can we reproduce the early two-channel field? | All 252 scalar values at steps 1 and 16 within the F1 absolute and relative tolerances. |
| degree | What does a loop contribute to B? | Three incoming and two outgoing links, counting each parallel edge separately. |
| competition | Which overlapping rewrites win? | Pairs (10,20) and (40,50) accepted and one match rejected. |
| retry | What survives a worker crash? | Seed 2 fails once. Four attempts yield three results totaling 14. |
| missing | Is a zero exit status enough? | The worker omits seed 2's output. Three attempts leave values 1, missing and 9. |
| capacity | Can growth continue after a limit? | The parent stops at 16 edges. A separate child restores batch 4 with capacity 40 and finishes with 32 edges. |

**Two projects deliberately return exit code 1 from `project run`.** Run
verification separately for `missing` and `capacity`. A passing check means
the expected failure or stop is preserved. The parent keeps its stopped
status even after the child completes. The checks cover the original
submission with a single project attempt per task. The worker retry in
`retry` happens inside that attempt.

## Directed multigraph

The degree card runs a bundled Level 1 CPU adapter and produces a scalar
report. The [graph state](../engines/graph/state.hpp) stores typed links
with payloads and optional weights in compressed rows. Stable vertex and
link identifiers are independent of array positions. Each step folds
incoming messages in source then link ID order, starting at the supplied
identity for every vertex. Insertions and removals affect the next
generation. Removed IDs stay reserved.

[Graph tests](../tests/contract/graph_view.cpp) compare mapped neighborhoods,
multiplicity and degrees under relabeling and reversed storage. Relabeling
can change the order of a noncommutative reduction. The test checks that
order explicitly. See [device graph reductions](devices.md#directed-graph-reduction)
for the standalone CPU and GPU comparison. Studio exposes backend selection
for **Substrate examples → SUB03 Graph**. The gallery adapter remains CPU-only.

## Guided tutorial

Open **Starter gallery → The edge of the world → Guided tutorial** and
choose a new folder. The private W01 project stays queued while you
read the effective recipe. The torus wraps at both edges and the wall
uses fixed zero outside the grid.

1. Choose **Run both arms**. At tick 4 inspect the five live cells against
   the L1 coordinates. Zoom in and select the same cell again. Coordinates
   are zero-based, with the origin at the upper left.
2. Choose **Link counts**. Move the slider or select a point on the chart.
   The counts separate at tick 25. The grids are recorded every four
   ticks, so the first differing saved pair appears at tick 28.
3. Choose **Select torus at 24**. Click any live cell or use the list.
   **Run three branches** records an unchanged control, a sham that
   writes the live value back, and a branch that clears the selected cell.
   Other queued work stays queued.
4. Compare **Effective edit** and **Four steps later**. Control and sham
   must agree exactly. The edit changes one site at tick 24. Count its
   differences again at tick 28, even if both grids have converged.
5. **Save original glider** takes the original torus at tick 4. Check the
   preview shifted two cells right and one down into an empty torus.
   **Restore and verify** compares all 99 cells after four steps against
   the translated original at tick 8.
6. **Export report** saves standalone HTML with links to the recipe,
   counts, frame digests, fork commands and Museum receipt. Reopen Studio,
   select the project and choose **Project actions → Guided tutorial**.
   The links reopen verified evidence without dispatching jobs. The
   project and the same private Studio library are both needed for live
   inspection. The exported report can be read separately.

## Substrate examples

In Studio Home, choose **Substrate examples**, select a family and review
its input hashes and expected observations. **Run CPU example** starts a
fresh temporary run. The result shows the measured values alongside the
expectations. The runner removes the working files when the run ends.

```sh
biosphere project families
biosphere project families --run SUB03
biosphere project families --run all
```

The default build runs all twelve checks. An intentional recipe change
requires review of both the SHA-256 entry in `examples/family-locks.json`
and the expected observations in `runtime/families.py`. The installation
test moves the prefix and checks that a changed graph still fails after
its checksum is updated. Run the interactive checks with PySide6 installed.

```sh
QT_QPA_PLATFORM=offscreen python3 -I -B tests/contract/families.py build/cpu-dev/biosphere --qt
```

| Family | What the CPU check measures |
|---|---|
| SUB01 Lattice | Final populations after 48 updates across two boundaries |
| SUB02 Field | Final Gray–Scott center concentrations rounded to six decimals |
| SUB03 Graph | Incoming degrees with parallel links and a self-loop |
| SUB04 Hypergraph | Accepted rewrites among competing candidates |
| SUB05 Particle | Frame count and pairs in the last update |
| SUB06 Agent | Transfers and births under synchronous activation |
| SUB07 Abstract chemistry | Requested and accepted joins |
| SUB08 Virtual machine | Quota pause and copied child tape after restoration |
| SUB09 Neural | Two steps of signed activity |
| SUB10 Recursive | Expected node-cap stop and finite unfolding counts |
| SUB11 Mesh | Completed ticks and triangle area |
| SUB12 Symbolic | Normal form, reductions and work |

For custom graphs, run `biosphere substrate examples/graph.json` in the
source tree. Each link is a triple of unsigned link, source and target IDs.
The CPU reduction accepts up to 4,096 vertices and 65,536 links and emits
incoming and outgoing counts per vertex. These examples check selected
observations. Full replay and accelerator qualification have separate gates.

### Device checks for all twelve families

Select an installed backend in Studio or require it for the whole catalog.
Replace `metal` with `cuda` or `rocm` on the corresponding build. The runner
checks that all selected workers exist before planning. Native plans probe
the device. A missing worker fails the selection without falling back to CPU.

```sh
biosphere project families --plan all --backend metal
biosphere project families --run all --backend metal
python3 -B benchmarks/families.py build/macos-metal --backend metal --write families-metal.json
```

Life, Gray–Scott and ordered hypergraphs use temporary copies of the
hash-checked recipes with the requested backend. Each valid arm also runs
on CPU. The comparison checks the planned worker digest, device, dispatches
and buffer sizes. Life requires identical saved grids and population counts.
Gray–Scott checks every saved concentration against an absolute tolerance
of 2e-6 plus 2e-5 times the absolute CPU value. Hypergraph snapshots and
ordered candidates, winners and rejections must agree. Each backend records
its own conflict rounds. The disconnected control stops at the initial state.

The [M1 Pro Metal receipt](../benchmarks/receipts/families-metal-m1-pro.json)
records two matching passes. All twelve references dispatched device work.
The idle agent control has zero requests and zero dispatches. Device receipts
include native worker hashes, so exact comparison requires the same binaries.
These checks cover the listed operations and logical buffers.
Physical CUDA and HIP comparisons remain open.

### CPU controls and observations

Each launch runs the reference and a null in separate temporary directories.
A third input must exit with code 2, emit the expected diagnostic and leave
no campaign output. Studio shows the example and null in separate tables.
Use **Receipt** for the input digests, endpoints and full row data.

| Family | Null | Invalid input | Logical work bound |
|---|---|---|---|
| Lattice | Stable block | Cell outside grid | Cells × ticks × runs |
| Field | Uniform equilibrium | Zero spatial step | Cells × steps |
| Graph | Remove all links | Absent destination | Link count |
| Hypergraph | Disconnect joins | Duplicate edge ID | Ordered pairs of distinct edges for one batch |
| Particle | Disable wraparound | Zero pair capacity | Unordered body pairs × steps |
| Agent | Idle phase | Duplicate agent | Transfer requests |
| Abstract chemistry | No requests | Stock above capacity | Requested firings |
| Virtual machine | Immediate halt | Non-byte tape value | Instruction budget |
| Neural | Zero activity | Absent target | Edges × steps |
| Recursive | No expansion | Boolean node cap | Unfolding visit quota |
| Mesh | Stationary sheet | Inverted face | Constraints × iterations × steps |
| Symbolic | No equal arguments | Unknown symbol | Matching work quota |

The runner calculates these bounds before executing each valid input and
checks the resulting counts. They describe the pinned examples. A count
may be derived from reported steps and topology. The [process memory benchmark](#process-memory)
records RSS samples and elapsed time separately. The three YAML studies also include the planner's storage projection.

The [arm64 CPU receipt](../benchmarks/receipts/families-cpu-arm64.json)
records two matching Release runs. The build includes Metal support.
Every example here selects CPU. Compare the input hashes, outputs,
diagnostics, work and table digests on another build with the command below.
This is an exact comparison, including floating-point table entries.
Host and build metadata are excluded from the comparison.

```sh
python3 -B benchmarks/families.py build/cpu-dev --compare benchmarks/receipts/families-cpu-arm64.json
```

### CPU family preflight

Plan one family or the full catalog. Both the example and its null are
included. The command checks the input hashes, generates the variants
and invokes the relevant planners without advancing the simulations.

```sh
biosphere project families --plan all
biosphere project families --run all --workspace-bytes 36043 --trace-bytes 78185
```

The limits are optional. The runner checks the entire selection before
launching the first example. Sequential execution uses the largest
single workspace estimate. Trace capacity adds the bounds for all
retained observation arrays. The invalid-input checks must produce no
report and have no observation allocation.

- **Workspace** sums the named logical buffer sizes for an arm, including
  conversion space and family-specific work such as graph sorting, neural
  delay history and particle pair storage. The estimates describe packed
  data for these fixtures. Interpreter memory, object headers, allocator
  capacity, worker RSS and the Studio UI are outside the estimate.
- **Trace** covers each Studio observation array encoded as compact,
  sorted JSON. Each bound includes brackets and one separator byte per
  row. The runner checks the row count, individual row sizes, total
  encoded size and endpoint size before returning the receipt. This
  excludes envelope metadata, CLI indentation and campaign files.
- **Native estimates** retain campaign storage projections, mesh and
  symbolic compact report limits, and recursive node and checkpoint
  forecasts. The runner checks the compact reports and recursive
  forecasts against the returned data.

The [arm64 v2 receipt](../benchmarks/receipts/families-cost-cpu-arm64.json)
records 10,098 bytes of observation arrays across the 24 valid runs,
within 78,185 bytes reserved by the model. The maximum logical workspace
estimate was 36,043 bytes for the symbolic reducer. Compare the v2
receipt to verify these fields as well as the original observations.

```sh
python3 -B benchmarks/families.py build/cpu-dev --compare benchmarks/receipts/families-cost-cpu-arm64.json
```

### Process memory

Run the benchmark from a checkout with a Release build. Each invocation
requires a fresh output path. The optional sampler uses psutil 7.2.2.
On CUDA or HIP, first record a matching device receipt with
`benchmarks/families.py`, then use that file and backend here.

```sh
uv run --with psutil==7.2.2 python -B benchmarks/family_memory.py build/macos-metal cpu benchmarks/receipts/families-cost-cpu-arm64.json build/rss-cpu.json
uv run --with psutil==7.2.2 python -B benchmarks/family_memory.py build/macos-metal metal benchmarks/receipts/families-metal-m1-pro.json build/rss-metal.json
```

The benchmark runs two passes in catalog order. Each family starts a fresh
CLI process including planning, the example, null, invalid input and any
CPU comparisons. Each result must reproduce the reference observations,
table digests and resource plans. The first failure stops the benchmark
and leaves the partial receipt. The 256 MiB limit is a local regression
budget for these small examples. It does not change runtime admission.

| M1 Pro Release | Family launches | Largest sampled tree RSS | Family | Largest sampling gap |
|---|---:|---:|---|---:|
| [CPU](../benchmarks/receipts/families-rss-cpu-m1-pro.json) | 24 | 61,669,376 bytes | Abstract chemistry | 2.57 ms |
| [Metal](../benchmarks/receipts/families-rss-metal-m1-pro.json) | 24 | 73,449,472 bytes | Mesh | 14.18 ms |

The sampler adds resident bytes for the CLI and live descendants in each
scan and checks the largest sum. Root and descendant maxima can occur at
different times. A valid run needs at least two scans and positive memory
observations for both root and descendants. An initial 2 ms sleep with
system-wide enumeration missed the short CPU graph worker. The recorded
passes use a 0.25 ms sleep and direct child enumeration on macOS.
Scans are sequential, can count shared pages more than once and can miss
short peaks. The sampler excludes Studio and its own process. RSS does
not isolate GPU allocations or establish endurance under sustained load.
