# Research templates

Copy an installed manifest into your workspace. The example below assumes
the installation's bin directory is on PATH and PREFIX points at that installation.
Use a fresh project directory for each independent study.

```sh
cp "$PREFIX/share/biosphere/examples/research/paired-null.json" study.json
biosphere project plan study.json
biosphere project submit study-project study.json
biosphere project run study-project
biosphere project inspect study-project paired-null/laws
```

Edit the copy before submission. The project embeds the design, so resuming
does not depend on the copy. These CPU examples use a periodic 16 × 16
binary lattice. Pick the question before examining results.

| Manifest | Question | Trials | Updates |
|---|---|---:|---:|
| explore.json | Which of eight rules produce diverse local patterns over ticks 5–8 on two starts? | 16 | 128 |
| paired-null.json | Does rearranging the live cells at tick 8 change survival or retained patterns by tick 24? | 34 | 464 |
| held-out.json | How do selected rules respond to flipping cell (8,8) on two unused starts? | 34 | 464 |
| full.json | Can the frozen [E07 selection study](../protocols/discovery-e07.md) be replayed? | 432 | 6,016 |

## Editing a discovery task

Omitting `design` selects the frozen E07 protocol. The other manifests
use `research-v1`. Keep all seven fields when modifying them.

* Change `master_seed` to redraw rules and grids. Choose 2–64 distinct
  `rules` and 1–255 initially live sites with `initial_live`.
* Give at least one `discovery_seeds` entry. All seed values must be integers
  in 0–2147483647. Duplicate seeds and repeated starting grids are rejected.
* For exploration alone use empty `validation_seeds`, zero `per_policy`
  and intervention `none`. Otherwise supply fresh validation seeds,
  set `per_policy` to 1–8 and choose `shuffle` or `flip`.
* Reserve two cohorts of that size plus one additional rule. The first
  cohort ranks highest by summed pattern richness. The second is sampled
  without replacement from the remaining rules. The lowest remaining score
  supplies a diagnostic comparison. Proposal order breaks score ties.
  The planner caps the design at 432 trials and 6,016 updates.

## Reading the evidence

The archive records the full policy before any validation outcome. Each
promoted rule and validation seed costs a 24-update parent plus two
16-update descendants. The intact descendant must reproduce every byte
of the parent suffix. The shuffle uses the same permutation across rules
within a seed. Uniform grids can remain unchanged. Check the recorded
`unchanged` flag before interpreting a zero difference.

The attempt's result directory contains `policy.json`, `archive.sqlite`
and `report.json`. Paired deltas sum edited minus intact outcomes over
complete pairs. Inspect missing counts alongside those sums. Incomplete
discovery leaves validation unstarted. Failed parents block both children.
The runner retains these outcomes without replacements.

These examples share starts and promotion draws. Comparing them does
not supply independent replication. Register a separate sealed study
with fresh seeds for claims chosen after inspecting these results.
