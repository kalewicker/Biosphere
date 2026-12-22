# Robust design under pilot uncertainty

Use this option when a small [pilot](calibration.md) could make an
allocation look more reliable than it is. Choose a stress probability
before examining held-out outcomes. Keep the original target, endpoint,
pool and resource limits fixed.

## Reproduce the six-founder check

After the pilot and calibration steps in the [example](calibration.md),
use the [robust settings](../sdk/templates/open-water/robust.json).

```sh
b=build/cpu-dev/biosphere
e=sdk/templates/open-water
$b project power "$e/validation-project.json" "$e/robust.json" \
  --pilot build/pilot.json --export build/robust
```

Adding `"stress_probability": 0.1` to the power settings enables all
checks. It requires a verified pilot and a number strictly between
0 and 0.5. The example uses a hypothetical 10% chance of a changed
effect per new founder. The upper limit keeps the expected direction
of the reversal model defined and aligned with the pilot. Omitting
the field retains the original [power planner](power.md).

The example produces only `power.json`. None of the five candidate sizes
meets the 80% target. For six founders the report shows the following.

| Check | Result |
| --- | ---: |
| Conditional success using the observed contrasts | 512/512 |
| Conditional success after any single founder omission | 512/512 |
| Conditional success with zero effects injected | 283/512 |
| Conditional success with whole effects reversed | 283/512 |
| Lower limit for completing one founder block | 54.07% |
| Lower limit for completing all six | 2.50% |
| Worst lower bound after simulation margin and completion | 1.15% |

All six pilot effects have the same sign. Omitting one cannot expose
an unseen zero. With six draws, one zero or one opposite sign prevents
directional rejection at 0.05. Under either stress model the exact
conditional success probability is therefore 0.9⁶, about 53.14%.
The two simulations use the same shock draws. This retrospective
regression reproduces a known weakness of the fixture. It supplies
no independent estimate of how often real studies will succeed.

## Read the sensitivity report

1. The planner holds the full pilot's direction fixed in each cohort.
   It resamples the original data and every leave-one-valid-founder-out
   distribution within strata. It retains whole factorial vectors.
   A zero or reversed target mean after omission disqualifies the
   allocation. An omission removes one effect vector from the conditional
   model. The completion calculation always uses the entire pilot.
2. For every distribution the planner evaluates the observed, zero and
   reversed modes separately. Independently for each simulated founder,
   a shock replaces the entire contrast vector with zero or negates it.
   Baseline strata stay fixed. The same assignment of shocks is used
   across modes and omissions to help comparisons. Discovery and
   confirmation have separate streams and must both pass.
3. In `sensitivity.omission_groups`, IDs grouped together have identical
   vectors in the same stratum. Each represents a separate equivalent
   deletion. Within each candidate's `sensitivity.modes`, the array
   `omission_conditional_power` follows that order. `unstable_groups`
   lists zero-based indices assigned zero credit for direction changes.
   `worst.omitted_alternatives` is empty when the full pilot is worst
   or tied for worst.
4. The planner takes the smallest lower bound across these checks and
   every additional Gaussian scenario. The existing budget checks and
   cost ordering apply. Qualifying exports freeze the selected assessment,
   settings, assumptions digest and decision threshold with the forecast.
   Held-out Brier scores use the original empirical point forecast.
   The conservative lower bound is a selection criterion.

## Statistical scope

The planner reserves 0.025 error probability for completion and 0.025
for simulation error. In each of S strata it inverts the one-sided
binomial tail at 0.025/S using the number of valid founders out of
**all planned founders**, including blocked confirmations. Counting a
blocked founder as a loss is conservative under an independent latent
completion model with a fixed pilot roster. For six successes in six
attempts the lower limit solves p⁶ = 0.025. The completion bound for a
candidate multiplies the stratum limits raised to their required counts
across all cohorts. A small pilot with no failures can still give a very
low bound for a large future study. For the six-founder example, even
with perfect conditional power and zero simulation error, a failure-free
pilot of size m must have 0.025^(6/m) ≥ 0.8. That requires at least 100
independent pilot blocks. This is a necessary condition for that completion
check alone. Under the 10% zero-effect model, even a perfectly known
completion rate of 1 cannot bring six-founder power to 80%.

For G allocations, D distinct single-deletion distributions and A
additional Gaussian scenarios, K = G × (3 × (1 + D) + A). The simultaneous
Monte Carlo margin for T trials is sqrt(log(2K / 0.025) / (2T)).
Each simulated conditional success rate loses that margin, clipped at
zero, before multiplication by the completion lower bound. Gaussian
scenarios retain their own missing-run assumptions and exact-case rules.

These error budgets cover the binomial completion limits and Monte Carlo
error under the specified models. **The resulting minimum is a sensitivity
bound over the tested alternatives.** It gives no general 95% guarantee
on real-world power. The stress rate is supplied by the researcher.
Omissions cannot cover arbitrary shifts in effect distributions, correlated
outages across founders, selective pilot inclusion or repeated searches.
When a design fails, report the limiting check and seek independent
evidence before revising the protocol. For planned interim reviews, use
[sequential pilot expansion](sequential.md) to allocate the error budget
across reviews before collecting any pilot outcomes.
