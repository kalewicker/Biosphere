# Counterfactual attribution in Life

Which earlier cell values change a particular outcome if flipped? Start
with one observed Life update and choose an earlier tick. Biosphere uses
the [dependency graph](provenance.md) to select candidates, then reruns
the native CPU rule to measure the effect of each edit. The outcome is
the binary value at the **same site and tick** across runs. A different
birth identity alone does not count as a changed value.

For a whole pattern, see [object attribution](object-attribution.md). It measures final presence, track continuity and structural recovery.

## Reproduce a joint effect

Use fresh paths with the built binaries on PATH. Reuse the Life campaign
if it already exists.

```sh
biosphere run examples/life.yaml campaigns/life
biosphere project trace campaigns/life --run torus --export build/torus.json
biosphere project attribute build/torus.json 1312 --at 12 --pairs \
    --preview --export build/plan.json
plan=$(python3 -c 'import json; print(json.load(open("build/plan.json"))["plan_sha256"])')
biosphere project attribute build/torus.json 1312 --at 12 --pairs \
    --expect-plan "$plan" --export build/effects.json
```

In the 11 by 9 torus example, event 1312 is site 25 at tick 13
(13 × 99 + 25). It is dead at tick 12 with one live neighbor, site 37.
The backward slice contains nine candidate cells at tick 12. The plan
specifies nine individual edits, 36 simultaneous pairs, 45 matched shams
and one shared unmodified replay.

**No single flip changes the outcome. Exactly 28 pairs make the site live.**
Of those, 21 add two live neighbors, giving the dead site three neighbors
and causing a birth. The other seven turn on the center and one neighbor,
so the edited center survives with two neighbors. The same endpoint
can arise by either mechanism. See the [contract test](../tests/contract/attribution.py)
for the exact sets and an E05 trajectory comparison.

## Choose targets

* Supply an event ID or zero-based trace index. Only a Life update can
  be the outcome. Use the index from the specific trace being queried.
* `--at T` places the edit **after** tick T and before the next update.
  The initial grid is tick zero. The diagnostic reconstructs the entire
  grid from the trace, including journal writes at T. It refuses a later
  journal edit through the outcome because that would require a policy
  for replaying an intervention under changed preconditions.
* By default each site whose current write belongs to the outcome's
  backward slice is tested. `--live-only` restricts tests to removals.
  Alternatively, `--sites 13 14` tests an explicit subset in row-major
  coordinates. The report binds sites to producer event IDs and any
  existing lifetime identities.
* `--pairs` adds every unordered pair among the selected sites. Both
  changes take effect on the same grid. There is no intermediate update.
* A plan may contain at most 128 tests, each with a sham and an edit,
  plus the shared control. Oversized requests fail before replay. The
  [trace limits](provenance.md) also apply. A preview performs no replays.
  Its optional digest check binds the trace, native worker, endpoint,
  tick and selected tests.

## Interpret the report

The control must reproduce every grid byte from the edit tick through
the target tick. A sham writes the recorded values at exactly the sites
to be flipped. Its entire trajectory must match the control. Worker
failure or a failed check aborts the comparison. The command never
silently removes failed arms or retries with different targets.

Each result includes the edits, edited trajectory digest, outcome value
and signed difference from control. `different_ticks` lists every tick
when the target site differed, including the intervention tick.
`grid_hamming` counts differing sites across the entire grid at each tick.
The output distinguishes three cases.

| Status | Target site through the outcome tick |
|---|---|
| `changed` | Different at the endpoint |
| `recovered` | Different at least once, equal at the endpoint |
| `unchanged` | Equal throughout the observed window |

For example, run `biosphere project attribute build/torus.json 1324 --at 12 --sites 37`.
Removing cell 37 changes it immediately. It would have died at tick 13
anyway, so the site recovers agreement. Other cells can still differ.

`minimal_flips` contains every tested set that changes the endpoint
while no proper subset does. This includes an effective singleton and
a pair only when both singleton effects are zero. The pair interaction
is the joint delta minus the two individual deltas. A nonzero interaction
can also arise when two effective edits cancel or saturate.

With `--export`, the complete report goes to a new JSON file and stdout
omits the per-test results. Without it the full report goes to stdout.
The source trace and campaign stay unchanged. A trajectory digest covers
the concatenated row-major grid bytes, with no checkpoint headers.

These are deterministic effects conditional on one history, edit time,
rule and endpoint. They do not establish necessity across other histories
or rule out effects of larger combinations. Repeated deterministic arms
serve as controls. Population inference requires independent sampling.
