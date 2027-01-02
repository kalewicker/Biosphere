# Studio Home and reconnect

Studio is an optional Qt 6 client for local Biosphere projects. Keep the
same Python version on PATH when submitting and running a project. The
scheduler checks that version along with the runtime and worker files.
The command-line runner and headless tests work without Qt.

## Start Studio

With Biosphere installed on PATH, create a Python environment once.

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install PySide6-Essentials==6.12.1
biosphere studio
```

From a development build, substitute `build/cpu-dev/biosphere`. Pass
a project directory to open it directly. Use `--library DIRECTORY`
to keep a separate private library outside the projects. The default
is the platform's local application data folder for Biosphere Studio.
The library contains paths, private notes, journal digests, observation
positions, research notebooks, visual bookmarks and Museum specimens. Deleting it loses all
of that local data.

- **[NeuroLab](neuro/studio.md)** opens a two-cell current clamp. Follow a spike, suppress one delivery and export the matched traces.
- **Open a world** opens an existing project folder. For a legacy
  project, assign its identity once with `biosphere project open PROJECT`.
- **Bring a simulator** takes a trusted external study YAML and executable.
  **Import manifest** takes an existing project manifest.
- **Build an experiment** opens the [recipe editor](#experiment-builder).
- **[Starter gallery](gallery.md)** offers seven reproducible projects. Use
  **Project actions → Check starter results** after the run finishes.
- **Create project** on a sample card queues Life, Gray–Scott or ordered
  rewrites in a new directory. The illustrations are schematic. The memory
  numbers are per-run limits from the recipes.
- Choose **Project actions → Run queued tasks** to confirm execution.
  This starts a detached scheduler with the same installation. Only run
  projects and programs you trust. Closing Studio leaves work running.
  The CLI remains available for scheduling, recovery and reports.

## Keyboard navigation and layout

From Home, press Tab until **Starter gallery** has focus and press Space.
Choose the first study and activate **Guided tutorial**. Choose a new
project location. Run both arms, inspect the five live cells with the arrow
keys and use **Link counts** to reach the timeline. Compare ticks 25 and
28, then choose an occupied cell at tick 24 with the combo box. Run the
three branches. The control and sham should agree exactly. The cleared
branch should differ at one site at tick 24. Continue to save, restore and
verify the original glider, then export the linked report.

Tab and Shift+Tab move between controls. Scrolling follows keyboard focus.
In narrow tutorial comparisons, focus the tab strip and use Left and Right
to compare recorded worlds. In a spatial viewport use arrows to select a
cell or cycle graph objects, + and − to zoom and Home to reset the camera.
In Laboratory, F11 expands the same spatial view. Esc returns to the controls.

Home and Laboratory each have a **Layout** menu in the status bar. The
Activity and Inspection panels move into tabs below 1024 logical pixels
when docked. Drag the dock title to change sides or use the following
commands. On macOS use Command in place of Ctrl.

| Keys | Action |
|---|---|
| F6 | Switch between the workspace and its panel |
| Ctrl+Shift+U | Undock or dock the panel |
| Ctrl+Shift+S | Save the current window and panel placement |
| Ctrl+Shift+0 | Reset to defaults without overwriting the saved layout |
| Ctrl+Shift+R | Restore the saved layout |

Saved layouts live beside the private Studio library and load when opening
the corresponding workspace. Removing a screen moves stranded windows
back into the available desktop. Corrupt layouts fall back to defaults.
Layout commands leave the project journal and worker untouched.

The installed Qt check uses a 200% offscreen display, simulated monitor
rectangles and temporary paths in place of native file dialogs. Set
`UI18_CAPTURE` to retain the focus and command trace and PNGs. For physical
qualification, save a floating panel on the second display, disconnect it,
reset and restore on the remaining display and repeat the tutorial using
the platform file dialogs.

```sh
UI18_CAPTURE=build/ui18-evidence python3 -I -B tests/contract/accessibility.py build/cpu-dev/biosphere
```

## Rule lab

Open **Rule lab** from Home for a glider, or use **New from files** with
a local expression rule and its world. At tick 12, change the version to 2
and replace the whole emit block with `emit: {next.alive: {var: alive}}`.
Choose **Fork with patch**. Move to tick 16 to compare the moving parent
and frozen child. Select version 1 and **Restore in fork**. Step forward
to see motion resume from the frozen position.

Use the branch selector to inspect earlier futures. Editing is available on
the latest branch. **Replay from tick** checks the selected continuation.
**Save history** writes all committed branches to a new file. Draft text
is excluded. **Open history** verifies the saved file before displaying it.
See [dynamic rule edits](sdk.md#dynamic-rule-edits) for limits and CLI replay.

To inspect a [regional schedule](sdk.md#regional-laws), open
`examples/regional-life.yaml` and `sdk/templates/world.yaml` together.
At tick 8 the next update assigns 14 sites to freeze and two to invert.
At tick 10 all 16 freeze. Rule lab counts the recorded assignments even
when two laws would write the same bit. Edit schedules in YAML. The
visual editor handles a single local expression.

### Rule workspace

In a fresh **Rule lab**, select tick 12 and choose **Visual editor**.
The left pane holds YAML. The tree shows the inputs and the ordered
expression that writes the center cell. Select a node label to find it in
the text. Moving the text cursor to a value selects its node.

1. Choose **Set v2**. The diff shows a new version with zero changed outputs.
2. In the first equality test change **Number** from 3 to 4 and press Return.
   The preview should report 252 changed outputs among 512 possible inputs.
   The recorded and draft values are next states of the center cell.
   Added, removed or preserved describes the draft relative to the input center.
3. Toggle cells in the frozen 3 × 3 sample, or use **Next changed case**.
   Try **Undo** and **Redo**. The sample is independent of the recorded grid.
4. Choose **Use draft** to return the verified YAML to Rule lab.
   **Fork with patch** creates a child. The first changed update is tick 13.
   **Cancel** in the workspace leaves the Rule lab text as it was.

The tree edits literals, variable references, directional indices and
related operators. Add or remove operands and bindings in YAML. Single
token edits preserve comments and formatting. Ambiguous replacements
are rejected. The compiler checks each draft and a reconstruction from
the tree for identical typed program digests and all 512 output bits.
A changed program can still give identical outputs. **Find error** jumps
to the source when a compiler diagnostic includes a mapped node.
Only [local binary lattice expressions](sdk.md#portable-expressions)
are supported. The rule ID, version and original instruction budget
are checked before returning a draft.

## Visual Life

Choose **Visual Life** on Home to watch a glider without creating a
project. Alternatively, select a saved Life frame in Laboratory and
choose **Visual copy**. The copy keeps the source IDs, tick and grid
digest. It can evolve independently while the original run continues.

| Input | Action |
|---|---|
| Space or period | Run or pause, or take one Life step |
| F, then click a live cell | Follow the connected pattern |
| Fit | Release the camera and reset zoom and pan |
| Mouse wheel / middle drag | Zoom / pan |
| B or X, then drag | Preview paint or erase with the current cell radius |
| Return or Escape | Apply or discard the preview |
| H | Hide all panels or bring them back |
| M | Name a bookmark, including while panels are hidden |

**Tools** toggles the sidebar alone. Drawing pauses execution. The
preview shows the footprint, changed cells and clipped sites. Committing
records the effective tick, brush version, path, write mask and state
digests. If saving fails the preview stays open and the world does
not change. The speed control sets target display ticks per second.
Each tick advances the CPU B3/S23 rule exactly once.

Follow uses eight-connected live cells and their local neighborhood
across one update. It wraps at periodic seams. A split, merge or lost
pattern pauses following and execution so you can choose again.
This is a camera aid. It establishes no scientific object identity.

**Restore** reopens a bookmark paused with its original grid, history,
camera, tracking selection, rate and panel visibility. Press H if the
bookmark opens without panels. Names may repeat. Each bookmark has its
own ID and checksum in the local Studio library. Applying a stroke or
closing a changed world updates a shared **Last session** slot. Name a
bookmark to keep a particular state across sessions. These records
stay outside project histories and exports.

Visual Life supports grids up to 16,384 cells and a history of up to
1,024 strokes or 4 MiB. It runs without a scientific worker or
observation series. Population history, growth and other unrecorded
measurements remain unknown. To measure those quantities, rerun with
the appropriate instruments and the same initial conditions and edits.
A bookmark alone is insufficient evidence for such analyses.

## Museum

From Home, open **Museum** and choose **Add E10 glider** to try the
[periodic boundary example](specimens-e10.md). To preserve your own
pattern, open **Visual Life**, click a live cell with **Follow**, then
open **Museum**. Opening the collection pauses the visual session.

1. Choose **Capture pattern** to preserve the followed eight-connected
   component. With no selection, **Capture live cells** takes every
   live cell. **Save photograph** stores the current view as a PNG with
   provenance. Photographs and their clones cannot be resumed.
2. **Clone** makes a new card with its own ID and transfer history.
   It references the same immutable data and retains the parent ID.
   Search by name, source, date, selector or ID. Turn off **Contact
   sheet** for a list. **Evidence** shows the selector, source interval,
   checkpoint digest, cell indices and transfer records.
3. **Restore** opens a preview. Choose a new matching empty grid or an
   empty visual bookmark. Targets must use Life B3/S23 with the same
   dimensions and boundary. On periodic grids try shifting X by 5
   and Y by 4. Choose **Check target** after changing the destination
   or offsets. **Cell mapping** shows the row-major source and target
   indices. A grid cell has no separate entity ID.
4. Scrub the insertion frame and twelve subsequent updates. Both panes
   advance from their own starting tick. Studio compares all cells
   after aligning the translation. For the E10 glider all thirteen
   frames should match. For a selected component the intact source may
   include other structures. A difference can reflect those omitted
   cells. This comparison alone cannot establish independent persistence.
5. **Confirm insertion** rechecks the target and opens a separate,
   paused Visual Life window at the insertion boundary, regardless of
   where you left the preview. The original world and target bookmark
   stay unchanged. Rejected checks and successful transfers remain
   available under **Evidence**.

Life cards retain the original visual state and edit history for
comparison. The extract contains the selected sites with no surrounding
halo. Studio stores cards, photographs and transfer records in the
private library. They are outside project exports.

## Compare field context

Choose **Museum → Add E10 field → Compare halos**. This bundled
[Gray–Scott example](specimens-e10.md) captures tick 4 on a periodic
9 × 7 grid. The table pairs each radius from 0 through 4 at the
maximum V site with an equal-area region around the same seeded random
control site. The two regions can overlap. Cells outside each square
start at U = 1 and V = 0. Radius 4 covers the whole grid.

Select a row to scrub ticks 4–16 alongside the intact field. The table
keeps the tick 12 assay fixed while the values below the slider follow
the displayed tick. First loss is the first isolated center reading below
0.01. The peak fails the assay at radius 0. A passing center can still
have a different trajectory. Exact agreement requires every frame to
match across the entire grid. The color scale saturates at V = 0.02.

**Restore all on CPU** reruns the intact field and ten extractions using
the installed `biosphere-field` and checks every frame against the archived
reference. **Evidence** retains successful and rejected attempts. Missing
engine or mismatched context blocks restoration. Archived frames remain
viewable without the engine. This panel supports the pinned E10 example.

## Experiment queue

Choose **Project actions → Experiment queue** in Home. Select rows with
Shift or Ctrl/Cmd. Click a column to sort by task, state, profile,
treatment, seed, backend, resource request, attempt count or ID. The
table shows local project quotas in MiB. A task can cover several seeds
or treatments. Selecting it acts on the entire task. Filtering clears
selection so a hidden job cannot be included accidentally.

Select one completed [event-only task](extensions.md#event-only-engines) to
open its timeline below the queue. The table preserves emission order within
a tick. An empty stream shows zero events over its full recording interval.

- **Pause selected** holds queued tasks across scheduler restarts.
  Dependencies still wait and reservations remain in force. Other ready
  tasks can run. **Resume selected** releases the hold. If the scheduler
  has exited, choose **Run queued tasks** in Home. A project-wide pause
  still requires a project-wide resume.
- **Cancel tasks** cancels queued or held work, including forks blocked
  before launch. Select a blocked fork to see its parent and any evidence
  diagnostic. An interrupted attempt waiting for its parent must recover
  in place. There is no forced termination of live processes. **Retry** queues another eligible attempt after a failure.
  The original attempt stays in the log. Attempt limits and a study's
  own retry policy still apply.
- The confirmation lists the original task IDs. Sorting or changing
  selection while it is open cannot redirect the batch. All selected
  tasks must still match their project, job, attempt and revision for
  the transaction to commit. Unrelated progress can continue.
- Switch to **Interactive workers** to pause or resume selected live
  workers at safe points. Each mailbox is independent. Check the
  command log for requests, failures and acknowledged boundaries.
  Paused workers still consume wall time. Workers without interactive
  controls remain visible in the project task list.

A failed refresh keeps the previous rows and displays their age.
Controls are unavailable until reconnection. Archived projects are
read-only in this window.

## Follow an attempt

Select **Attach** next to active work. The list shows the scheduler lease
heartbeat, a published worker tick where available and remaining project
storage after reservations. A heartbeat older than six seconds is marked
stale. Check the scheduler before recovering a project. A heartbeat alone
cannot establish worker health.

Choose a task and worker attempt to see its sampled values. Hover over
the selector for both full attempt IDs. The plot uses logical time and
shows only published points. External Level 2 and higher progress is
available between checkpoints. Life, Gray–Scott and ordered rewrites
use sample prefixes from verified native checkpoints. A sealed preview
means the attempt has a terminal marker. Consult the report for acceptance,
failures and the final scientific result. Batch-only workers can show
task status without sample data.

On reconnect the displayed stream shows the first sample missed since
the last visible observation and the newest published value. Tracking is
per project, task, scheduler attempt, run and worker attempt. Merely
listing active jobs leaves the cursor untouched. A changed journal prefix
or changed sample prefix raises an error. The reader opens the journal
read-only, then releases its transaction before checking disk usage and
invoking `biosphere progress CAMPAIGN --samples`. Polling reloads sample
prefixes and may take longer on large histories.

## Organize projects

A missing recent path offers relinking after the project ID and saved
journal digest match. A second folder with the same ID is refused.
Use **Duplicate** on the original to create a fresh ID and copy
local project data. External programs remain separate dependencies.
Reference-only clones are outstanding. **Export history** uses the
[offline history format](offline.md). **Archive** reports indexed
checkpoints, local pin files and known accessible copies in this library,
then hides the project from Recents. Files remain in place. Choose
**Archived** to restore it.

## Check the installed workflow

```sh
ctest --preset cpu-dev -R '^studio_reconnect$' --output-on-failure
QT_QPA_PLATFORM=offscreen python3 -I -B tests/contract/studio.py build/cpu-dev/biosphere --qt
```

The [contract](../tests/contract/studio.py) opens two separate clients
against a live worker. It publishes ticks 3 and 4 after the first client
exits at tick 1. The second must recover the same attempt, first missed
sample 2 at tick 3, latest tick 4 and current budget while another
connection holds a write reservation. It also checks folder collisions,
relinking, archive metadata and all three native sample streams. The Qt
variant exercises Attach and starts a Life project from Home, closes the
client and verifies completion.

## Laboratory

Select a treatment or worker attempt in Home and choose **Laboratory**.
Each window follows one attempt. Open another to compare views with
independent cameras. Closing Home leaves those windows open. Closing the
last window leaves the scheduler and workers running.

For unattended runs **Follow latest** displays the newest available committed generation.
Move the slider to review retained frames. **Play recording** advances only the
local recording. As the worker publishes its outcome, retained observations
between checkpoints become available. The clock gives the logical time
and the position among available frames. There is no interpolation.
The bottom line gives the SHA-256 of the displayed bytes.

- **Life** shows live cells in teal. **Gray–Scott** starts on V. Choose
  U or V to change the display channel. The color range clips to 0–1.
  Click a cell for the original binary value or both unrounded FP32
  channels and the separate display color.
- Drag a raster to pan. Zoom with the wheel around the pointer or use
  **+** and **−** around the center. A periodic boundary shows one faded
  cell of neighboring copies. Picking a copy selects the canonical cell.
  Fixed boundaries have no copies. The CPU renderer uses nearest sampling
  with a cache of up to 256 visible 128 × 128 source tiles. Zoom in to
  inspect individual cells. Small features can disappear in an overview.
- **Ordered hypergraph** samples up to 12 edges using the recorded seed
  and a coprime stride through the sorted edge slots. Circles are nodes,
  squares are edges, and each triple has three numbered, colored pins.
  Click an edge for the ordered tuple. **Directed • first → last** projects
  each triple to an arrow from its first node to its last. Parallel lanes
  and loops retain edge labels. Dragging a node or edge changes only the
  layout. **Reset view** resets both layout and camera.
- **External** attempts with progress but no native spatial representation
  show a read-only table of sample number, tick, total and value.

The reader binds each frame to the selected attempt and tick using
`biosphere progress CAMPAIGN --samples`. Recorded native previews use verified
checkpoint manifests. Terminal observations use the evidence digest and
the listed frame hashes. The reader checks bytes again before decoding,
with a local limit of 16 MiB plus header per source frame. A missing or
mismatched frame is reported. The client keeps at most one background
read in flight per window and discards a result when the slider has
moved. This is a CPU checkpoint viewer. Linked panes, live model editing,
GPU texture sharing and large-world level of detail remain separate work.

The installed Qt contract also runs at 150% display scale in macOS CI.
It checks canonical seam picks after zoom, display channel indices against
the source FP32 pair, playback, repeated pins, parallel lanes, loops and
unchanged checkpoint bytes after dragging. The live worker exercise closes
Home and the last Laboratory window before reopening the same attempt.

### Interactive workers

From **Starter gallery** create **The edge of the world**. Choose
**Project actions → Start interactive** and open the current worker in
**Laboratory**. Each newly dispatched native Life, Gray–Scott or ordered
hypergraph worker waits at its initial boundary, including a restored
boundary. In the boundary example, finish the torus run, then select
the wall worker in Home and open its own Laboratory. Each window stays
bound to one attempt.

**The wall-time budget continues while paused.** Closing the window
detaches. Reopen the same worker before the budget expires to resume.
The ordinary **Run queued tasks** action keeps the original unattended
behavior. External, plugin and analytical tasks follow their existing
contracts. Use ordinary execution for timing comparisons.

| Control | Effect |
|---|---|
| Step or period | Request one tick, solver step or rewrite batch. At a stopping condition the worker can finish without another transition. |
| Run at 5 Hz or Space | Advance at most five boundaries per second. The solver uses the original timestep and update order. |
| Pause worker or Space | Wait for the current transition to finish. Check the requested and effective boundaries in the acknowledgment. |
| Full speed | Release the pacing delay. A short run may finish before another command arrives. |
| Preview rate | Limit live frame reads to 1, 2 or 5 Hz. A pause or step brings the exact frame up to date immediately. |
| Follow latest | Return to the live worker. Uncheck to review the saved timeline with worker commands disabled. |
| Inspect | Enter canonical cell coordinates, or an edge or node ID such as `edge 10`. The lookup pins the displayed frame and reads all graph records, including edges omitted from the layout. |

Interactive frames are transient. The header tracks the worker and the
lower clock identifies the displayed frame, which can lag. The worker
atomically replaces a preview file and publishes its digest. Only a
matching read reaches the canvas. This extra I/O and the command journal
take space in the attempt directory. They do not create extra scientific
observations, change checkpoint cadence or enable restoration from a
preview. Full-speed runs fall back to the recorded frames.

The CLI exposes the same controls. Run the scheduler in one terminal.

```sh
biosphere gallery create boundary campaigns/interactive
biosphere project run campaigns/interactive --interactive
```

In another terminal, query the available workers. Use the full
`target.worker` ID, revision and tick from the current response. For
example, a new Life worker starts at revision 0 and tick 0.

```sh
biosphere project controls campaigns/interactive
biosphere project controls campaigns/interactive --worker "$worker" --revision 0 --tick 0 --action step
biosphere project controls campaigns/interactive --worker "$worker"
biosphere project controls campaigns/interactive --worker "$worker" --revision 1 --tick 1 --action resume
```

Available actions are `step`, `pace`, `pause` and `resume`. Only one
request can claim a revision. Request IDs are 32 lowercase hex digits.
Query the original ID after a timeout. Repeating the same active request
with `--request-id` returns the original submission. A pending request
does not prove the worker advanced. A request racing termination may
never take effect. The sealed `controls.json` lists acknowledged commands
by revision and effective boundary. The CLI checks captured project
evidence before returning completed receipts. Each interactive worker
accepts up to 512 commands, reserving the last for full speed.

### Recorded playback and capture

**Play recording** schedules retained frames by logical time. Set
milliseconds per tick, step or batch before starting. The clock marks
gaps in the recorded sequence. Loading a large frame may delay playback.
No intermediate states are synthesized.

Choose **Capture** in Laboratory for a sealed Life, Gray–Scott or
ordered hypergraph worker. Adjust camera, display channel and mask first.
Choose the same recorded endpoint twice for a single image or two
different endpoints for a clip. Choose a new directory outside the
source project. The export pins the worker, source hashes, view and
inclusive range. It renders at most 4,096 verified frames.

Each numbered PNG has a row in `capture.json`. The row records its digest,
source digest, pixel dimensions, camera center, scale and logical tick.
The sidecar also includes the view transform, palette, units and layers.
Graph frames include the displayed layout and coverage. Transient pointer
highlights are omitted. `timestamp_ms` is the offset from the first tick
at the chosen playback rate. These timestamps describe simulation time
scaled for playback. They do not reconstruct the original wall clock.
A `gap_before` pair describes missing logical times with an exclusive
end. No frames are duplicated or interpolated. Cancellation or a failed
read leaves a separate `.partial` directory. Choose a new name to retry.

See [native preview measurements](release.md#ren09-native-preview-and-feedback)
for the M1 Pro rendering workload and its limits.

### Linked analysis

Open **Laboratory → Analysis** for a sealed Life, Gray–Scott or
ordered hypergraph worker. Studio verifies the project evidence and
[replays native observation segments](instruments.md) in the background.
The series belong to the same project attempt. Choose all started
worker attempts, only attempts selected by the campaign, or one worker.
An unstarted job has no series. The planned run count stays visible.
Field studies offer both center channels.

1. Drag across the chart or set **From** and **Through**. Both endpoints
   are included. For example, select ticks 22 through 28 in **Life
   boundaries** to inspect seven ticks for each of two workers.
2. The table lists all sample windows in the interval. Move the world
   slider inside that interval or select a row to change the cursor.
   A chart click selects one time and focuses the nearest series.
   At overlapping points use the table to choose the worker.
3. A missing observation appears as × with its recorded reason. A valid
   measurement can also lack a saved world. At tick 25 the wall count
   is four but its world pane is blank. Use **Timeline** for verified
   Life reconstruction. Analysis only displays digest-checked frames.
4. **Evidence** shows the current record, worker and campaign identities,
   observer definition and source paths. **Distribution** lists observed
   frequencies and missing counts separately for each worker. Repeated
   time points and matched branches are dependent. Studio does not pool
   them or assign a confidence band.
5. **Export CSV** writes the selected data. **Save chart + data** creates
   a ZIP with the selected chart, `samples.csv`, a contributing worker
   table in `trials.csv` and `selection.json` with provenance, definitions,
   records and a sample digest. Choose a fresh filename. Sample windows
   use an exclusive end, so ticks 22 through 28 export as [22, 29).
   Missing values and actual times are empty in CSV and null in JSON.
   Status, reason, exposure, units, inheritance and right censoring are
   explicit. Frame hashes are empty when no local frame was recorded.

### Research notebook

Use **Laboratory → Analysis → Add note** after choosing a measure,
cohort, time range and sample row. For example, select ticks 24 through
28 on the boundary study and focus the torus row at tick 25. The saved
bookmark records the count and the absence of a frame at that tick.
The chart and samples include the whole interval, stored as [24, 29).

Enter a title, author and Markdown. Tags are comma-separated and
case-insensitive. Optionally attach a named Visual Life bookmark. Studio
copies that session and its layout into the note as a separate attachment.
It does not assume the attachment is a recorded frame of the selected run.

Open **Home → Notebook** even if the project is offline. Search by title,
author, tag or note text. The **Note** tab shows the saved Markdown as
plain text. **Plot** shows the saved chart. **Evidence** contains the
original query, project and worker attempt IDs, observer definition,
sample bookmark, chart digest, records, campaign provenance and any
attachment. The notebook never reruns a query when opening an entry.
A later result needs its own note. **Revise note** appends a timestamped
revision linked to its predecessor and keeps the original evidence.
A second edit based on the same predecessor must start from the newest
revision.

**Export entire notebook** includes all entries in this private Studio
library, across projects and regardless of search filters. Choose a new
ZIP filename on a filesystem supporting hard links. The archive contains
an ordered `index.json`, Markdown files and note metadata under `notes/`,
and one JSON and PNG pair per distinct selection under `evidence/`.
The metadata's `evidence` digest identifies this pair. Author names are
user-entered. Digests check integrity and do not authenticate authors.
Keep a separate project archive for full simulation replay.

### Comparing series

Choose **Laboratory → Analysis → Compare series**. A starts on the
selected worker. B can come from another sealed attempt in this project.
Studio verifies the selected attempt against its recorded segments before
showing the new series. Click a plot to read a time on both axes when
their clock and phase agree.

- The lower chart shows **B − A** for distinct workers in the same task
  and project attempt with identical seed and measure definitions.
  The coordinate map pairs equal logical times, including the original
  tick of a fork. It never pairs by array position. Both windows must
  match the declared width and have full coverage at the requested time.
  Hatching marks incomplete pairs. In W01 choose torus for A and wall
  for B to see a difference of −1 cell at tick 25.
- For incompatible sources, inspect the independent value axes and
  percentile ranks within each series. Ties share the midpoint of the
  occupied percentile range. Different clocks or phases have independent
  cursors. These are descriptive comparisons.
- Analysis and Life branch plots retain the first, lowest, highest and
  last sample in each horizontal device pixel in time order. Invalid
  windows split the line even within one pixel. Hover to read a source
  sample. Analysis exports retain the original observations in the
  selection. The comparison view does not add derived values to the
  observation archive.

### Life regions and timeline

Open **Laboratory** on a completed Life run. Select **Timeline** to
compare the workers for that attempt and seed. Click a column or use the
arrow keys. Each live-count row is an observation track. Diamonds mark
checkpoints. A triangle marks a fork, with per-arm write counts on hover.

In **Life boundaries**, jump to **First count** at tick 25. The torus
has five live cells and the wall has four. Hatching means no grid was
saved. The nearest saved grid is at 24. **Replay gap** runs deterministic
Life from that checkpoint, checking every count and each saved grid
through tick 28 before displaying the reconstructed cells. Moving away
clears the reconstruction. **First saved grid** jumps to 28, the first
saved difference in cell values. Header differences such as boundary
mode are excluded from this comparison.

Replay needs a retained checkpoint, a later saved grid and at most
500,000 cell updates across all lanes. The viewer supports up to eight
aligned lanes, 10,000 ticks and 64 MiB of grid cells. A failed check
leaves the gap visible. Replayed states stay in memory.

1. Select tick 12 or 24 and choose **Open in Laboratory**. Choose
   **Edit region** on a retained, nonfinal checkpoint of the original run.
2. Drag a rectangle or lasso. Hold Shift to extend the selection.
   Use **Apply preview** or Return to confirm a gesture. Escape cancels
   the preview. Undo removes one draft action.
3. **Copy** takes a private snapshot. Place a paste or move by its
   upper-left corner. Selected zeros also overwrite their targets.
   A move clears its source before placing the snapshot. Periodic
   cells wrap. A move across a fixed wall is rejected.
4. Paint with B or erase with X. Radius is in cells. Zoom or pan
   with the middle button to inspect the preview. **Save plan** exports
   a [region plan](../protocols/life-fork-v1.md#region-plans).
5. **Queue fork** requires a net change. In Home choose **Project
   actions → Run queued tasks**. Open a child worker's timeline to see
   control, sham and intervention together. The parent stays intact.
   To change the edit, start another draft at the parent checkpoint.

### Compare Life branches

In **Life boundaries**, open the completed torus worker in Laboratory.
Choose **Timeline**, select checkpoint 24 with the arrow keys or pointer,
then activate **Compare**. The selected worker is the control. The other
treatment must have the same cells at the pin and the opposite boundary.

Studio runs a bounded CPU diagnostic from the pinned grid. The control
keeps its boundary, the sham explicitly sets the same boundary, and the
intervention switches it. Studio checks the entire suffix against both
recorded count tracks and every available grid. It checks the sham
against control byte for byte at each tick. This sham is reconstructed.
It has no separate worker or independent replicate. The three lanes
together are limited to 500,000 cell updates including their initial grids.

- Jump to **First count** (25), then **Replay gaps** to reveal the
  verified grids. Cell (7, 0) is alive in control and sham and dead
  under the fixed wall. **First saved grid** (28) jumps to the first
  recorded difference in cell values.
- Uncheck **Lock clocks** to step panes separately. Site differences
  require aligned ticks. Studio counts every difference and lists up to
  64 in row-major order. **Lock cameras** separately links pan, zoom
  and fit. Re-enabling either lock uses the control pane as reference.
- **Save comparison** creates a new JSON file with a digest, pinned
  starting frames, input IDs and hashes, role assignments, commands,
  live-count chart data and playhead evidence. Each cursor distinguishes
  recorded, reconstructed and missing states. This is an evidence export.
  It contains no live references that follow later attempts.

For a completed **E05** cell or region fork, open **Timeline → Compare**
on any child worker. The three panes use the native control, sham and
intervention journals and begin at their original fork tick.
**Undo in draft** (Ctrl/Cmd+Z) verifies the original parent and opens
a private editor with the last gesture removed. Undoing a single-cell
plan starts with the original grid. Queue a changed draft and run it
from Home to make a sibling branch. The original history remains
available. Undo requires the original parent to be online.

### Inspecting layers

In **Laboratory**, enable **Purple mask** to highlight live Life cells,
Gray–Scott values at or above 0.5 on the displayed channel, or nodes
repeated within a sampled ordered triple. These exact predicates run on
the frame data. The color readout describes the base palette before
the mask and selection outline.

Right-click the world to list subjects under the pointer, front to back.
Use the list to choose an obscured node, a specific ordered pin or the
cell beneath a mask. Pin and arrow hits identify the original edge.
A periodic copy and its original share a canonical cell ID. **Inspect**
still accepts exact coordinates or graph IDs outside the visible sample.

Each asynchronous CPU lookup retains its frame and a copy of the visible
geometry. Camera, layer, frame and source changes invalidate pending
results and the depth list. A new request supersedes the previous request.
Picking only changes the inspector. Editing requires a separate action.

## Experiment builder

Choose **Build an experiment** in Home. Start with **Life boundaries**,
**Gray–Scott**, **Ordered rewrites**, **Water environment** or **Resource field and two agents**, or open
your own study YAML or water recipe JSON. Use **Import manifest** for a
whole project. The JSON editor binds only the two bundled environment templates,
including their restore tasks. Selecting a recipe cannot load user-supplied
plugin code. External study YAML requires a trusted simulator at queue time.

### Connect a field and two agents

Choose **Resource field and two agents**. The **Process graph** tab shows
three diffusing cells feeding two pumps. The field advances every tick
and the west and east pumps advance every two and three ticks. Hover a
cable to highlight its return connections. Click it to focus its lag.

1. Select the square input `west/inlet` and choose **Disconnect**.
   Queueing stops until every input has one writer. Drag the circular
   `field/left` output onto the square to reconnect. For keyboard access,
   select the named output and input and activate **Connect ports**.
2. Connect `field/depleted` to `west/enabled`. Both are Boolean but the
   alarm and switch units differ. Inspect the diagnostic, then **Undo**.
3. Select `field/west`, choose **Immediate** and apply the connection.
   The immediate return path through `west/enabled` blocks launch.
   Choose **One tick** and reconnect to break the cycle. A dashed line
   indicates a delayed link. A solid line indicates immediate settlement.
4. Review **Changes** and **Dry run**. Each wiring edit is one undoable
   revision and reformats the JSON. **Export copy** saves the recipe.
   **Queue project** captures the validated revision and its restore task.

The canvas edits connections among the bundled nodes. It does not
implicitly resample, convert units or load arbitrary plugin manifests.
See [exchange timing](environments.md#signal-timing) for the execution
contract. Run the interaction test with PySide6 installed.

```sh
QT_QPA_PLATFORM=offscreen python3 -I -B tests/contract/process_graph.py build/cpu-dev/biosphere --qt
```

### Change both boundary treatments

1. Open **Life boundaries**. Under **Treatments**, activate the torus row
   and enter `fixed_zero`. Choose **Apply field**. Change the wall row to
   `periodic`. This deliberately swaps the settings while keeping the
   original arm identifiers for comparison.
2. Inspect **Changes** for both the source edits and changes to the
   compiled models by arm. **Dry run** shows the job identities and
   available placement, budget and storage estimates. The estimates
   describe the proposed study. Resource admission happens at submission.
3. Choose **Export copy** to write the authored recipe to a new file.
   Field edits replace just the selected scalar. The editor reparses each
   candidate and compares the whole document to the intended change.
   Comments, unused device budgets, line endings and untouched extension
   fields survive. If a YAML alias or multiline representation makes a
   local replacement ambiguous, use **Source**.
4. Choose **Queue project** to submit to a fresh directory, then
   **Project actions → Run queued tasks** to execute. The project captures
   the submitted inputs. Subsequent source edits have their own revision.

### Correct a draft

Field changes and **Apply source** each make one undoable revision.
**Undo** first discards a pending edit, then walks up to 32 revisions.
Fields show allowed values, constants and numeric limits when the study
schema declares them. In Level 1 external studies use **Add treatment**
to pick a scalar parameter, enter a new treatment ID and set its value.
The new arm comes first in the recipe and inherits the base model's
other parameters. Activate a row in **Treatments** to set an explicit
override. Use **Source** for other structural changes.
Source editing uses the text editor's normalized line endings. Unapplied
edits disable queueing. A parse failure suspends the forms, keeps the
last successful preview marked stale and leaves the text editable.
A schema violation can still be exported for repair. Unknown properties
must satisfy the compiler before queueing.

In **Water environment**, delete the line containing `fast/inlet` in
**Source** and apply. Select the missing-output diagnostic. The editor
focuses the missing input and lists compatible outputs. Enter
`source/outlet` and apply. The same project planner checks the fixed
template's typed links and restore settings before submission.

The builder accepts UTF-8 recipes up to 1 MiB, with up to 8,192 source
locations and 4,096 bytes per JSON Pointer. It uses the native
`biosphere draft-source FILE` parser to locate fields. A successful
parse alone does not authorize execution. The [study compiler](recipes.md)
and project planner enforce the execution contract. General process
graph editing is tracked under UI14.

## Draw a particle body

Open **Museum → New specimen**. Click grid sites to extend a chain from
the selected particle. Choose **Join pair** and click the first point
to close the ring. **Ring** loads an editable eight-point example.
Select a particle to inspect its local number and coordinates. Select
a bond for its geometric rest length and signed weight. Sites stay fixed.

Assign exactly one water sensor and one release actuator. On **Heredity**,
edit one letter per particle and choose **Apply encoding**. For example,
`SPAPPPPP` gives p0 the sensor and p2 the actuator. The graph inherits
sites, roles and bonds. **Preview offspring** starts with empty stores.
**Preview 1** and **Preview 8** use the draft's starting water (0–16 per
particle). Each preview starts fresh and uses no random draws.

The sensor takes one available water unit from its site. Positive signed
input from the previous tick activates a relay or triggers release of one
available unit at the actuator. Bonds also move one unit down a starting
store difference of at least two, in local pair order, before release.
Incoming units are available to spend next tick. Hover to inspect water.
Toggle outlines, proximity halos, signed weights and last-tick flow
separately. Halos group sites linked by distances up to √5 cells.
They estimate proximity only and carry no lineage information.

**Insert copy** saves the specimen if needed. Its offset applies in a
24 × 12 target with eight water units per cell. Try a second ring at
offset (10, 0). Occupied and out-of-bounds placements preserve the draft
and target. Each insertion logs the imported water and maps local indices
to event-derived particle IDs. **Advance target** steps this session.
Reopen the Museum card and choose **Replay last insertion** to reconstruct
through the latest insertion for that card, including earlier copies and
intervening steps. Later unsaved steps are transient. The fixed pack
supports 2–32 particles per connected draft, 128 graph edges including
site records, 128 target particles and 1,024 ticks.

## Life Atlas

Open **Home → Atlas**. Start with your local Museum Life cards or choose
**Add eight examples**. Photographs, other models and incompatible extracts
are excluded. The table and map use the isolated extract on its original
grid with the original boundary. Select rows or draw a loop around points.
Overlapping points can select multiple cards. Use the table to separate
them. Filtering changes the visible selection. It leaves the fit, neighbor
pool and control pool intact.

The five descriptors are initial, mean, range and final live counts across
ticks 0–12 and mean cell changes per update. Each distance uses all five
features centered on the collection mean and divided by the population
standard deviation (one for a constant feature). Choose Euclidean or
Manhattan distance. The three maps show different pairs of axes from
the same fit. Proximity on a map alone can be misleading. The neighbor
list uses the first selected ID in sorted order. Scrub the first three
selected clips together, with neighbors filling any empty spaces.
**Open source card** returns to the anchor's Museum evidence.

**Pin** freezes the cohort and control draw locally. **Recall** loads
that fit even after the collection grows. Reopen Atlas for a fresh fit.
Select 1–32 distinct initial states. Controls are drawn uniformly without
replacement from distinct unselected states on the same grid and boundary.
Cloned states cannot fill additional slots. Insufficient controls block
creation. Set the seed before reviewing **Study this region**.

The campaign builder shows the paired source IDs before creation. The new
project stores the fit, excluded IDs, seed, projection and matched pairs
in `atlas/selection.json`. This includes local identifiers and descriptors
for the fitting set. Review them before sharing a project. The journal
binds the selection digest and full source IDs to the generated recipes.
Approve the standard Studio run prompt or leave the project queued.

Each member runs for 48 ticks under periodic and fixed-zero boundaries.
Choose **Atlas results** in the project menu for per-pair live counts
and selected-minus-random differences by boundary. Incomplete pairs
retain their status without a difference. This is exploratory sampling
from the same collection used for selection. It provides no independent
validation or population-level uncertainty estimate.

## Trace inspector

Open **Home → Traces**. The first two tabs have a **Run example** button that runs
a bundled CPU example in temporary storage. Opening existing evidence is
read-only.

**Particles** runs the [periodic seam and fixed-wall examples](particles.md#particle-recipes)
or opens a local particle recipe. Select an ID and scrub through the recorded
ticks. The orange trail follows that ID for up to 32 transitions, skipping
jumps across periodic boundaries. The pair count belongs to the update
starting at the displayed tick. A rejected input leaves the last good
trajectory available.

**Recursive worlds** reads a [SUB10 checkpoint](recursive.md) folder
containing `state.bin` and `report.json`. Studio checks the digest,
allocation cohorts and ordered links against the versioned growth law.
Expand a slot to reveal its children. Slot and allocation generation
identify a node. A reference to an ancestor ends in a cycle marker.
A second path to a known node ends in a shared marker. Activate either
marker to jump to its original occurrence. Equal-looking leaves can have
different identities. The row budget counts markers and collapsed rows.
Changing it rebuilds the tree from the root. Expand a row only when all
its immediate children fit.

**Causal events** opens the SQLite path returned by `biosphere project
record`. Choose a tick and zero-based event index. Follow a solid arrow
by double-clicking the event at its other end. The example starts at a
blocked rewrite. Read arrows count recorded inputs and rival arrows
identify arbitration winners. Multiple links to the same event share a
label. Event IDs and raw records are available below the diagram.

The viewer checks the primary stream against its opening digest on each
query. Reopen after a recording resumes. It shows up to twelve distinct
inputs and twelve consumers, with counts for additional links. Dashed
arrows mark a checkpoint boundary or an unresolved producer. Notices
distinguish fixed-zero reads, initial state, missing links in births-only
recordings, intentionally omitted ticks, interrupted writes and storage
truncation. A missing consumer beyond a cutoff is unknown. These are
computational dependencies. The view does not establish intervention
effects or combine the primary and counterfactual streams.

**Symbolic terms** runs a [SUB12 model](symbolic.md) or verifies a saved
project attempt against its input. Choose a reduction to inspect the
selected occurrence before and after the change. Expand either tree to
see which node IDs repeat at different paths.

### Mesh and volume

Open **Home → Traces → Mesh and volume**. Drag to orbit the orthographic
camera or change yaw and pitch with the spin boxes. Click to inspect.
For keyboard inspection focus the canvas, move the crosshair with the
arrows and press Space. Shift moves eight logical pixels per keypress.
A plane seen edge-on has no unique pick. Rotate it into view.
Camera, selection and clipping never write to the source file.

**Labeled cube** opens the installed [4 × 4 × 4 fixture](../examples/volume.json).
Each corner label gives its low (0) or high (1) side along X, Y and Z.
Choose one axis and a zero-based slice index. The viewer draws one
orthogonal slice through voxel centers. The color range spans the
entire file. A pink cross marks a missing value. The cell at XYZ
(1, 2, 3) has ID 57 and value 57 on all three views. At Z index 3,
its slice depth in world coordinates is 1.5.

**Open scene** reads a JSON file up to 16 MiB. For a scalar volume,
supply exactly the fields below.

```json
{
  "schema": "biosphere.volume.v1",
  "shape": [2, 2, 2],
  "origin": [-1, -1, -1],
  "spacing": [1, 1, 1],
  "units": "density",
  "values": [0, 1, null, 3, 4, 5, 6, 7]
}
```

Vectors are in XYZ order. Origin is the minimum outer corner. Spacing
is positive and uniform per axis. The flat array uses X fastest, so
the ID is `x + nx * (y + ny * z)`. Use null for missing values and
include at least one finite scalar. Each dimension is limited to 128,
the product to 262,144, and the spacing ratio to one million. Exact
internal boundaries select the higher index. The upper outer boundary
is excluded.

**Pinned sheet** runs the installed [SUB11 example](mesh.md) locally.
Opening a mesh model likewise computes a CPU reference result. Opening
an attempt's `result/report.json` instead requires an exact replay
against the embedded model, including the pass history and failure masks.
This checks consistency. The project journal supplies independent
artifact identity.

The planar mesh sits at Z zero. Change **Clip X** or **Clip Y** to keep
the lower portion of its extent. At 100% the complete mesh is visible.
Gold segments indicate oriented normals. A face pick reports its original
zero-based ID and weights for its three original vertices, even when
clipping leaves a quadrilateral. For coincident faces the last drawn
face wins. The default view shows the committed state. If a step failed,
**Rejected projection** shows its tentative geometry separately. Flagged
faces carry an inversion or degeneracy label. A degenerate triangle has
no usable normal or barycentric pick.
