# Causal organization, autonomy and self-maintenance

A structure can follow the same path in two environments and respond
differently to damage. This diagnostic tests that possibility on a
[tracked Life object](object-attribution.md). It records the effects of
member removals, the return of a damaged structure and the consequences
of clearing its surroundings at one tick.

For explicit feedback and memory ablations in the E08 resource world, see [active regulation](regulation.md).

## Run the block experiment

Start with fresh output paths and the CPU binaries on PATH.

```sh
biosphere run examples/organization.yaml campaigns/organization
biosphere project trace campaigns/organization --run torus --export build/block.json
biosphere project organization build/block.json 420 --at 0 --pairs \
    --preview --export build/block-plan.json
plan=$(python3 -c 'import json; print(json.load(open("build/block-plan.json"))["plan_sha256"])')
biosphere project organization build/block.json 420 --at 0 --pairs \
    --expect-plan "$plan" --export build/block-results.json
```

The [fixture](../examples/organization.yaml) places a four-cell block
at sites 24, 25, 35 and 36 with two other live cells at sites 2 and 3.
Event 420 selects site 24 at tick 4 on the 11 by 9 torus. The
interventions take place at tick zero. The block is a connected component
throughout the unedited recording. Both outside cells disappear at tick 1.

The experiment runs 46 arms. Each environment has an intact baseline,
four single removals and six simultaneous pairs. In the original
environment two additional tests remove the outside cells individually.
Each of the 22 perturbations has its own sham.

| Outcome through tick 4 | Original environment | Both outside cells cleared |
|---|---:|---:|
| Intact block follows reference | Yes | Yes |
| Single removals with sustained recovery | 2 of 4 | 4 of 4 |
| Pair removals with sustained recovery | 0 of 6 | 0 of 6 |
| Individually removed sites restored | 35, 36 | 24, 25, 35, 36 |

Here is the effect of removing site 24. Each frame shows the upper left
six columns and five rows. A hash marks a live cell.

```text
Tick 0   Tick 1   Tick 2   Tick 3   Tick 4

Original surroundings
..##..   ......   ......   ......   ......
......   ..##..   ..##..   ..##..   ..##..
...#..   ..##..   .#..#.   .#..#.   .#..#.
..##..   ..##..   ..##..   ..##..   ..##..
......   ......   ......   ......   ......

Cleared surroundings
......   ......   ......   ......   ......
......   ......   ......   ......   ......
...#..   ..##..   ..##..   ..##..   ..##..
..##..   ..##..   ..##..   ..##..   ..##..
......   ......   ......   ......   ......
```

Site 24 becomes live again at tick 1 in both conditions. Only the
cleared condition restores the original four-cell structure. With the
two outside cells initially present, the component changes shape and
both 24 and 25 are absent at ticks 2 through 4. An occupancy check at
tick 1 alone would miss this difference.

## What the report measures

**Causal organization.** The plan identifies the member sites and their
creating lifetime IDs where available. Each removal is compared with
its own environment's intact replay. The `member_effects` rows list
missing and gained occupancies at later reference sites by tick.
`member_influence` summarizes missing sites other than the removed
coordinate in the original context. The effects can travel through
intermediate updates. A site is a coordinate, so a subsequent occupant
can have a different birth identity.

**Self-maintenance.** A recovery requires an unbroken E10 overlap track
and an exact match to the reference footprint and phase for at least
the final `--hold` post-edit frames (default two). `sustained_from` is
the beginning of that final matching interval. A gap, split or merge
ends continuity even if the footprint returns. A failed recovery at a
short horizon leaves later behavior open.

For a recovered object, `restored_sites` includes a removed coordinate
only when the control object occupied it continuously through the start
of recovery. This excludes convergence caused by the control vacating
the same site. Reoccupation provides evidence of replacement at a site.
It does not establish active regulation or survival of the removed cell.

**Combined damage.** With `--pairs`, `conditional_losses` lists second
removals that prevent an otherwise observed recovery. Both edits happen
at the same tick. `joint_failures` requires successful recovery from
each removal alone. An isolated block tolerates each of the four single
removals and fails all six pairs. These results describe tolerance to
specific combinations and do not identify a compensating mechanism.

**Environmental dependence.** The native condition probes each exterior
live cell separately. Add `--probe-empty` to flip each empty site in
the object's backward slice individually. `path_sensitive_removals`
and `path_sensitive_additions` list edits that disrupt any part of the
reference path, including transient effects. They are specific to the
detector, time window and interventions tested.

Isolation clears all exterior live cells once at the intervention tick,
then the same rule evolves freely on the same grid. The report compares
recovery only if the intact isolated object follows the entire reference
path. Otherwise isolated damage remains recorded with null recovery
labels and zero assessable trials. If there were no outside live cells,
the isolation contrast is unavailable. This assay cannot establish
global autonomy. In this example, removing either outside cell alone
disrupts the intact path even though removing both preserves it.

## Scope and checks

Use `--object component` (default), `glider` or `beacon` on a periodic
CPU Life trace. Exact templates can lose their track immediately after
damage. Report the detector along with every conclusion. The existing
[object limits](object-attribution.md) apply. The 128-test cap covers
both environments and the exterior probes together. Oversized plans
fail before replay. Preview records the candidate population and
bindings without running the arms.

The native control must reproduce every grid in the trace window.
Every sham writes existing values at the chosen sites and must recreate
its own intact trajectory byte for byte. The [regression test](../tests/contract/organization.py)
also checks trajectory hashes with an independent Life implementation.
The complete JSON export retains arm results, comparisons and the plan.
These are deterministic case studies with no population-level uncertainty
estimate.
