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
| quality_diversity | Retain one champion per fixed bin across cohorts. Record replacements in ID order at each cohort and rank champions by objective. |

Adaptive searches begin with random draws. Children cycle through ranked
parents and redraw one mutable axis within its declared domain. An
identical draw moves to the next category or a distinct endpoint.
Insufficient eligible parents stops selection. Exhaustion takes
precedence at the last cohort.

Novelty and quality-diversity require a versioned descriptor and named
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
