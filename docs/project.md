# Campaign projects

Use one project directory to schedule multiple studies and follow-ups on a
single POSIX host. The CMake build and installation include the adapters and
their reference inputs. Put Python 3.10+ on PATH. Only submit trusted manifests
and executables. An external study runs local code with your permissions.

See [operator review and bounded actions](controller.md) for checkpoint retention
and reviewed continuations from recorded Life studies.

## Try the mixed project

With the build directory on PATH, run these commands from the checkout.

```sh
biosphere project plan examples/project.json
biosphere project submit campaigns/lab examples/project.json
biosphere project run campaigns/lab
biosphere project inspect campaigns/lab mixed/external
cat campaigns/lab/reports/summary.md
```

An installed copy includes the same manifest under
`share/biosphere/examples/project.json`. The example submits Life, an
external seed-square worker, a matched Life intervention, observation of its
three branches, Gray–Scott and an ordered hypergraph. Seed 2 deliberately
crashes on its first attempt. Inspect should show three completed runs and
four attempts. The failed attempt stays in the record.

`submit` commits the entire batch without starting workers. Its name is the
idempotency key within this project. An identical resubmission returns current
status. A changed submission needs a new name. Each task has a qualified name
such as `mixed/life`. To follow up later, save this as `follow.json` and run
`biosphere project plan follow.json --project campaigns/lab`, then submit and
run against the same directory.

```json
{
  "version": 1,
  "name": "follow",
  "limits": {"slots": 2, "host_mib": 768, "device_mib": 0, "disk_mib": 512},
  "tasks": [
    {"id": "continue", "kind": "restore", "source": "mixed/life", "step": 12},
    {"id": "observe", "kind": "observe", "source": "continue"},
    {"id": "selection", "kind": "discovery", "priority": 2}
  ]
}
```

The [Python client](python-client.md) exposes the project runtime and standalone recipes. Run this example from
the same build and Python version used for submission.

```python
from runtime.project import Project

lab = Project("campaigns/lab", "build/cpu-dev")
print(lab.status()["tasks"]["mixed/life"]["state"])
print(lab.inspect("mixed/external")["attempts"][0]["report"]["runs"])
lab.report(rebuild=True)
```

## Offline project lifecycle

Start in a new directory with the CLI on PATH. A first submission
can still create a project directly.

```sh
biosphere project create campaigns/lab --name "Boundary study"
biosphere project open campaigns/lab
biosphere project submit campaigns/lab examples/project.json
biosphere project duplicate campaigns/lab campaigns/second --name "Second study"
biosphere project rename campaigns/second "Alternate analysis"
biosphere project archive campaigns/second
biosphere project open campaigns/second
biosphere project unarchive campaigns/second
```

`open` returns a stable project ID, display name, archive flag, source,
journal head and task and attempt counts. An empty project has no
resource limits until the first submission. A legacy project gets its
first identity on opening or editing its metadata. The metadata lives in
a separate SQLite table. Rename changes the display name only. Archive
marks a project for filtering in listings. It keeps the files in place
and does not pause jobs or prevent explicit access.

Use [project export and history](offline.md#export) for a read-only archive with original reports and pinned files.

`duplicate` takes the scheduler lease and a journal transaction. It
backs up SQLite, copies ordinary files and checks recorded result
digests before publishing to a new directory. The new project starts
unarchived with its own ID and the original ID and journal head as its
source. Task, campaign, attempt and experiment IDs remain intact.
The copies can then diverge. A copied attempt is the same historical
observation and contributes no independent replicate.

Use an idle project with no unfinished running attempts. Recover a
crashed run before copying. Choose a fresh destination outside the
project, with space for a full copy. Symbolic links and special files
in the copied content are rejected. External workers, plugins and build
dependencies remain external. A file manager copy preserves the original
ID, so use `duplicate` for a distinct project. The desktop Recents list,
collision handling for manual copies and portable plugin bundling remain
separate work.

Python callers can use `Project.create(name)`, `open()`, `duplicate(path, name)`,
`rename(name)`, `archive()` and `archive(False)` on a project instance.
Existing studies use the same scheduler and verification paths. Queued
work still requires its pinned runtime. Keep the matching build when
upgrading.

## Manifest contract

Use [extension discovery](extensions.md) for optional project-local C and Python providers. Discovery and planning can run trusted code.

A v1 manifest contains a name, fixed project limits and an ordered list of
1–1024 tasks. Use letters, numbers, underscores, dots or hyphens in names,
starting with a letter or number. A task requires `id` and `kind`. Use a
preceding local ID or an existing qualified project name for `source` and
for each dependency in `after`. The scheduler waits for all `after` entries
to complete. Failed prerequisites block descendants. Restore and observe
can also consume a resource-stopped source with verified evidence.

| Kind | Inputs | Execution and evidence |
| --- | --- | --- |
| study | `recipe`, plus `engine` for external only | Optional [overrides](recipes.md) for ordinary study recipes. Native dry run and locked per-seed runner. Use `seed-square` for the packaged fixture or an executable path for a batch adapter. |
| study | `recipe` and `plugin` | [Python engine](project-engines.md) or [native engine and observer](extensions.md) with checkpointed integer series. Planning runs trusted plugin code. |
| study | `recipe` and `plugin.observers` | [Composable SDK study](composition.md) with named measurements, optional initialization, interventions and controller memory |
| fork | `source`, `plan` | Life control, sham and edit from the selected checkpoint. The engine checks the cell precondition at execution. |
| fork | `source`, `plan` | [Environment control, sham and treatment](environment-forks.md) from a joint checkpoint with exact outcome comparisons |
| factorial | `recipe`, `plugin.environment`, `plan` | [2×2 experiments](factorial.md) with four matched cells per founder, a sham, prespecified subgroups and confirmation |
| replicate | `recipe`, `plugin.environment`, `plan` | [Replicated environment experiments](replication.md) with 2–12 founder pairs, repeated edits and exact randomization inference |
| restore | `source`, `step` | New continuation. Built-in engines and both plugin profiles accept `"latest"`. A growth child can raise `edge_cap`. |
| observe | `source` | E06 observations from recorded native outputs including Life forks |
| evaluate | `input` | E06 histogram series such as `examples/histograms.json` |
| discovery | — | E07 fixed search, controls and selection archive |
| study | `recipe` and `plugin.environment` | [Multiple SDK engines](environments.md), typed links, [budgeted flows and nested assemblies](open-systems.md), joint checkpoints |
| coupled | — | E08 six resource accounting arms |
| neural | — | E09 five learning arms and eight founders |
| specimens | — | E10 detector and field assays |
| distributed | — | E11 CPU queue, local enrolled worker and receipt verification |

Paths resolve relative to the manifest. Submission freezes the recipe, edit
or series bytes in the journal. Input size is limited to 4 MiB per file and
16 MiB total per submission. Workers, adapter code, Python version and
reference fixtures are fingerprinted and checked again at launch. Keep the
matching build available for queued work. The standard E07–E11 profiles use
their original frozen protocols. SSH enrollment, heterogeneous E11 campaigns,
portable exchange, SDK migration and endurance qualification retain their
dedicated tools.

## Size a proposed study

Use [project power](power.md) on a single paired or factorial manifest to compare founder allocations, account for missing runs and export a proposed design before submission. Use [project calibrate and validate-power](calibration.md) to resample verified pilot records and check a forecast after execution. Use [project sequence and advance](sequential.md) for a fixed-budget pilot with multiple reviews. An optional [allocation policy](allocation.md) selects the next batch by expected net value. Use [project portfolio](portfolio.md) to compare multiple exploratory questions with a shared budget.

## Admission and controls

Each running workflow occupies one slot. Higher integer `priority` goes first
(default 0, range −1000 to 1000). Ties follow submission and manifest order.
Ready work may pass a task that does not fit. Tasks sharing a source serialize
access, as do tasks using the same accelerator backend. Native recipes supply
host and accelerator reservations. CPU tasks consume zero device memory.
The default host reservation for the reference workflows and external batch
adapter is 128 MiB. Disk reservations start at 16 MiB per attempt.
[Level 2 studies](external-progress.md) also reserve space for progress journals.
[Levels 3–5](external-state.md) add checkpoint storage and child restores. Native
projections include snapshot, checkpoint and decision storage. See
[storage limits and recovery](storage.md) for defaults and optional limits. Increase `host_mib` or
`disk_mib` on a task for larger workloads.

The project reserves disk for all allowed attempts at submission, including
prior batches. Reservations persist after cancellation. Dispatch also checks
filesystem free space. These are admission estimates. They do not enforce
process memory or filesystem quotas, measure peak usage, or coordinate
independent project directories. Native wall-time limits still apply.

| Command after `biosphere project` | Behavior |
| --- | --- |
| `status DIR` | Read committed task states, IDs, reservations and missing prerequisites during execution |
| `storage DIR` | Measure attempt files, remaining reservations, free space and protection thresholds |
| `inspect DIR NAME` | Read the planned logical runs, attempt paths and verified workflow reports |
| `run DIR [--limit N] [--interactive]` | Drain ready work in the foreground. [Interactive mode](studio.md#interactive-workers) starts newly dispatched native workers paused. |
| `controls DIR` | Query safe points, pending requests and sealed command receipts. Use `--worker`, `--revision`, `--tick` and `--action` to control one worker. |
| `pause DIR` | Stop new launches at workflow boundaries. Active jobs finish. |
| `resume DIR [--limit N]` | Clear pause, reconcile interrupted attempts and drain ready work |
| `cancel DIR NAME` | Cancel a queued or held task |
| `retry DIR NAME ATTEMPT_ID` | Queue a fresh attempt for the latest eligible failure, retaining its predecessor |
| `report DIR` | Verify published evidence and rebuild project views |
| `journal DIR` | Read verified project events including captured inputs and checksums |
| `progress DIR TASK` | Show the latest external observation for each engine attempt without stopping the task |
| `reindex DIR` | Also rebuild native and external study catalogs and reports from individual records |

The [Studio queue](studio.md#experiment-queue) uses journaled `hold` and
`release` events for per-task admission. Every task event in a batch
shares a batch digest. SQLite commits the complete batch together.
A held task remains pending until released or cancelled. A project
resume leaves individual holds intact.

Use `Project.control("pause")`, `control("cancel", name)`,
`control("retry", name, attempt_id)` or `run(resume=True)` from Python.
CLI drain commands return 0 for all completed, 1 if any work remains
incomplete, stopped, cancelled or failed, and 2 on command errors.

## Recovery and interpretation

One scheduler holds an exclusive project lease. A launched adapter inherits
it and runs in a separate session. If the scheduler dies, wait for its
surviving adapters to release the lease before running again. Status may show
running until reconciliation. A drain exits when no more tasks are ready.
There is no background daemon.

For a new child after a native failure, submit a `restore` task with
`"step": "latest"` and the parent as `source`. The scheduler permits this
when the parent has a verified common step. Leave the failed parent out of
`after`, which requires success. A completed child leaves the parent
failed and the project drain exit code at 1. The [recovery guide](../protocols/checkpoint-recovery.md)
describes paired selection, lineage and limits.

Recovery of an interrupted scheduler reuses the workflow attempt ID. Native and external studies
reconcile the original lock, completed results and untouched jobs. An
interrupted native attempt consumes its ordinal. The external recipe governs
crash retries. Discovery resumes its committed event prefix. Other profiles
verify a published output or record failure if publication did not finish.
An explicit task `max_attempts` of 2–8 permits manual retries (default 1).
Once a study lock exists, its own retry policy applies. Discovery and the
worker queue always own their scientific retries.

Back up the entire project, particularly `journal.sqlite` and `attempts/`.
The journal checks event order and the recorded head. Attempt directories
hold input, stdout, stderr and the original result tree. The experiment
digest identifies the study or protocol and source lineage. Each submission
gets a fresh campaign ID. Job and workflow attempt IDs include campaign
identity and distinguish repeated experiments. Original engine campaign,
run and attempt IDs remain in their reports.

The replaceable `catalog.sqlite`, `reports/summary.json` and
`reports/summary.md` identify their journal snapshot. Check its head against
status after concurrent submissions. Reindexing verifies file digests and
reconstructs native reports without rerunning workers. Research exports
remain required evidence. A missing or changed committed file fails
verification. The journal and digests detect accidental changes within a
trusted local project. They provide no independent signature or backup.

For example, open the catalog with SQLite and count accepted engine attempts
by workflow. Keep series, founders, trials and detector assays separate when
using the `runs` table. They have different experimental units.

```sql
SELECT tasks.name, COUNT(*) AS attempts, SUM(r.selected) AS accepted
FROM tasks JOIN run_attempts AS r ON tasks.selected = r.attempt
GROUP BY tasks.name;
```

See the [project contract](../tests/contract/project.py) for disconnect,
admission, retry, later branching, tamper detection and reconstruction tests.

## Consolidated reporting

Run `biosphere project report DIR` and open `DIR/reports/summary.md`.
The project report combines all submissions at one journal head. Use
`biosphere project reindex DIR` to reconstruct missing native reports and
the project catalog from intact evidence.

The task table includes workflow-specific units such as founder pairs,
detectors and distributed scenes. The separate task history tracks
coordinator retries and recoveries. The logical run table covers studies,
restores, forks, replicated experiments and factorial designs. A repeated
study in another task keeps its own denominator.

* Planned runs equal completed, censored, failed, pending and unstarted
  runs combined. Pending here means started without a final outcome.
  The native JSON field `pending` also includes unstarted runs.
* Censored runs reached a resource stop such as edge capacity or an explicit pause. The report
  links their observed prefix and marks the planned endpoint missing.
  A writer failure remains a failure. A successful quiescent run remains
  completed. This classification makes no assumption about independence
  of censoring from experimental outcomes.
* A run retried after a crash counts once under its final outcome and
  once in the retried column. Failed attempts include those followed by
  a successful retry. Invalid output is a subset of failed runs.
* Queued, cancelled and blocked tasks with a known roster and no attempts
  contribute unstarted runs. Tasks awaiting expansion or lacking a verified
  report after launch are listed separately and excluded from run totals.

Each engine attempt has a stable ID. Follow the result, prefix or record
links and the [CSV and Parquet ranges](evidence.md) to inspect the evidence.
The coordinator checks the file inventory, report digest, selected attempt,
run counts and link targets before replacing the report. The
[mixed-outcome test](../tests/contract/reporting.py) opens every citation,
checks digests against SQLite, reconciles missing samples and rebuilds the
report offline. Standalone campaign reports also list observation ranges.

## Paired interventions

A Life cell edit, Life region edit or environment fork launches a matched
control, sham and treatment from one parent checkpoint. Life calls the
treated arm `intervention`. The control continues unchanged. The sham
processes the edit without applying it. The comparison checks the control
against the parent and the sham against the control.

Before admission and recovery the scheduler checks the selected parent
attempt, evidence inventory, report and requested checkpoint. Life also
requires the requested treatment and seed. Inspect `project status DIR` for
`waiting_for`, `blocked_arms` and any `block_reason`. A blocked launch uses
no attempt. An interrupted fork keeps its existing attempt until recovery.
A downstream observer waits for the fork.

If a parent report alone is missing, use `biosphere project reindex DIR`.
Missing or changed underlying evidence prevents report publication. Restore
the exact original files before running again. A different seed, treatment
or checkpoint requires a separate plan.

Project reports count `blocked_runs` as a subset of unstarted intervention
runs. The planned denominator includes all three arms before launch.
Within replicated and factorial studies, a failed source leaves its three
or five children unstarted. Each child records the source run ID in
`blocked_by`. A withheld confirmation cohort stays unstarted and is counted
separately from children blocked by a failed source. Incomplete sets cannot
produce a paired inference or confirmation.

## Bounded campaign designs

Use [project search](search.md) for resumable cohorts and adaptive selection.
For a single submission, `latin` takes the same settings as `random` with
continuous axes only. It visits each stratum once per axis.

A project manifest can replace its explicit task list with a finite
`design`. The [Gray–Scott example](../examples/design.json) samples six
points. It uses a separate search seed from the recipe's simulation seeds.

```sh
biosphere project plan examples/design.json
biosphere project submit campaigns/search examples/design.json
biosphere project run campaigns/search --limit 2
biosphere project resume campaigns/search
```

The limited run exits with code 1 while tasks remain. Resume reads the
submitted plan from the project journal. It skips completed work and
uses the existing attempt recovery policy for interrupted work. The
original recipe and design files can be offline after submission. Keep
the pinned runtime, worker and any external program available.

For a grid, replace the example's `design` with this object. Increase
the project's disk budget to 1024 MiB for the larger reservation.

```json
{
  "method": "grid",
  "recipe": "gray-scott.yaml",
  "axes": {
    "/model/parameters/width": [9, 11, 13],
    "/model/parameters/height": [7, 8, 9, 10],
    "/model/parameters/feed": [0.02, 0.03]
  }
}
```

The planner orders axes by JSON Pointer and preserves each list's order.
The final axis varies fastest. This design yields 24 study tasks before
the recipe expands treatments and simulation seeds. Repeated axis values
and duplicate compiled studies fail grid validation.

Random designs require `count` and a nonnegative 31-bit `seed`. Each
axis uses a separate [search stream](../protocols/rng-v1.md) addressed
by pointer, distribution and proposal ordinal. Categorical values use
uniform draws with replacement. Linear and log axes interpolate a
uniform draw on the original or natural-log scale. Log bounds must be
positive. Use categorical lists for integer settings. A repeated random
study keeps its ordinal and references the first occurrence through
`proposal.duplicate_of`. Repeated inputs with the same simulation seed
do not supply independent replications.

Both methods allow 1–128 axes and at most 1024 points. Each point uses
the same captured recipe bytes, existing [override validation](recipes.md)
and project resource limits. The journal records the search definition,
realized overrides, ordinal, normalized study identity and reservations.
The planner validates the whole batch before admission. No adaptive
selection or automatic renewal runs as part of this design.
