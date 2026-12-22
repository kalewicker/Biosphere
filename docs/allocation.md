# Adaptive pilot allocation and value of information

Use an optional `allocation` policy in a [sequential project](sequential.md)
to choose **which batch to run next**. Biosphere compares the expected
reduction in estimation error with the cost of each batch. The existing
[robust admission rule](robust.md) still decides whether a held-out study
qualifies. The value calculation alone cannot authorize a study.

## Inspect a decision

```sh
b=build/cpu-dev/biosphere
p=build/allocation-example
$b project sequence "$p" sdk/templates/open-water/allocation.json
$b project status "$p"
```

The [example](../sdk/templates/open-water/allocation.json) puts three
disjoint batches of 6, 3 and 6 founders in competition for 588 ticks.
The pilot manifest supplies the first candidate and the template for
the others. Any candidate can run first. They share the protocol, endpoint
and provider bindings. All founders are separate from the target pool.

| Batch | Ticks | Expected gain | Gain per tick | Net value | Best admission ceiling |
| --- | ---: | ---: | ---: | ---: | ---: |
| pilot01 | 294 | 0.11611 | 0.000395 | 0.11023 | 6.45% |
| pilot02 | 147 | 0.08472 | 0.000576 | 0.08178 | 2.59% |
| pilot03 | 294 | 0.11611 | 0.000395 | 0.11023 | 6.45% |

The short batch has the highest gain per tick. The longer batches have
greater net value. All three fail the 80% feasibility screen, so the
example records `futility` without running a trajectory. The ceilings
measure what the conservative rule could certify within budget. They
are not estimates of true power.

For a `continue` decision, use `project run` and then `project advance`
as in the sequential guide. Inspect `looks` in `project status` for the
history. The journal records the updated model, gains by stratum,
blocked candidates, ticks and disk charged, and the selected task.
Each review uses cumulative verified pilot data. Skipped batches stay
available until the budget or a stopping rule excludes them.

## Choose the policy before registration

| Field | Interpretation |
| --- | --- |
| `effect_scale` | Positive reference size in units of the target founder contrast. Divides observed effects before computing squared loss |
| `effect_weight` | Weight from 0 to 1 on estimating the normalized mean effect. The remaining weight applies to completion probability |
| `tick_price` | Nonnegative cost of one scheduled simulation tick in the same units as the weighted loss |
| `measurements` | Optional hypothetical comparison of independent readings, described below |

The example uses scale 1, equal weights and a price of 0.00002. These
are illustrative preferences. A scale change alters both the normalized
observations and the prior in physical units. Choose these inputs for
the scientific decision before collecting data.

For each candidate, the planner searches affordable subsets containing
that candidate and the batches already run. It keeps recorded losses and
assumes perfect future completion and conditional power. A candidate
is blocked if no such path could meet the target, or it would exceed
the remaining tick or disk budget. The full menu can exceed either cap.
Every proposed batch must still pass individual project checks.

Among eligible candidates the planner maximizes
`net = evsi − ticks × tick_price`. Ties favor fewer ticks, then less disk, then task key.
If the best net value is nonpositive, `low_value` stops the sequence.
If nothing fits, the outcome is `unresolved`. If affordable choices
all fail the optimistic screen, it is `futility`. A qualifying design
takes precedence and ends the sequence with `success`. This is a
one-batch decision rule. It can miss a valuable combination of batches
whose individual gains are small.

## How expected value is calculated

The expected value of sample information (EVSI) is the reduction in
posterior expected squared error from observing one batch, with the
posterior mean used as the estimate. The calculation is analytic.

- Model founder validity with an independent uniform Beta(1,1) prior in
  each stratum. After observing valid and failed blocks, add their counts
  to the two parameters a and b. For n new attempts the gain is the
  current probability variance times n/(a+b+n). A failed parent counts
  as one lost founder. An entirely blocked confirmation cohort supplies
  no observations here. The admission screen still charges every planned
  block as usual.
- Model normalized valid contrasts with a Dirichlet process prior of
  mass two, base mean zero and base variance one. Only these moments
  enter the calculation. Add one unit of mass at each observed contrast.
  For total mass m the mean's variance is the updated base variance
  divided by m+1. Multiply that by k/(m+k) for k new valid founders,
  averaging over the beta-binomial predictive distribution of k.
- For factorial designs, confirmation contributes only if all discovery
  founders are valid. Condition on that event when calculating additional
  information from confirmation. Average the weighted gains equally
  over baseline strata. Moderation uses the underlying contrast in each
  stratum. This loss targets separate stratum estimates. It does not
  directly optimize the probability of a significant interaction.

The model assumes exchangeability within strata and independent validity
and valid-effect distributions. It cannot predict individual founders
from their settings. Identically sized batches with identical stratum
and cohort counts have equal expected gain under those assumptions.

## Repeated reviews and measurements

For adaptive selection, `review_bound` counts all nonempty affordable
subsets, including ones eventually skipped. Each subset uses a canonical
pool of founder records. The two error budgets of 0.025 are each divided
by this count before applying the existing stratum and simulation
corrections. The example allows at most two reviews, but six different
subsets could be observed. The forecast preserves both counts and the
allocation policy. This union bound can be conservative for large menus.
The original fixed order applies when `allocation` is absent.

Optional `measurements` settings supply nonnegative `founder_sd` and
`arm_sd` with positive total variance, integer `ticks_per_read` and
`max_reads` from 2 to 64. The first read is included in scheduled work.
For r independent reads per treatment cell, contrast variance is
`founder_sd² + multiplier × arm_sd² / r`. The multiplier is 2 for paired
differences, 1 for factorial main effects and 4 for the interaction.
Extra reads cost ticks for every planned founder and treatment cell.
The table maximizes expected valid founders divided by contrast variance
and ticks, within remaining ticks. This is a separate precision diagnostic.
It never changes the queued batch. Deterministic replays and neighboring
simulation ticks do not provide independent repeat measurements.

### A change in allocation with the same observed mean

Consider six valid paired founders, the example weights and scale, a
price of 0.000035 per tick and a synthetic 1% target that leaves both
options eligible. If all six contrasts equal 1, the three-founder
batch has net value 0.00244 versus 0.00185 for six. With contrasts
−2, −1, 0, 2, 3 and 4 the observed mean still equals 1. The greater
spread makes the six-founder batch more valuable, 0.07810 versus 0.04990
for three. This illustrates a choice under a specified loss function.

The [installed regression](../tests/contract/allocation.py) verifies
out-of-order execution and held-out export at a separate 2% software
fixture threshold. It also checks decisions under different observed
variances, blocked confirmation, cost stops and registration changes.
