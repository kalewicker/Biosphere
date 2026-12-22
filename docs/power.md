# Plan sample sizes and experimental costs

Use `biosphere project power` to size a single [paired](replication.md)
or [factorial](factorial.md) task before submission. Supply a manifest
containing the largest founder pool you are willing to use and a separate
file of prospective assumptions. The planner validates providers, simulates
endpoint contrasts and checks admission costs. It never submits the project
or advances the experimental trajectories. Use trusted providers because
planning can execute their code.

## Try the installed example

After building the CPU preset, choose a fresh output directory.

```sh
prefix="$PWD/build/power-install"
cmake --install build/cpu-dev --prefix "$prefix"
export PATH="$prefix/bin:$PATH"
example="$prefix/share/biosphere/sdk-templates/open-water"
biosphere project power "$example/power-project.json" "$example/power.json" \
  --export build/proposal
biosphere project plan build/proposal/project.json
```

The [manifest](../sdk/templates/open-water/power-project.json) uses a
[pool](../sdk/templates/open-water/pool.json) of 12 founders in each of
two cohorts. The [assumptions](../sdk/templates/open-water/power.json)
target the interaction between two valve toggles. They are hypothetical
inputs for a software demonstration. They were not estimated from a pilot.

The example compares 25 allocations and recommends 10 founders per cohort,
five in each baseline group. Its 120 planned runs require 1,420 global
ticks, 320 MiB of host reservation and 306 MiB of disk reservation. Under
the stress scenario, 500 of 512 simulations meet the directional
confirmation rule given complete data. With a hypothetical 0.1% independent
loss probability per run, the chance of completing all 120 runs is about
88.7%. The resulting power estimate is 86.6% and its simultaneous lower
bound is about 79.0%, above the 75% planning target.

Inspect `recommended` and `candidates` in the JSON result. A null
recommendation is a valid planning result. Review `cost.blocked` for
resource constraints and each scenario's `meets_target` for statistical
constraints. The complete candidate list includes over-budget sizes.
No thresholds are changed to produce a recommendation.

Without `--export` the report goes to standard output. With it, Biosphere
creates a new directory and writes `power.json`. If a design qualifies it
also writes `project.json`, `design.json` and `recipe.json`. The exported
manifest refers to the original providers by absolute path. Keep them
available and check the implementation and selected study hashes before
submission. The planner recompiles the proposed design under the original
limits and checks its provider bindings, run count and storage estimates.

## Set assumptions before viewing outcomes

Choose a scientifically meaningful effect in the predeclared endpoint's
units. Use independent pilot evidence or a justified range for uncertainty.
By default the planner reads no campaign outcomes. Add [a verified pilot](calibration.md) with `--pilot` for empirical resampling. A paired scenario can use this
format with the installed `replicated.json` manifest.

```json
{
  "seed": 713,
  "trials": 4096,
  "term": "paired",
  "target_power": 0.8,
  "max_ticks": 600,
  "scenarios": {
    "alternative": {
      "means": -1,
      "founder_sd": 0.35,
      "measurement_sd": 0.15,
      "missing_per_run": 0.001
    }
  }
}
```

| Field | Meaning |
| --- | --- |
| `seed` | Simulation seed from 0 to 2⁶³−1. The experiment's own seed controls sampling order and execution slots |
| `trials` | 64–8,192 simulated studies per allocation and scenario |
| `term` | `paired`, `A`, `B`, `AB` or a factorial term with the suffix `_moderation` |
| `target_power` | Required lower bound in every scenario, from 0.000001 through 1 |
| `max_ticks` | Maximum sum of global exchange ticks over all planned trajectories |
| `scenarios` | Up to four named alternatives. At least one without a pilot. All must qualify |
| `stress_probability` | Optional with `--pilot`. Enables [robust selection](robust.md) for a specified probability of zero or reversed effects |
| `means` | Paired treatment minus control, or two maps `low` and `high` each specifying mean A, B and AB contrasts. AB is the full difference of differences |
| `founder_sd` | Between-founder standard deviation of each true contrast within its group |
| `measurement_sd` | Residual standard deviation of a single arm's endpoint, after window averaging |
| `missing_per_run` | Independent probability in [0,1] that a required trajectory fails or is missing |

Means can have up to six decimal places. Means and standard deviations are
bounded in magnitude by one million. The target effect must be nonzero,
with consistent direction across cohorts within a scenario. For moderation
the target is the high-minus-low difference. Specify other contrasts too
because their tests participate in Holm adjustment.

## What the optimizer can change

- A paired search considers 2 through the supplied number of founders
  (maximum 12). Each founder retains a source, control, treatment and sham.
- Factorial discovery and confirmation are sized separately within their
  existing pools. Each stratum retains at least two founders. Marginal
  effects and interactions keep the original stratum proportions so the
  target population weights stay fixed. For moderation the search includes
  unequal allocations because the two group means always have weights
  +1 and −1. Each founder retains the source, four cells and sham.
- Founder selection takes a reproducible prefix ordered by a digest of
  the design seed, cohort and founder ID within each stratum. Changing
  the simulation seed cannot reshuffle the founder pool. The planner keeps
  the original endpoint, intervention schedules and assignment rule.

Qualifying designs must fit the manifest's host and disk limits, projected
checkpoint writer protection and tick budget. The full pool can exceed
those budgets. Costs include each source through the horizon and each
branch from the checkpoint through the horizon. A global tick is a work
proxy. Wall time, current free space, existing project reservations and
actual peak memory remain outside this estimate. Startup, checkpoint and
recovery overheads are excluded from tick counts.

The planner minimizes ticks, then reserved disk, then favors the larger
worst-case lower bound. Canonical allocation order breaks remaining ties.
This optimizes within the supplied candidates only.

## Power and uncertainty

The Gaussian simulation models independent normal founder deviations and independent
normal measurement errors for each cell endpoint. Cell noise contributes
standard deviation `sqrt(2) × measurement_sd` to paired differences,
`measurement_sd` to either factorial main effect and `2 × measurement_sd`
to AB. The orthogonal factorial contrasts have independent measurement
errors under these assumptions. Variances add. Contrasts are rounded to
millionths of an endpoint unit before counting exact two-sided tails.

The planner counts all sign flips and fixed-size group permutations using
subset sums. It applies the runtime's six-test Holm rule separately to
both factorial cohorts. A simulated success requires rejection for the
target in the assumed direction in every required cohort. The paired
test uses 0.05. Structural impossibility and zero-noise scenarios can
be evaluated exactly. Otherwise the estimate uses deterministic random
streams separated by cohort and allocation, with draws shared across
scenarios. Conditional power is multiplied by
`(1 − missing_per_run) ^ planned_runs` because inference requires complete
evidence, including all source and sham runs.

For K allocation–scenario combinations and T simulations, the simultaneous
95% Monte Carlo radius is `sqrt(log(2K / 0.05) / (2T))` by Hoeffding's
inequality and a union bound. The planner clips conditional bounds to
[0,1] and scales them by completion probability. Exact cases use zero
simulation radius. A design must clear the target on its **lower bound**
in every scenario. This accounts for the search within one invocation.
It does not account for repeated searches or uncertainty in the inputs.

The result is model-based planning evidence. Correlated failures, dependent
founders, heavy tails, varying variances, simulation dynamics and unmodeled
checkpoint aliasing can all change realized power. The inferential
assumptions in the [factorial guide](factorial.md#read-the-estimates)
still apply. The [contract test](../tests/contract/power.py) checks tail
counts against the execution runtime, a closed-form Gaussian example,
resource exclusions and recompilation of the selected manifest.
