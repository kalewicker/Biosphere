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
The library contains paths, private notes, journal digests and observation
positions. Deleting it loses that local context.

- **Open a world** opens an existing project folder. For a legacy
  project, assign its identity once with `biosphere project open PROJECT`.
- **Bring a simulator** takes a trusted external study YAML and executable.
  **Build an experiment** takes an existing project manifest.
- **Create project** on a sample card queues Life, Gray–Scott or ordered
  rewrites in a new directory. The illustrations are schematic. The memory
  numbers are per-run limits from the recipes.
- Choose **Project actions → Run queued tasks** to confirm execution.
  This starts a detached scheduler with the same installation. Only run
  projects and programs you trust. Closing Studio leaves work running.
  The CLI remains available for scheduling, recovery and reports.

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
client and verifies completion. Integrated spatial viewers are the next
laboratory milestone.
