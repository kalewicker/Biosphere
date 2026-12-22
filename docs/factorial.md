# Factorial interventions and heterogeneous effects

Use a `factorial` task to ask whether one intervention changes the effect
of another and whether those effects differ by an initial condition.
Each founder contributes all four combinations of two binary factors.
The unit for inference is the founder. There is one endpoint, one
predeclared baseline grouping rule and a separate confirmation cohort.

## Run the installed example

Use a fresh installation prefix and project directory after the CPU build.
Use trusted providers only. Planning and running can execute their code.

```sh
prefix="$PWD/build/factorial-install"
cmake --install build/cpu-dev --prefix "$prefix"
export PATH="$prefix/bin:$PATH"
example="$prefix/share/biosphere/sdk-templates/open-water"
biosphere project plan "$example/factorial.json"
biosphere project submit campaigns/timing "$example/factorial.json"
biosphere project run campaigns/timing
biosphere project inspect campaigns/timing factorial/timing
```

The [project](../sdk/templates/open-water/factorial.json) uses the
[water environment](open-systems.md). The [design](../sdk/templates/open-water/factors.json)
assigns an extra valve toggle at tick 6 to factor A and another at tick 10
to B. The endpoint is the fast pump's mean tank stock over ticks 10–16.
The moderator is initial outlet stock, split at four units.

| Cell | Extra intervention after restoring tick 5 |
| --- | --- |
| `00` | Neither toggle |
| `10` | Tick 6 only |
| `01` | Tick 10 only |
| `11` | Both toggles |

Both cohorts in this example give an interaction of `21/20` tank units.
The interaction averages `8/7` in the low group and `67/70` in the high
group, a high-minus-low difference of `-13/70`. The adjusted interaction
p-value is `3/4`. No effect passes confirmation.

This small fixture exercises the software. It deliberately varies reserve
while repeating outlet levels in the two cohorts. With four founders per
cohort even the smallest attainable sign-flip p-value is `1/8`. None of
the six tests can clear the first Holm threshold of `1/120`. Matching
numerical effects across these fixtures provides no population evidence.

## Plan before examining outcomes

Use the same `recipe` and `plugin.environment` as an environment study.
A task with `kind` set to `factorial` takes a `plan` path relative to the
manifest. Its design is limited to 128 KiB when encoded. Submission fixes
the design, providers, assignments, run identities and storage reservation.

| Design field | Meaning |
| --- | --- |
| `node` | Instance whose recipe configuration is replaced for each founder |
| `cohorts` | Two maps named `discovery` and `confirmation`, each with 4–12 founder IDs and full configurations. All IDs and configurations must be distinct across both cohorts |
| `moderator` | An integer configuration `field` on the founder node and an integer `threshold`. Values at or above the threshold belong to the high group. Each cohort needs at least two founders per group |
| `seed` | Integer from 0 to 2⁶³−1 for assigning factor levels to execution slots |
| `step` | A recorded joint checkpoint before either intervention |
| `factors` | Entries `A` and `B`, each with a [fork edit](environment-forks.md#write-a-plan) and 1–16 strictly increasing `ticks`. The two schedules must be disjoint. Both node actions and flow replacements are supported |
| `endpoint` | Integer series or resource stock named by `outcome`, averaged over inclusive global ticks `first` through `last`. The window starts at or after both factors' first scheduled edits |

Inspect `resolution` in the plan. It gives lower bounds on attainable
p-values and flags whether any test could start the Holm procedure.
A true `holm_can_start` allows rejection in principle. It says nothing
about power for a particular effect. Choose independent founders, a
moderator meaningful before treatment and a seed independently of results.
Distinct configuration and state hashes alone cannot establish independence.

Use [project power](power.md) to compare discovery, confirmation and subgroup allocations under explicit effect and loss assumptions.

## Matching and confirmation

The local CPU scheduler runs six trajectories per founder in one slot.
It first records a source study. Within each founder the two low bits of
the digest of `["factorial-order.v1", seed, cohort, founder]` flip the
A and B labels of the four ordered slots. Each slot starts from the same
checkpoint. A separate sham evaluates both schedules and discards the
edits. Only the four factorial cells enter the estimates.

Control and sham must replay the source. Cells must agree through the tick
before their first differing action, including periods when they share an
earlier intervention. Equal input states must give equal candidates for
the same action. The ordinary inventory and cumulative budget checks apply.

The runtime saves discovery results before launching confirmation.
A complete discovery cohort always proceeds, including when no test
rejects. All six tests run again on the reserved cohort with the same
endpoint and grouping rule. The cohorts are analyzed separately. This is
an execution boundary within one local study. Configurations are visible
and validated during planning. There is no external custody or blinding.

A missing run, duplicate checkpoint, failed edit or matching discrepancy
withholds the affected cohort's analysis. A failed discovery leaves all
confirmation runs unstarted. An incomplete confirmation preserves the
discovery analysis. Both fail the task and leave `confirmed` null. An
empty list means both cohorts finished and no effect passed. Rerun
`biosphere project run` after interruption to recover the same attempt.
Sealed cohort results must match on replay.

## Read the estimates

Inspect `attempts[0].report.cohorts`. Each block records the assignment,
checkpoint, stratum, cell endpoints, four simple effects and three
factorial contrasts. For example, the effect of A with B off is
`Y10 - Y00`. With B on it is `Y11 - Y01`. Each founder has equal weight.

| Term | Founder contrast |
| --- | --- |
| A | `((Y10 - Y00) + (Y11 - Y01)) / 2` |
| B | `((Y01 - Y00) + (Y11 - Y10)) / 2` |
| AB | `Y11 - Y10 - Y01 + Y00` |

For each term the report gives its mean, range and sign counts.
The corresponding `_moderation` term compares the mean contrast in
the high group with the mean in the low group. These differences describe
effect heterogeneity. The baseline grouping variable is observational.
The comparison cannot establish that changing it causes the difference.

For A, B and AB, the runtime enumerates all founder sign flips of the
contrast and counts absolute means at least as extreme as observed.
Validity requires independent sign symmetry under the tested null.
For a main effect the randomized level flips support this under a sharp
null of no effect at either level of the other factor. For an interaction,
a sufficient model under the null is additive effects constant across
execution slots within each founder. A zero mean alone is insufficient.
The [constant-shift intervals](replication.md#read-the-inference) are
pointwise and assume a common additive shift.

For moderation, the runtime enumerates every grouping at the original
stratum sizes and compares absolute mean gaps, including ties.
Interpreting these p-values requires exchangeability of founder contrasts
across strata under the null. Arbitrary differences in distributions can
invalidate a test interpreted only as a comparison of means.

The runtime applies Holm adjustment across the six two-sided tests in each
cohort at 0.05. A term enters `confirmed` only when both adjusted p-values
pass and the estimates have the same nonzero sign. This rule covers the
declared family within a study. It does not correct for searching across
multiple designs or endpoints.

The project catalog indexes `factorial_blocks` and `factorial_tests` as
well as run evidence. The [contract test](../tests/contract/factorial.py)
reconstructs effects from individual exchanges and checks enumeration,
adjustment, interrupted recovery, blocked confirmation and offline reindexing.
