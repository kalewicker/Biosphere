# Operator review and bounded actions (DIS06)

The project controller evaluates a fixed set of CPU Life studies using
[DIS03](regimes.md). It can retain a verified checkpoint or queue a
restore. It operates on recorded evidence after the cohort finishes.
A restore repeats the remaining portion of the original study from a
declared step. It does not extend the horizon or edit the parent.

## Review a continuation

The [example study](../examples/controller-life.yaml) records a stationary
block under two boundary conditions. The [policy](../examples/controller.json)
checks the first 20 states of each run. Both treatments are exploratory
in this fixture. The policy must be registered before any target starts.

```sh
biosphere project submit campaigns/block examples/controller-project.json
biosphere project controller campaigns/block --policy examples/controller.json
```

Review the preview, including treatment roles, model and study IDs,
cost ceilings and allowed operations. Copy the returned `grant.id` into
the next command. Any change to the policy, code identity or journal head
invalidates that preview.

```sh
biosphere project controller campaigns/block --policy examples/controller.json --authorize GRANT_ID
biosphere project run campaigns/block
biosphere project controller campaigns/block --decide
```

Review the returned decision's `id`, `findings`, `step`, `cost` and
`reasons`. In this example the restore reserves two trials, 240 aggregate
run seconds and 16 MiB. To accept, substitute the decision ID below.
To decline, use `--reject DECISION_ID` instead and skip the second run.

```sh
biosphere project controller campaigns/block --approve DECISION_ID
biosphere project run campaigns/block
biosphere project status campaigns/block
```

## Authority and accounting

| Mode | Effect of a decision |
|---|---|
| observe | Record a hypothetical action and the checks. No pin, reservation or queued task. |
| recommend | Record an eligible proposal as pending. Approval recomputes the evidence and checks current capacity. Rejection closes the proposal. |
| act | Issue an eligible action directly within the registered policy. |

The local project owner is the operator. The digest identifies exactly
what was reviewed. It is public and provides no authentication. Protect
project write access accordingly. A series or an evaluator's `authorized`
field cannot grant permission. Manual project commands remain available
to the operator. A project accepts one grant. Use a new project for a
different policy. Sequential and search campaigns retain their own
selection procedures.

Each target binds a task to its exact job and roster. Declare every
treatment role. A single control, sham, validation or random reserve
protects the entire task. Confirmatory studies and explicit locks block
both operations. The operator supplies role and calibration declarations.
Only mark `calibrated` true for a checked detector and recording protocol.
The example is a deterministic fixture.

All targets must reach a terminal state before selection. Decisions run
in sorted task-key order. A failed or cancelled source, missing checkpoint
or unverifiable recording yields a refusal. The controller verifies
source files and invokes native replay. Only observations through the
registered step enter the detector. Require a checkpoint and retained
snapshot at every tick, including zero. The controller checks exact
full-grid equality for frozen states or exact recurrence at the specified
lag for periodic states. Every selected run must confirm. The detector
uses the default warm-up, entry and exit durations. The implementation
bounds inputs to 64 targets, 64 runs per target, 4,096 ticks and 32 MiB
of projected frames per target.

`checkpoint` copies the selected states and manifests into the project
journal. Use `biosphere project controller campaigns/block --snapshot DECISION_ID`
to inspect the pinned bytes in hexadecimal with their original hashes.
`propose_continuation` queues one restore for all runs of the target.
The decision and its effect commit in one SQLite transaction. Repeating
`--decide` returns the recorded outcomes. A second approval cannot issue
another child.

The budget covers controller actions, additional logical trials, disk
reservations and aggregate run seconds including native retry allowances.
The controller charges upper bounds at issue and keeps them charged even
if work fails or is cancelled. These are conservative allocations. Actual
execution times remain in attempt records. Existing project storage,
memory, worker limits and native timeouts still apply. The elapsed limit
is a wall-clock deadline for issuing actions and starting queued children.
It does not interrupt an already started attempt.

Use `biosphere project controller campaigns/block --revoke` to end the
grant permanently and cancel queued or held controller children. Existing
pins, running work, recoveries and manually submitted tasks remain intact.
Pausing the project also blocks new actions. The journal preserves the
grant, reviews, refusals, spending and decision IDs.

Run the [installed contract](../tests/contract/controller.py) with
`ctest --preset cpu-dev -R '^project_controller$' --output-on-failure`.
