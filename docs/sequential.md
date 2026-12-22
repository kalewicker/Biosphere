# Sequential pilot expansion

Use a sequence to decide whether to spend another batch of pilot work
on a [robust design](robust.md). Fix the batches, target pool, endpoint,
assumptions, budgets and review schedule before seeing outcomes. By default,
the adaptive choice is how many batches to run in the declared order.
Add an [allocation policy](allocation.md) to select among batches by
expected information gain and cost. The instructions below describe
the fixed-order default.
**Success means a held-out design qualifies for export.** The workflow
makes no interim claims about treatment efficacy.

## Try the preflight

From a CPU development build, choose a new directory.

```sh
b=build/cpu-dev/biosphere
e=sdk/templates/open-water
p=build/example-sequence
$b project sequence "$p" "$e/sequence.json"
$b project status "$p"
```

The [example](../sdk/templates/open-water/sequence.json) retains the
80% target from the six-founder [stress test](robust.md). It permits
two six-founder pilot batches at 294 ticks each. Even twelve valid blocks
would give a lower completion limit for the six-founder target of only
(0.025 / 2)^(6/12) ≈ 11.18%. That is the best the completion check could
certify with this budget. The sequence records `futility` at review zero
and queues no work. This result says nothing about the actual chance
of completing an experiment.

## Register a protocol

| Field | Meaning |
| --- | --- |
| `pilot` | Single paired or factorial project manifest containing the first batch |
| `additional_designs` | One to fifteen ordered design files replacing the first manifest's task plan, for two to sixteen total batches |
| `max_pilot_ticks` | Cap on the sum of all scheduled pilot trajectories, including sources and shams |
| `target` | Separate single-task manifest containing the largest prospective held-out pool |
| `assumptions` | [Power settings](power.md) including `stress_probability`, `target_power` and the held-out study's own `max_ticks` |

Configuration paths resolve relative to the sequence file. Manifest
references retain their normal base directory. Use trusted providers.
Keep all inputs and the same build available for review. Registration
compiles the plans, checks the full pilot disk and tick budgets, checks
protocol compatibility and rejects reused founder IDs or configurations
across all batches and the entire target pool. Pilot and target budgets
are separate. The held-out study runs in a separate project.

## Run one batch at a time

Only when the decision is `continue`, run the queued batch and review
its sealed evidence. Use a fresh export directory at each review.

```sh
$b project run "$p"
$b project advance "$p" --export build/review-01
$b project status "$p"
```

`sequence` and `advance` can queue work. Only `run` executes it.
The scheduler preserves its usual recovery and free-space checks. A
reported failed task can make `run` exit 1. Inspect the task and use
`advance` for terminal batches with intact evidence, including reported
failures. Pending work must finish first. Cancelled tasks or missing
sealed evidence prevent further expansion. No replacements are drawn.

| Decision | Action |
| --- | --- |
| `continue` | One more batch is queued. `earliest_possible` reports the first potentially sufficient review and its additional founders and ticks under optimistic assumptions |
| `success` | Stop. Inspect the exported `power.json` and `project.json` before submitting the held-out design separately |
| `futility` | Stop early. Even ideal remaining outcomes cannot clear the registered completion and feasibility checks |
| `unresolved` | Stop. All batches have been charged and no design qualified |

The journal records each decision and next submission atomically.
`project status` shows the registration and `looks` history. Each review
recompiles the inputs and rechecks the cumulative [pilot evidence](calibration.md).
An ordinary submission cannot append work to this project. A standalone
`power --pilot` search rejects sequential receipts to prevent dropping the
review adjustment. Repeating a terminal review verifies the decision and
can regenerate the export without adding a review. When no directional
estimate is available, the journal records the reason and no power report
is exported. When a search runs and fails to qualify, only the power report
is exported. The selected forecast carries the registration digest, review
number, maximum reviews and source tasks into held-out validation.

## Decision rules and limitations

For L prespecified batch ends and S strata, each review uses a one-sided
binomial completion limit at 0.025/(L × S) per stratum. Monte Carlo error
gets 0.025/L per review, divided across that review's full search as in
[robust planning](robust.md). A union bound covers those two error sources
across the fixed schedule, including when the sequence stops early.
No unused allowance is reassigned. Stress models and pilot omissions
remain sensitivity checks. Population power, model error and repeated
registrations are outside these guarantees.

Every planned block counts toward completion and every reviewed batch
costs its full scheduled ticks, even after a failed source or blocked
confirmation cohort. Effect resampling requires two valid founders per
stratum and a common nonzero pilot direction. A missing estimate cannot
qualify. Before allocating further work, the planner keeps prior losses,
assumes all remaining founders succeed and calculates the best completion
lower bound for each remaining review across affordable target sizes
with sufficient exact-test resolution. Ignoring simulation error and
assuming perfect conditional power makes this an optimistic ceiling on
admission. Passing this screen does not imply eventual success.

The [installed regression](../tests/contract/sequential.py) exercises
a two-batch export at a separate 2% software-test threshold and early
stopping after a failed source at 8%. These thresholds exercise control
flow only. Neither changes the public example or recommends a research
target.
