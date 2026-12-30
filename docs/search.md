# Resumable search (DIS04)

The [example](../examples/search.json) runs eight Gray–Scott studies in
two cohorts. It maximizes mean terminal center V within fixed bins of
center U. Use an empty project directory. Preview compiles the first
cohort without submitting work.

```sh
biosphere project search campaigns/qd examples/search.json --preview
biosphere project search campaigns/qd examples/search.json
biosphere project run campaigns/qd
biosphere project advance campaigns/qd
biosphere project run campaigns/qd
biosphere project advance campaigns/qd
biosphere project status campaigns/qd
```

After interruption use `project resume` on that directory. The journal
holds the recipe, configuration, proposal lineage and decisions. Each
advance verifies prior evidence, replays the search, then commits the
new decision and any submission together. A partial cohort cannot
select parents. Repeating a terminal advance verifies and returns the
same decision. Check `stop` before launching more work. On `disk_budget`
or `admission_failed`, `next` holds unsubmitted proposals for diagnosis.
The admission check applies to each cohort and cumulative disk
reservations. Preview does not guarantee space for all future cohorts.

## Methods

All searches declare a seed, an objective to maximize, a total count
(1–1024), a cohort size and recipe override axes. Adaptive methods
require full cohorts and an explicit number of parents. Ties use the
lexicographically smaller candidate ID. Completed observations are
immutable. A repeated vector receives a new ordinal and a duplicate
reference. Native tasks also track duplicates after recipe normalization.

| Method | Proposal and selection rule |
|---|---|
| grid | Use arrays, sorted axis names and a count equal to the Cartesian product. Reject duplicate normalized studies. |
| random | Use independent named streams for linear, log and categorical axes. |
| latin | Permute and jitter one stratum per point per continuous axis over the entire design, in log space for log axes. Reject collapsed strata and duplicate normalized studies. |
| evolutionary | Rank the latest cohort by objective and replace it with children of its top parents. |
| novelty | Rank the latest cohort by mean Euclidean distance to the nearest `k` distinct other eligible IDs in the pooled prior and current cohorts. Require all k neighbors. |
| curiosity | Draw a measured target per cohort after bootstrap and mutate the nearest archived parents. |
| quality_diversity | Retain one champion per fixed bin across cohorts. Record replacements in ID order at each cohort and rank champions by objective. |

Adaptive searches begin with random draws. Children cycle through ranked
parents and redraw one mutable axis within its declared domain. An
identical draw moves to the next category or a distinct endpoint.
Insufficient eligible parents stops selection. Exhaustion takes
precedence at the last cohort.

Curiosity, novelty and quality-diversity require a versioned descriptor and named
training vectors. Min–max normalization freezes before proposal. Constant
axes are inactive. Missing active coordinates exclude the candidate.
Distances allow extrapolation. Quality-diversity uses normalized bin edges,
includes each lower edge and the final upper edge, and excludes values
outside the specified range. Search history belongs to this project. See the archive commands below.

## Feedback and restoration

The native adapter replays selected runs for Life (`live_cells`),
Gray–Scott (`center_u`, `center_v`) and ordered hypergraphs (`live_edges`).
It checks the roster and terminal sample times and reports arithmetic
means and sample standard deviations when replicated. Failed, cancelled
and stopped tasks retain costs and evidence but cannot win. Timing and
attempt identifiers can differ between runs and do not enter ranking.

The [Python interface](../discovery/search.py) accepts the example's
`search` object. Call `propose(count, context)` with a fixed JSON object,
then `observe(rows)` with candidate IDs, Boolean validity flags, named
outcomes, uncertainty, costs and evidence references. Deliveries may
overlap or arrive out of order. A conflicting delivery is rejected.
Persist `save_state()` as JSON and use `Search.restore_state(state, expected)`
with a separately retained digest to check the expected head. Replay
recomputes decisions. Use `pending()` to recover issued work still
missing feedback. See the [installed test](../tests/contract/search.py)
for interrupted execution and replay checks. These tests establish
selection behavior and make no claim of scientific improvement.

## Versioned archives (DIS05)

After the terminal advance, freeze the original quality-diversity
archive and inspect the version list.

```sh
biosphere project search-archive campaigns/qd
biosphere project status campaigns/qd
```

Copy the returned `id` into `PARENT` below. This example changes the
descriptor to terminal V and recalibrates it with two explicit reference
values. It keeps the original objective and every observed candidate.

```sh
PARENT='replace-with-the-original-archive-id'
cat > center-v.json <<'JSON'
{
  "descriptor": {
    "version": "terminal-v.v1",
    "training": {"low": {"center_v": 0}, "high": {"center_v": 0.02}}
  },
  "bins": {"center_v": [0, 0.4, 0.5, 1]},
  "model": null
}
JSON
biosphere project search-archive campaigns/qd --definition center-v.json --parent "$PARENT"
biosphere project search-archive campaigns/qd --id "$PARENT"
```

For other search methods, supply a definition without a parent to
create the first archive. The project keeps up to 32 versions.
Each read verifies the underlying observations and rebuilds the selected
archive. Identical requests reuse the committed version. Revisions start
with empty bins and reconsider all recorded results, including displaced
candidates. They cannot change parent selection or launch tasks.

Each member references its result digest and records its cell and score
or a reason for exclusion. A child lists which champion IDs entered,
left or stayed. Changes to the descriptor version, calibration, edges or
model change archive identity. The project status lists creation times
and `cohort_times_ns` indexed by the zero-based cohort on each replacement.
Timing of archive creation does not affect ties. The source digest binds
actual result receipts including attempt costs, so a separate execution
may produce different IDs even with identical winners.

Use `model: null` for direct outcomes. The optional frozen affine model
maps outcomes to active descriptor coordinates before normalization.
For example, a feature named `difference` can use the following model
with calibration and bins supplied in the corresponding feature space.

```json
{
  "version": "contrast.v1",
  "training_ids": ["reference-a", "reference-b"],
  "features": {
    "difference": {"bias": 0, "weights": {"center_u": 1, "center_v": -1}}
  }
}
```

The caller supplies the coefficients and ordered training IDs. No fitting
or executable model loading occurs. A missing input excludes that
candidate. An archive with zero champions is a valid result.

## Curiosity and learned features

Use `method` set to `curiosity` with a nonnegative `tolerance`, a
`descriptor` and at least two full cohorts. Supply named measurements
from reachable configurations as the descriptor training set. The
generic adapter validates numbers and dimensions. The caller supplies
the evidence for reachability. The [native project test](../tests/contract/search.py)
uses measured Gray–Scott endpoints from a previous cohort.

The first cohort samples randomly. After each barrier the search draws
one training ID uniformly with replacement for the next cohort. It
ranks the entire eligible archive by increasing normalized Euclidean
distance to that point, with candidate ID breaking ties. Children cycle
through the nearest parents and redraw one axis. Each proposal carries
its target. Decisions record the distance, hit or miss, improvement over
the parent and novelty relative to the nearest earlier observation.
Invalid outcomes keep their exclusion reason and consume a slot. The
next target and its parent ranking are separate from the current scores.
The terminal decision has no next target.

### Matched CPU comparison

```sh
bin=build/cpu-dev/biosphere
"$bin" project curiosity > build/curiosity.json
"$bin" project curiosity --verify build/curiosity.json
ctest --preset cpu-dev -R '^(curiosity_search|search_algorithms)$' --output-on-failure
```

The [comparison](../discovery/curiosity.py) runs periodic 16 by 16 binary
rules for 12 updates. Eight fixed calibration rules cost 24,576 site
updates once. Each paired seed then allocates 24 proposals to each
method, including the same four bootstrap configurations. Duplicates
cost the full budget. Each arm spends 73,728 site updates per seed.
Both methods face the same five sampled targets per seed. Random proposals
ignore the targets until scoring. A cohort hits when any of its four
candidates lands within distance 0.12. Random candidates have no parent,
so parent-relative progress is undefined.

| Paired seed | Curiosity hits | Random hits |
| --- | ---: | ---: |
| 41 | 1/5 | 2/5 |
| 73 | 2/5 | 1/5 |
| 101 | 2/5 | 0/5 |

These three paired searches share an initial grid and calibration set.
They test reproducibility and budget accounting. They provide little
evidence about performance on other targets or worlds.

### Feature and appearance checks

The input is a binary mask at every tick. At ticks 1–4 and 12, measure
the changed fraction of the union of successive masks and the fraction
of live sites' four orthogonal neighbors that are live. Use zero for
empty denominators and truncate to integer thousandths. Each of the
two learned projections weights the eight early values by their centered
cross-products with one terminal statistic, scaled by calibration count.
The report freezes training IDs, preprocessing, weights and model digest.
The descriptor scales the projections by calibration ranges. The archive
uses four bins per axis and records out-of-range exclusions. Selection
can still measure distances outside the calibrated box.

An independent structural check uses the E07 rotation and reflection
classes of eight-neighbor masks around live centers. Pool all types from
the calibration rule with birth mask 8 and survival mask 12 as the
reference. The MET06 ledger requires a new type to persist for two further
observations. This diagnostic stays outside the selection context so
adding it cannot change mutation addresses. Recoloring the foreground,
changing the background and rotating the reference produce distinct
pixel hashes, identical features and no confirmed structural innovation.
A target hit alone establishes no functional novelty. Verification
regenerates trajectories with Python and replays the decisions and
archives without launching the CPU worker.

## Stopping and auditing search

Use `biosphere project stop-search PROJECT` for a permanent operator
stop on a registered native search. The journal cancels queued and held
studies atomically. Already admitted attempts drain under their original
limits. If the scheduler was interrupted, use `project resume` to reconcile
them. Once they finish, `project advance` records the final cohort with
cancelled candidates retained and no further proposals. Repeating either
stop or final review is safe. For a temporary break use `project pause`.

In `project status`, `search_budget` records the original worker time
ceiling for each submitted task, derived from planned runs, retry caps
and timeouts. Finished native attempts contribute measured milliseconds,
including failures. Pending work and missing timing receipts retain the
unresolved balance. Cancelling unstarted work releases its time hold.
The per-task disk reservation stays in the project admission ledger.
`attempt_bytes` measures the attempt directory at finish, including
checkpoints and logs. Use `project storage` for current whole-project
occupancy. For remote lease accounting see [E11](../protocols/distributed-e11.md#campaign-budgets-and-permanent-stop).
