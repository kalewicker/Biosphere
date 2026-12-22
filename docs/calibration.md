# Calibrate a design and check its forecast

Use a completed pilot to estimate variation and failure patterns before
[planning sample sizes](power.md). Reserve separate founders for validation.
Choose the pilot tasks, held-out pool, endpoint, target term, scenarios,
budget and decision rule before inspecting validation outcomes.

## Reproduce the open-water example

From the repository root with a CPU development build, use fresh paths.
The two run commands execute 24 trajectories each. Planning simulates
contrasts without advancing any trajectories.

```sh
b=build/cpu-dev/biosphere
e=sdk/templates/open-water
$b project submit build/pilot "$e/replicated.json"
$b project run build/pilot
$b project calibrate build/pilot replicated/valve --export build/pilot.json
$b project power "$e/validation-project.json" "$e/empirical.json" \
  --pilot build/pilot.json --export build/forecast
$b project submit build/validation build/forecast/project.json
$b project run build/validation
$b project validate-power build/validation holdout/valve
```

Inspect `power.json` before submission. Only a qualifying design produces
`project.json`. The [example settings](../sdk/templates/open-water/empirical.json)
use an empty `scenarios` object. With `--pilot`, the empirical scenario
is mandatory and up to four named Gaussian stress scenarios may be added.
Every scenario must meet the same lower-bound requirement.
See [robust design](robust.md) for founder omissions, zero and reversed
effects and conservative completion limits.

### A forecast that misses

All six pilot effects are negative. Their mean is −0.624 and sample
standard deviation is 0.172. A six-founder bootstrap sample must therefore
contain six negative effects. All 512 simulations reject in the predicted
direction and the fitted probability of completion is 1.

The [held-out founders](../sdk/templates/open-water/validation-founders.json)
produce five negative effects and one zero. Their mean of −0.524 falls
inside the simulated interval of approximately [−0.714, −0.481]. The zero
lies outside the pilot range and doubles the number of equally extreme
sign assignments. The exact two-sided p-value is 4/64 = 0.0625, above
0.05. Completion scores perfectly, while the success forecast receives
the worst possible squared error of 1. The [regression test](../tests/contract/calibration.py)
preserves this miss. This deterministic example demonstrates a limitation
of small pilots. A single validation result cannot establish calibration
across studies.

## What enters the model

- `project calibrate PROJECT TASK [TASK ...]` accepts 1–16 terminal
  single-attempt paired or factorial tasks with sealed evidence, including
  reported failures. It checks journal records, evidence and report hashes,
  planned run IDs and exact contrasts recomputed from the endpoint window.
  Keep the pilot project available. The receipt includes its absolute
  path and source identifiers. Planning rebuilds the receipt and compares
  its digest. Treat receipts and exported paths as local data.
- The recipe apart from the varied node, provider bindings, endpoint,
  schedules and moderator must match. Founder IDs, configuration digests
  and restored checkpoint digests must be distinct across pilots. The
  full prospective pool must use fresh IDs and configurations. Validation
  checks checkpoint reuse when restored states become available.
  Review source implementation hashes and machine differences before
  pooling. Distinct inputs alone do not establish independence.
- Each stratum needs at least two valid founders for planning. The report
  includes the sample standard deviation and its implied standard error
  of the mean under independent sampling. `temporal_rms_sd` is the square
  root of the mean within-founder sample variance of tick contrasts.
  It includes dynamics. Without independent repeat measurements,
  `measurement_sd` is null. A deterministic sham checks matching.
- Paired studies resample whole differences with replacement. Factorial
  studies pool pilot cohorts within each baseline stratum and draw A, B
  and AB together. This preserves dependence among the tests. Discovery
  and confirmation use separate seeded streams. Exact rational ties,
  sign flips, fixed-size subgroup permutations and six-test Holm adjustment
  follow the execution rules. A zero target mean has no forecast direction.
- Failure patterns group all failed or blocked arms of one founder.
  Completion multiplies the observed valid fraction in each stratum
  raised to its planned founder count across cohorts. A failed parent
  and its three blocked branches count as one lost pair. A wholly blocked
  confirmation cohort stays in run counts without contributing exposure.
  Effects are conditional on complete blocks. This model assumes independent
  blocks and exchangeability within strata. Shared machine outages across
  founders, selective missingness and unseen failures can bias results.
- Time and immutable evidence bytes per founder come from completed
  studies. Recovered attempts contribute no timing estimate. Forecasts
  scale these rates linearly and retain nulls when unavailable. Disk and
  memory reservations and tick limits still govern admission.

## Interpret the score

The export binds the empirical forecast to the selected study and
implementation. Submission checks its digest and records it in the project
journal. Scoring reads that recorded forecast and checked outcomes.
Digests detect changes relative to recorded inputs. They provide no
external custody or protection against an author replacing a forecast
and recomputing its digest before submission.

`success` requires completion and rejection in the forecast direction
in every required phase. A reported incomplete study counts as unsuccessful
and incomplete phases have null estimates. Each Brier score is the squared
difference between the predicted probability and the observed 0 or 1.
Errors use observed minus predicted. Coverage uses the central 95% of
simulated complete-study estimates, trimming floor(trials/40) at each end.
`outside_support` counts founder contrasts beyond the pilot range within
their own stratum, using the underlying effect for moderation.

The simultaneous Monte Carlo bounds in [power planning](power.md) account
for search and simulation error conditional on the pilot. They exclude
pilot estimation uncertainty. Review the sign counts and warnings and
specify sensitivity scenarios for plausible outcomes missing from the pilot.
