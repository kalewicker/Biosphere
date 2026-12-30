# Causal depth, constructive reuse and persistent novelty

A long computation can keep copying one type. A newly formed object can
persist even if its precursors were short-lived. Biosphere reports these
properties separately for a [recorded CPU window](event-recording.md).

## Reproduce the two-precursor control

With the [CPU build](../README.md#build-and-run) on PATH, use fresh paths.

```sh
biosphere run examples/construction.yaml campaigns/construction
biosphere project record campaigns/construction --run wall > build/construction-record.json
archive=$(python3 -c 'import json; print(json.load(open("build/construction-record.json"))["path"])')
head_id=$(python3 -c 'import json; print(json.load(open("build/construction-record.json"))["head"])')
biosphere project complexity "$archive" --expect "$head_id" --survival 2 --export build/construction.json
biosphere project complexity "$archive" --expect "$head_id" --survival 0 --export build/immediate.json
```

The [fixture](../examples/construction.yaml) starts with two disconnected
Life components, a four-cell arrangement and a single cell. At tick 1
they produce a stable four-cell tub on row-major sites 25, 35, 37 and
47. Removing either precursor in the native simulator loses at least one
of those sites. This fixture was selected to exercise the detector.

| Measurement through tick 4 | Two intervals | Immediate diagnostic |
|---|---:|---:|
| Maximum computational depth | 4 | 4 |
| First tub confirmation | Tick 3 | Tick 1 |
| Persistent novel types | 1 | 1 |
| Persistent types at level 0 | 1 | 2 |
| Persistent types at level 1 | 0 | 1 |

The initial components disappear before they qualify under the two-interval
rule. The tub therefore has no previously confirmed parts at formation.
The zero-interval comparison illustrates how relaxing the survival rule
changes the construct. Choose the survival window before comparing runs.
A zero-interval score supplies no evidence of persistence.

Without `--export`, the command prints the full JSON report. With it, the
command writes a new file and prints a summary. The report binds the
recording head, source attempts, starting checkpoint, window, survival
rule and its own digest. A read-only SQLite transaction verifies the
whole chain and scans the same snapshot. Use `--expect` to pin a known
head. Incomplete recordings, births-only summaries, clock gaps and
unresolved dependencies fail measurement. Archive verification alone
does not authenticate the producer. Rerun the recording command against
the source to compare the original replay.

## Three measures

**Causal depth** counts dependency edges from initialization or the
starting checkpoint. A boundary producer has depth zero. Each later
event has depth one plus the maximum depth of its input producers and
prior winning rivals, with zero as the default input depth. The report
includes a longest path, per-clock maxima and the number of rivalry
links. A window beginning after initialization measures the remaining
dependency path only. A boundary without any recorded event has a null
event maximum.

Depth can increase on an unchanged simulation write or a blocked candidate.
A no-op Life journal edit that preserves the version and lifetime forwards
the input depth and witness path. The report counts these edits separately. For
Life and H2, observation depth is the maximum among producers of the
observed members. It measures computational history. Test necessity
separately by removal. In the [H1 suppression example](event-recording.md),
the baseline has depth 2 because the winning candidate blocks a rival.
Suppressing (10, 20) gives depth 1 and changes the values on edges
10, 20 and 30. The analyzer independently reruns ordered arbitration
on the recorded boundary and checks both arms before reporting effects.

**Constructive reuse depth** is assigned once per persistent structural
type. Consider the necessary parts of its first qualifying instance.
Only part types already confirmed when the instance formed are eligible.
Take the maximum level m among them. If two distinct types at that
level contributed, the new level is m + 1. Otherwise it is m. With
no eligible parts the level is 0. When multiple instances first qualify
together, report all candidate levels and freeze the lowest. This
conservative convention removes ordering effects. Later constructions
cannot promote an existing type. `types_per_level` counts confirmed
types once each, including types that subsequently disappear.

**Persistent novelty** counts nonbaseline types whose individual track
has survived the selected number of consecutive intervals. At the
default of two, confirmation requires three observations on that track.
The first frame defines the baseline even for a later window. `new`
records a first appearance, `pending_novel` records unresolved new types,
and `retained_novel` records first confirmation exactly once. `returned`
identifies a reappearance after an observed absence. Type presence
through a series of replacement objects cannot establish survival.
The existing [E06 histogram measures](../protocols/measurements-v1.md)
continue to describe population composition and type presence.

## Detectors and evidence limits

* Life uses eight-connected components and the world's actual boundary.
  Type keys hash the occupied coordinates under translation, including
  periodic seam translations. Rotation, reflection and different phases
  remain distinct. Exact periodic canonicalization is limited to four
  million cumulative squared component sizes. Exceeding the limit
  stops analysis. A glider may move reliably without retaining a single
  shape under this detector.
* Each Life observation links to components contributing live cells to
  its output stencils. For each source component the analyzer removes
  its contributions from the previous grid and reevaluates the Life
  rule at the observed sites. A necessary part is one whose removal
  loses at least one target site. `lost_sites_on_removal` records those
  exact sites. This is a one-step footprint test. Surplus sites outside
  the footprint, alternative positions and later recovery are outside
  the endpoint.
* Life continuity requires an unambiguous one-to-one link, at least one
  overlapping site and the same shape. Splits, merges, replacements and
  changes of type start fresh tracks. Observation keys include detector,
  frame and ordinal. Track IDs use the first observation key. These
  links are detector inferences.
* H2 types use ordered node triples. The persistent birth ID identifies
  the instance. Both outputs of a split begin new tracks. At zero
  intervals a doubling run has one type at level 0 regardless of copy
  count. With the default window, an uninterrupted doubling history
  has no qualifying instance and reports `no_persistent_types`.
* Gray–Scott and H1 supply computational depth. Their recordings provide
  no tracked newborn structures for this analyzer, so reuse is
  `unsupported` and persistent novelty is null.

Per-type formation and destruction rates count track starts and ends per
observed clock interval. The initial census contributes no formations.
Tracks present at the final census contribute no deaths. Lifetimes run
from first observation to first absence, or to the final observation
when censored. The report marks both boundary censoring conditions
and lists inclusive intervals of observed absence between appearances.
A zero-duration window has null rates. Rates are detector-specific.

The [contract tests](../tests/contract/complexity.py) exercise tenfold
copying, a 40-step accretion chain, balanced assembly, competing first
instances, late discoveries, gaps, splits, merges, native Life removals
and H1 suppression. These are engineering controls. A finite score
cannot establish indefinite novelty or open-ended evolution.

## Cross-model projections

[MET12](../science/measurements/projection.py) asks how activity persists
and recovers relative to a spatial permutation of the same size. Preview
the comparison contract and use the [CPU worker](../apps/cli/projection_worker.cpp)
after building the CPU preset.

```sh
bin=build/cpu-dev/biosphere
"$bin" project compare-models --preview
"$bin" project compare-models > build/projection.json
"$bin" project compare-models --verify build/projection.json
ctest --preset cpu-dev -R '^model_projection$' --output-on-failure
```

Life and Gray–Scott share a periodic 32 by 32 grid. Each starts with a
structured mask of 66 active sites, including two squares and a glider.
The perturbation activates site zero. A deterministic permutation applied
to both seeds produces a second pair with the same counts and one changed
site. All four trajectories advance together for each engine.

Life reports occupancy. In Gray–Scott the background starts at (1, 0)
and active cells at (0.5, 0.25). The primary observation is V ≥ 1/8.
The sensitivity check uses V ≥ 1/16. Both produce one bit per site.
A common translation preserves mask counts and Hamming comparisons.
Compression depends on the serialized layout.

### Budget and sampling

* **Work** covers the first 32 synchronous ticks, or 131,072 site updates
  across four trajectories per engine. This counts sites regardless of
  stencil or arithmetic cost.
* **Wall time** covers 12 ms per engine. A monotonic clock measures
  stepping all four trajectories, projecting masks and checking full-state
  equality. Allocation, initialization, file transfer and later analysis
  are outside the timer. Each of 32 equally spaced deadlines takes the
  last complete batch. Repeated ticks stay visible. Skipped ticks may hide
  transient changes. The worker finishes the work window even when it
  crosses the deadline earlier. The first late tick is excluded from
  the wall sample. If no tick fits or the 2,048-tick cap prevents finding
  the boundary, the comparison is unavailable.

Verification replays the recorded number of ticks, checks projected
trajectory digests, validates clock ordering and recomputes both cuts.
It reuses the recorded timestamps and cannot authenticate elapsed time.
The [installed test](../tests/contract/projection.py) also checks all
fixed-work masks and full-state equality flags against independent Python
updates. Wall results depend on build, load and machine.

### Reading the vector

Turnover is the fraction of site transitions that change between samples.
Persistence is the fraction of initially active sites active at every
sample. Compression divides level-9 zlib bytes by 4,224 packed input
bytes, including the opening mask. Recovery is the first post-edit sample
with zero Hamming distance from its reference through the end of the
window. A null value means recovery was unobserved. Every report gives
structured minus permuted and Life minus field differences by axis.

| Primary projection at equal work | Changes out of 32,768 | Persistent out of 66 | Mask recovery tick |
| --- | ---: | ---: | ---: |
| Life structured | 589 | 0 | 1 |
| Life permuted | 84 | 3 | 1 |
| Gray–Scott structured | 25 | 61 | 3 |
| Gray–Scott permuted | 66 | 0 | 3 |

Both Gray–Scott pairs show mask recovery at tick 5 under the lower
threshold. Neither pair returns to bitwise equality through tick 32.
Concentrations, exact recovery, physical time, arithmetic work and
material lineage remain incomparable across these projections. This
single constructed comparison supplies no universal complexity ranking
or population estimate.
