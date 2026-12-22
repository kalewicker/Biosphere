# Replicated causal experiments

Use a `replicate` task to measure the effect of a scheduled intervention
across 2–12 founder configurations in a local CPU [environment](environments.md).
Each founder contributes **one paired difference**. Repeated measurements
within a run, the initial study and the sham contribute no extra replicates.

For two factors, an interaction and a baseline subgroup comparison, use
[a factorial experiment](factorial.md).

Use [prospective power analysis](power.md) to choose the founder count under a compute budget.

## Run a six-founder example

After a CPU build, use a fresh installation prefix and project directory.
Only use trusted providers. Planning and execution run their code.

```sh
prefix="$PWD/build/replication-install"
cmake --install build/cpu-dev --prefix "$prefix"
export PATH="$prefix/bin:$PATH"
example="$prefix/share/biosphere/sdk-templates/open-water"
biosphere project plan "$example/replicated.json"
biosphere project submit campaigns/replicated "$example/replicated.json"
biosphere project run campaigns/replicated
biosphere project inspect campaigns/replicated replicated/valve
```

The [manifest](../sdk/templates/open-water/replicated.json) uses the same
reservoir and pumps as the [single checkpoint forks](environment-forks.md).
The [design](../sdk/templates/open-water/design.json) varies initial reserve
and outlet stock. At the tick-5 checkpoint each founder branches into a
control, treatment and sham. Treatment toggles the valve at ticks 6 and 12.
The endpoint is the mean fast-pump tank stock over ticks 10–16 inclusive.

The example produces 24 runs and six paired differences. All six are
negative. The mean difference is `-9355/14994` tank units. Two of 64
assignments are at least as extreme under the sharp null. The inverted
95% constant-shift interval is `[-5/7, -2/7]`. This is a deterministic
software fixture with deliberately chosen initial stocks. It establishes
neither a common effect across configurations nor generalization to a
population of founders.

## Specify the design before launch

Use the same `recipe` and `plugin.environment` as a study. Set `kind` to
`replicate` and supply a `plan` path relative to the manifest. Submission
freezes the following inputs and the assignment list.

| Field | Contract |
| --- | --- |
| `node` | Instance whose engine configuration varies across founders |
| `founders` | Map of 2–12 unique names to distinct full configurations replacing that node's recipe configuration |
| `seed` | Integer from 0 to 2⁶³−1 for allocating the two paired slots |
| `step` | Recorded global checkpoint before the horizon |
| `ticks` | 1–16 strictly increasing global ticks after the checkpoint |
| `edit` | One [nested action or replacement flow amount](environment-forks.md#write-a-plan) repeated at every listed tick |
| `endpoint` | One `outcome` and integer `first` and `last` defining an inclusive window from the first edit or later through the horizon |

Choose a named integer series or resource stock. For a final value, set
both window bounds to the final tick. The effect covers the entire
schedule, including feedback. Separate designs are needed to isolate
individual pulses. The encoded design is limited to 128 KiB.

Choose the founder sampling rule, endpoint and timing independently of
results. For a randomized study draw and record the allocation seed before
examining any outcomes. Provider randomness must be part of the founder
configuration or checkpoint. The allocation seed controls execution slots
only. Distinct configurations and checkpoint hashes cannot demonstrate
independent sampling. The project journal records the submitted plan
locally. It does not certify an external preregistration.

## Matching and recovery

The scheduler reserves one slot and storage for four runs per founder.
In sorted founder order, it records the full source trajectory, executes
slots A and B, then the sham. The low bit of Biosphere's canonical digest
of `["allocation.v1", seed, founder]` assigns treatment to A for 1 and B
for 0. The other slot receives control. The two slots are identical
checkpoint copies. This randomizes execution order within each pair.

Control must reproduce the source after the checkpoint. The sham evaluates
each edit and discards it. All its ordinary observations and exchanges must
match control. Treatment must agree before the first intervention. Whenever
both arms enter an edit with identical state, candidate receipts must agree.
Later candidates can differ as feedback changes the worlds. Budget, gate
and capacity checks still apply.

A failed source leaves its three branches unstarted. Other founders still
run. A failed arm, mismatch or duplicate checkpoint withholds the entire
pooled analysis and fails the task. The original denominator and available
evidence remain inspectable. Each task permits one attempt. Rerun
`biosphere project run` after interruption to resume its checkpoints and
original assignments. Replication tasks are terminal.

## Read the inference

In `attempts[0].report`, inspect `planned_pairs`, `valid_pairs`, `blocks`,
`runs` and `inference`. Each block identifies the assigned slots, source
checkpoint, endpoint values and difference, or records a failure. Artifact
paths are relative to the attempt's `result` directory. The project catalog
stores `founder_pairs`, `inference`, individual measurements, exchanges,
checkpoint hashes and gaps. Offline reindexing checks sealed artifacts.

For each founder, subtract the control window mean from the treatment
window mean. Average those differences with equal founder weight.
Biosphere uses exact rational arithmetic. For the sharp null of no effect
on any slot, it enumerates all 2ⁿ within-pair label swaps. The two-sided
p-value is the fraction with absolute mean at least as large as observed,
including ties. This calculation assumes independent fair assignments
and no interference between runs. Do not interpret it as a test of zero
average effect in the presence of arbitrary heterogeneous effects.

`constant_shift_95` inverts this same test after subtracting a proposed
common additive shift from each difference. It contains shifts with
p greater than 0.05. For fewer than six founders the smallest attainable
two-sided p exceeds 0.05, so both bounds are unbounded and encoded as null.
This interval assumes the same shift for every slot. It gives no coverage
guarantee for a population mean under heterogeneous effects.

The [contract test](../tests/contract/replication.py) recomputes endpoints
from exchange records and enumerates signs independently. It checks ties,
zero effects, interval boundaries, interrupted execution, invalid founder
sets, missing arms and offline catalog reconstruction.
