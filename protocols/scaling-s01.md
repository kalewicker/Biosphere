# S01-001 · Spatial scaling and finite-horizon saturation

## Registration

Use the spatial chain law at 23f62f62d21e14c2a2629f84dff5eed70bd7bb7a.
Extend only the observation envelope for this benchmark. No change to
the dynamics, matching, species distribution, heat, initialization,
shuffle or P11 detector semantics. Use every clock, two survival
intervals and no burn-in. Keep the birth census at tick zero.

* Use the 32 distinct integer seeds 1101 through 1132. Each is one block
  containing all sizes and controls. Grid sides 4, 8 and 16 have 9, 36 and
  144 atoms respectively, a fixed occupied fraction of 9/16. Start both
  local and shuffled arms from identical grids at each size and seed.
* Run exactly 192 trajectories to tick 384. Read ticks 24, 48, 96, 192
  and 384 from the same trajectory. The 960 readings are repeated measures.
  Identical seeds share keyed draws across sizes but produce different
  spatial layouts. Treat only seed blocks as independent.
* One attempt per trajectory. No early success, substitution, retries or
  threshold changes. Stop launching work after a detected failure. Retain
  failed, in-flight and unstarted outcomes. An incomplete cohort, missing
  primary observation, conservation failure or detector disagreement blocks
  all decisions. Deterministic verification never increases the sample.
  Bound work by the fixed clocks, at most four workers and a 20-minute
  launch deadline. Finish already launched work. Use fresh output paths.

## Decisions

D(s,t) is the maximum level among oriented chain types confirmed through
tick t on side s. It is a cumulative record and can never decrease.
The primary estimands use only the local arm. Use an exact one-sided
binomial test for each of three tails with threshold 0.05/3 per tail.
Assume exchangeable independent seed blocks for these tests. These are
engineering criteria chosen for this panel.

1. **Spatial gain.** Compare D(16,384) with D(8,384) within each seed.
   Require a mean gain of at least 0.5 level over all 32 blocks and an
   upper-tail sign test against probability 1/2 among non-ties. All ties
   give p = 1. Failure means a material spatial gain was not established.
2. **Late growth.** Count strict gains from D(16,192) to D(16,384)
   among all 32 seeds. A gain in one in five runs is the working
   resolution. Test the count against probability 0.20. A significant
   upper tail indicates continued record growth, a significant lower
   tail indicates finite-window saturation, and otherwise the result
   is unresolved. A nonsignificant increase alone never establishes a
   ceiling. Both spatial gain and temporal saturation can hold together.

## Descriptive controls

Report the full time course by size and arm, depth histograms, strict
late gains, persistent novelty per initial atom, final bond counts,
reaction turnover and late confirmations. Report local minus shuffled
depth at the endpoint. Compare 4 × 384, 8 × 96 and 16 × 24 (side ×
ticks) at 3,456 atom-ticks each, and 8 × 384 with 16 × 96 at 13,824
atom-ticks. These are opportunity checks. They change elapsed time and
do not equalize reaction counts. Shuffling changes access to site heat
as well as molecular encounters. The controls do not alter either decision.

A positive result cannot establish indefinite growth. Each finite grid
has finite stock, and the first qualifying instance freezes its type's
level. Activity, new types, larger molecules and higher reuse levels
are distinct. Preserve the registration and report failures explicitly.
