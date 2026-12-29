# E05 · Matched Life interventions

A fork takes one committed Life checkpoint and runs three deterministic branches to the original horizon. All three share the parent history, seed, grid, boundary, update rule and required backend. They are one matched comparison. They supply no independent replicates or estimate of population effects.

## Run the glider example

From the project root with the CPU preset built, choose fresh campaign and HTML paths.

```sh
export PATH="$PWD/build/cpu-dev:$PATH"
biosphere run examples/life.yaml campaigns/glider
biosphere fork campaigns/glider examples/life-fork.json campaigns/branches
python3 apps/viewer/view.py campaigns/branches build/comparison.html
biosphere replay campaigns/branches campaigns/replay
biosphere reindex campaigns/branches
```

Open the comparison in a browser. **Before edit** shows the original checkpoint. **After edit** shows the three inputs to the next Life update. The chart begins with those post-intervention counts. Outlines mark every site that differs from the control at the selected tick.

To prepare your own [plan](../examples/life-fork.json), open a recorded parent with the [viewer](../docs/viewer.md). Choose a checkpoint before the horizon, click a cell on the desired treatment grid and select **Save fork plan**. Pass the downloaded JSON as the second argument to `biosphere fork`. The viewer stays read-only. The CLI launches the three branches.

## What changes

The example selects seed 17, treatment `torus`, tick 12 and the live cell at (4, 3). Coordinates are zero-based, measured from the top left with x increasing right and y increasing down.

| Arm | Command at tick 12 | Live after command | Live at tick 48 |
|---|---|---:|---:|
| Control | Empty command list | 5 | 5 |
| Sham | Set (4, 3) from 1 to 1 | 5 | 5 |
| Intervention | Set (4, 3) from 1 to 0 | 4 | 6 |

The worker decodes the same pinned grid for each arm. Control skips the write. Sham and intervention execute the same checked write path on the host before backend initialization. Tick 13 is the first affected update. The edited pattern has six cells by tick 14 and forms a stationary beehive at tick 15. The grid at tick 48 differs from control in nine positions. The sham agrees with control at all 37 sampled times. The default parent stores 10 grids over that interval. A second [contract test case](../tests/contract/e05.py) saves every parent grid and compares each of the 37 sham frames directly with the parent bytes.

A v1 plan identifies one parent treatment and seed, one tick and one binary `set_cell` command with coordinates, `expected` and `value`. The CLI checks the recorded old value and requires the intervention to change it. It rejects an observation-only frame, final tick, out-of-range coordinate, unknown treatment or seed, stale precondition or invalid operation before creating the child directory. This version supports a single cell in a completed Life run. To undo a change, fork again from the original checkpoint. Nested interventions and live mutation are outside this profile.

## Evidence and replay

- The fork's `study.yaml` is a JSON-formatted fork record containing the matched study, plan and parent references. The lock binds the parent campaign, run, attempt, binary and evidence digests, checkpoint, per-arm commands and deterministic RNG policy. Each arm has a distinct logical run ID and attempt ID.
- Each attempt retains `restore.life` and an `output/journal.json` with old and new values, effective tick, next update, pre-intervention and post-intervention grid digests and counts. A sham has a command even though its two digests agree.
- The report compares control with all available parent suffix counts and grid hashes. It compares sham with control on every frame and count, then lists the intervention's changed-site counts in `comparison.changed_sites`, indexed from the fork tick. Reindex checks journals and snapshots and rebuilds the SQLite `branches` table.
- `biosphere replay` verifies the original fork records, runs the three branches from the pinned pre-edit checkpoint in a new campaign, and checks every trajectory digest. The original parent directory may be offline. The logical study and run IDs stay fixed. The replay has a new campaign ID, new attempt IDs and a link to the prior campaign.

The [contract](../tests/contract/e05.py) compares every grid with an independent Python Life implementation. It also tests the last cell at (10, 8), invalid plans, unchanged parent files, detached replay and journal corruption. See the [CPU](../benchmarks/receipts/fork-e05-cpu-arm64.json) and [M1 Pro Metal](../benchmarks/receipts/fork-e05-metal-m1-pro.json) receipts. CUDA and ROCm execution remain unverified.

## Region plans

The same CLI accepts a version 2 `set_region` plan exported by
[Studio](../docs/studio.md#life-regions-and-timeline). The plan binds the
parent treatment, seed, tick, boundary and checkpoint digest. Gestures use
integer world cells, floor quantization, Bresenham paths, disk radii
0–32 and deterministic replacement. Each event records its path, options,
clipping count, mask digest and sorted triples of row-major index, old
bit and new bit. Selection and copy preserve their values.

Studio rederives the masks from gestures before submission. Native
replay treats the explicit write masks as authoritative. It checks the
event and mask digests, bounds, old-value chain against the checkpoint
and final grid digest. It does not independently rasterize the paths.
Transient edits cancel out. The remaining changed cells become one
simultaneous intervention in row-major order. The sham writes the
original values at the same sites. Control has no commands.

Plans are bounded to 512 KiB, 128 events, 2,048 points and 4,096 sites
per gesture, 16,384 total writes and 1–4,096 net changes.
The [installed test](../tests/contract/regions.py) checks the complete
three-arm suffix, rejects stale or damaged edits and replays after
the parent goes offline.
