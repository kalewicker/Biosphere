# Read-only campaign viewer

The [viewer](../apps/viewer/view.py) writes a standalone HTML page using Python 3.10+ and the standard library. Open it in a browser. The recorded page contains the sampled data and works offline. Choose a new filename outside the campaign. Like any export, the page may contain private study details.

## Open a recording

From the project root, after running the corresponding examples in the [README](../README.md), run any of these commands.

```sh
python3 apps/viewer/view.py campaigns/life build/life.html
python3 apps/viewer/view.py campaigns/field build/field.html
python3 apps/viewer/view.py campaigns/hypergraph build/hypergraph.html
```

Use **Play**, the arrow keys or the slider to move between saved times. Playback advances by one frame every 450 ms. Simulation time appears beside the slider.

- **Life** uses one color per treatment. Empty cells are white. The chart shows every observed count. The first grid difference button jumps directly to the earliest differing recorded pair.
- **Gray–Scott** shows the V concentration and center value. The color scale clips to [0, 1]. The stored values retain their FP32 precision.
- **Ordered hypergraph** shows up to the first 12 edges by ID at each checkpoint. Squares are edges, circles are nodes and line colors encode the three tuple positions. The browser computes layout coordinates independently of the model.

## Select a Life intervention

On a recorded Life parent, choose a checkpoint button and click a cell to inspect its coordinates and proposed binary change. **Save fork plan** downloads a JSON command. The [branching guide](../protocols/life-fork-v1.md) shows how to launch the matched branches and open their synchronized comparison. Changing the displayed tick or exporting a plan leaves the original recording intact.

## Attach before launch

Start the reader in one terminal and open `build/boundary.html` when the waiting message appears.

```sh
python3 apps/viewer/view.py campaigns/boundary build/boundary.html --follow
```

In another terminal, launch the study.

```sh
build/cpu-dev/biosphere run examples/life.yaml campaigns/boundary
```

### Preview lifetime

Only `--follow` starts a [preview ring](../apps/viewer/preview.py). The
producer offers immutable HTML pages of at most 16 MiB each to three
slots. The file writer holds a slot until atomic replacement completes.
A newer page can supersede an unclaimed page. If every slot is leased,
the producer drops the incoming page. Reads and releases check the
ring, slot and generation. Closing the ring wakes waiting readers and
lets the writer finish the last pending page before final export.

The viewer prints offered, consumed and dropped page counts. They
describe viewer updates, not simulation steps or browser refreshes.
The [delayed-reader test](../tests/contract/preview_ring.py) saturates
all slots and checks old leases after reuse. The ring covers host
memory within the viewer process. Device fences and cross-process
shared buffers remain outside this fixture.

The reader follows published files without taking the campaign lease or opening SQLite. It replaces the separate HTML file atomically. The browser refreshes once a second during preview, so a short run can finish between refreshes. Life previews show scheduled grid observations so the viewer never depends on a retiring checkpoint-only file. Other profiles may include checkpoint-only times. Once the report arrives, the reader verifies the terminal evidence and frame digests, writes the recorded page and exits. The recorded timeline uses the declared observations for grids and the checkpoint list for hypergraphs. Closing the browser or interrupting the reader leaves the runner independent. If a campaign never publishes a report, stop the waiting reader with Ctrl+C.

This initial viewer supports small native recordings with completed or stopped attempts. It limits the combined source frame bytes to 2,000,000. It requires a trusted campaign directory and a modern JavaScript-enabled browser. High-throughput streaming and the 1024 × 1024 performance target remain untested.

## E04 boundary check

```sh
ctest --preset cpu-dev -R '^viewer_e04$' --no-tests=error --output-on-failure
```

The [contract](../tests/contract/e04.py) starts an independent reader before launching the attached run and requires a preview before the final page. It compares that page byte for byte with an offline export of the headless run, and checks the counts and every displayed grid against the frozen trajectory. The contract runs without a browser. The [CPU receipt](../benchmarks/receipts/viewer-e04-cpu-arm64.json) includes observed attempt times for that run only.

Both treatments advance 48 ticks. Each produces 49 counts and 13 grids. The torus ends with five live cells and the wall with four. Counts first differ at tick 25. The next saved grids show the difference at tick 28. To inspect the changed sites at tick 25, record a denser trajectory.

The invalid treatment replaces the wall boundary with `wrap`. Validation identifies the treatment, override path, supplied value and supported choices before creating the campaign directory.

## Live transport window

The [B07 benchmark](release.md#sys27-field-and-particle-transport) has a
standalone SDL2 view. Configure a testing build with the SDL2 development
package available. CMake accepts `-DSDL2_DIR=/path/to/lib/cmake/SDL2` if
the package is outside its search path. Run a single CPU trajectory with

```sh
cmake --preset cpu-release
cmake --build --preset cpu-release --target biosphere-transport
build/cpu-release/biosphere-transport cpu viewer > build/transport-view.json
```

Teal brightness shows U from zero to one unit per cell, clipped above
one. Orange markers brighten toward yellow as their loads increase.
The window presents every committed exchange and closes at 180.
Closing early fails the timing run. Replace `viewer` with `headless` to
run without SDL2. The optional software renderer is for contract tests.
This window is specific to the coupled workload and runs synchronously.
The recorded campaign viewer above still operates independently.

## Preview pressure and desktop rendering

The [slow reader contract](../tests/contract/slow_preview.py) starts a
second CPU Life campaign and feeds each of its 26 actual snapshot files
through the same preview ring as the HTML viewer. The reader holds the
first lease until the campaign exits. The other 25 publications compete
for the pending slot. The test requires 24 replacements, immutable first
and last frames, and agreement with a separate headless run on all 98
measured counts and 26 frame digests. These are deliberately induced
drops, independent of normal display speed. Run it with
`ctest --preset cpu-dev -R slow_preview --output-on-failure`.

[Studio Laboratory](studio.md#laboratory) reads verified native generations
on demand with its own camera, exact raster inspection and draggable
incidence layout. The ring test covers local CPU publication. It gives
no throughput or device interoperability guarantee.
