# Which interventions disrupt a persistent object?

Use a live update to select a detection in a periodic Life trace. Choose
what to preserve before comparing interventions. The same collection
of cells can keep moving as one connected component after it loses its
glider pattern. A pattern can also return after the detector loses it.

Use the [organization assay](organization.md) to test sustained recovery
and compare damage in the recorded and cleared surroundings.

## Reproduce the glider comparison

With the CPU binaries on PATH, run from the repository root. Reuse the
campaign and trace if you already created them for [cell attribution](attribution.md).

```sh
biosphere run examples/life.yaml campaigns/life
biosphere project trace campaigns/life --run torus --export build/torus.json
for detector in component glider; do
    biosphere project attribute build/torus.json 2449 --at 12 \
        --object "$detector" --members-only --pairs \
        --export "build/$detector-effects.json"
done
```

Event 2449 selects site 73 at tick 24 on the 11 by 9 grid. Supply an
event ID instead of the index when working with a different trace.
The selected object has five members at tick 12. Each run compares all
five removals and ten simultaneous pairs, each with a matched sham and
one shared unedited control. The control must reproduce every source
grid through tick 24. Each sham must reproduce the control byte for byte.

| Tick-12 removal | Component track through tick 24 | Isolated glider track |
|---|---|---|
| 37 | Continues with a different shape | Gap at tick 12 |
| 49 | Split at tick 12 | Gap at tick 12 |
| 58 | Continues with a different shape | Gap at tick 12 |
| 59 | Split at tick 12 | Gap at tick 12 |
| 60 | Gap at tick 15 | Gap at tick 12 |

Removing any member immediately breaks the exact glider template. That
outcome follows from the detection rule. Component tracking asks a
different question and accepts changed shapes. The split cases lose
unique correspondence even though cells remain alive.

## Select a measurement

The detector uses [E10](specimens-e10.md) on the trace grid.
`component` finds connected live sets with diagonal adjacency.
`glider` and `beacon` recognize translations of the four and two
reference phases respectively, with an empty one-cell margin. Reflections
and rotations outside those phase banks are excluded. Edges wrap.

| `--endpoint` | Condition for a value of one | Reference required |
|---|---|---|
| `presence` | The exact control footprint and phase occur at the target tick. | One final detection. Use this to test an earlier intervention before the pattern formed. |
| `persistence` (default) | The edited detection remains linked to the original through every frame. Its shape and position may differ. | A unique control track back to the edit tick. |
| `structure` | The linked detection also matches the control footprint and phase at the target tick. | The same unique track. A temporary shape change can recover. |

For the two tracked endpoints, each consecutive pair must overlap and
have exactly one link in each direction. The first comparison is between
the intact observation at the edit tick and the edited state at that
same tick. Any gap, split or merge ends the chain. If the **control**
itself has such a break the experiment refuses the track. Choose
`presence`, shorten the window or specify another detector in a new plan.
A beacon, for instance, can split into two components while its two-phase
template continues.

## Test formation before there is a track

The [regression fixture](../tests/contract/object_attribution.py) places
five cells at (0,0), (2,0), (2,1), (1,2) and (2,2) in the same torus.
The seed first matches the glider template at tick 1, phase 3. Select
event 100 (tick 1, site 1) in that trace and use
`--at 0 --object glider --endpoint presence --live-only`.
Removing any one of the five cells prevents that specific detection.
A persistence plan is refused because there was no matching glider at
tick zero. Presence alone cannot tell whether a pattern appears later
or elsewhere.

## Distinguish return from continuity

```sh
for endpoint in persistence presence; do
    biosphere project attribute build/torus.json 2449 --at 12 \
        --object glider --endpoint "$endpoint" --sites 34 45 --pairs \
        --export "build/$endpoint-effects.json"
done
```

Either addition alone preserves the track. Together they disrupt
detection at ticks 13 and 14. The entire grid matches the control again
from tick 15 through tick 24. The joint edit scores zero for persistence
and one for presence. The data cannot resolve the original glider's
identity across that gap.

## Choose interventions and read the report

The backward search starts at the detected sites **and their margin**.
For tracked endpoints it includes the reference path at every tick.
A neighboring empty cell can affect isolation or connectivity. In the
example, turning on site 5 at tick 23 changes only site 6 at tick 24.
The selected live cell at site 73 never reads site 5, yet the extra cell
across the periodic seam invalidates the glider detection.

* Default targeting tests all eligible sites. `--members-only` tests
  removals from the tracked object at the edit tick. `--live-only`
  includes other live ancestors. `--sites` selects explicit candidates.
  These three restrictions are mutually exclusive.
* `--preview` lists candidates without replay. Pass the returned
  `plan_sha256` to `--expect-plan` for execution. The plan records the
  detector, endpoint, observed masks, selected event, candidate IDs and
  trace digest. The object ID identifies the final detection by its
  kind, tick and member events. It makes no cross-gap identity claim.
* `first_break` gives the earliest failed link and its reason.
  `link_iou` lists intersection over union for successful links, starting
  at the edit boundary. `footprint_mismatch_ticks` compares the expected
  masks regardless of continuity. `exact_endpoint` can be true when
  `linked_endpoint` is false. `tracked_endpoint` records the last mask
  at the target tick only if continuity holds.
* `different_ticks` and `status` describe the chosen measurement.
  Presence samples only the final tick. The other two sample every tick
  beginning immediately after the edit. `minimal_flips` lists tested
  disruptions with no disruptive proper subset. Pair interactions and
  whole-grid differences use the [cell report conventions](attribution.md).

This diagnostic supports periodic CPU Life grids up to 1,024 sites.
Template matching requires both dimensions to be at least six.
The 128-test budget, one edit tick, one or two flips per test and
journal restrictions from cell attribution still apply. Results are
conditional on the trace, measurement and tested interventions.
These observations do not establish organism death, reproduction or
population-level effects. The [installed regression](../tests/contract/object_attribution.py)
also covers a repaired block, two neighboring blocks, an oscillator
and a return after a gap.
