# Spatial minimal chemistry v1

For configurable integer transition matrices and conservation rows, see
[abstract token batches](tokens.md).

## Fixed engineering panel

Use seeds 901–906, an 8 × 8 torus, 36 atoms and 48 transitions. Pair
each local world with the same initialization and edge schedule plus a
permutation of chains and vacancies before every transition. Hold site heat
fixed during the permutation. Use two survival intervals, maximum confirmed
reuse level as the primary measure, and persistent novelty and bond counts
as secondary measures. Report every paired difference as local minus
shuffled. Apply the P9 range check to each cohort at 30, 36, 42 and 48.
Require exact inventory, energy and replay checks. No direction of effect
is required. This is a finite simulator benchmark.

## Run and inspect

Use the [CPU build](../README.md#build-and-run) on PATH with fresh export
and project paths. The first command runs the panel. The next three
record and inspect its first local arm.

```sh
biosphere project chemistry --export build/locality.json
biosphere project chemistry --seed 901 --record build/chains.sqlite
biosphere project events build/chains.sqlite --at 1
biosphere project complexity build/chains.sqlite --export build/chains-analysis.json
```

Add `--shuffled` and choose another archive to record the paired control.
For a single run use a nonnegative `--seed`, an even `--side` from 2 to
12, `--stock` from zero through the number of sites, and `--steps` from
1 to 96. Defaults are side 8, stock 36 and 48 steps. The single-run
report includes a head digest even without recording. Use `--expect`
with that digest for pinned analysis. The analysis command also accepts
`--survival` for sensitivity checks. The fixed panel always uses two.

The [campaign template](../examples/chemistry.json) schedules one CPU
task with one attempt. Its verifier repeats the panel and compares the
entire canonical report. The panel retains digests and ledgers. Record
individual arms separately for full event histories.

```sh
biosphere project submit campaigns/spatial examples/chemistry.json
biosphere project run campaigns/spatial
biosphere project report campaigns/spatial
```

## Local dynamics

The [engine](../engines/chemistry/world.py) places one monomer at each
of the selected sites. Each atom has a fixed species A, B or C and an
identity derived from its initialization event. A site holds at most
one oriented chain and an integer amount of heat. All sites start cold.
The lattice wraps in both directions. A whole chain occupies one site
regardless of length. There are no catalysts, food inputs, assigned
construction levels or species-specific reaction tables.

Each clock chooses a horizontal or vertical set of disjoint neighbor
pairs, an offset and a direction from the seed and clock. Every site
participates once. For the ordered pair of sites X and Y, use a single
reversible end-bond rule.

* If both chains are present and the tail species at X differs from the
  head species at Y, concatenate the two chains at X. Vacate Y and add
  one heat unit at X. Equal ends block the reaction.
* With a chain of length at least two at X, an empty Y and positive
  heat at X, a fair keyed draw can reverse a bond. Select an internal
  cut by reducing the remaining draw modulo the number of bonds.
  Leave the prefix at X, put the suffix at Y and spend one heat at X.
* Otherwise a sole chain moves to the vacant neighbor. Empty pairs
  remain empty. Heat stays at the site during movement.

For example, AB and C with one heat at the first site become ABC and a
vacancy with two heat there. Cutting after B returns AB and C and one
heat. Both states contain the same three atoms and three energy units.
Energy is an abstract accounting convention. Each chain carries one
unit of free energy. Hence at every census

```text
atoms = chains + bonds
initial stock = chains + heat
```

The engine also checks the sorted inventory of permanent atom IDs,
unique chain identities, nonnegative heat and every adjacent species
pair. Even a full lattice or zero stock must pass. The model has no
physical temperature scale or assumed detailed balance.

## Control and measurement

The control permutes entire chains and vacancies across all sites
before each matching. It preserves atom order inside chains, bonds,
molecular identities and site heat. The two arms start with identical
grids and use the same matching schedule. Shuffle draws use a separate
key. Cleavage draws depend on the clock, seed and ordered pair of
molecular identities. Shuffling changes both encounters and access to
stored heat. This comparison tests the combined effect of spatial
history.

The [measurement adapter](../runtime/chemistry.py) uses the existing
[causal archive](event-recording.md) and [construction measures](complexity.md).
Every pair update records both inputs and both outputs, including blocked
and idle pairs. A shuffle records simultaneous reads of source and
destination. Bonds and cuts retire the previous chains and derive new
identities from event and output slot. Hops and shuffles retain identity.
Reopening the same recording verifies and replays its saved prefix.
Analysis also regenerates every layer, so recomputing a checksum after
editing a row cannot pass deterministic replay.

A type is the oriented species sequence. AB and BA differ. A single
chain must survive two intervals to confirm its type. Intact chains
consumed by bonding can count as reusable parts. Fragments retain
parent links but receive no construction credit for breaking a bond.
The detector cross-checks confirmation times and levels against an
identity census. It counts a novel type only once. Computational depth
includes one additional permutation layer per shuffled clock, so it is
unsuitable as a measure of which arm builds more complex molecules.

## Reference results

| Seed | Local depth | Shuffled depth | Local novel types | Shuffled novel types | Local final bonds | Shuffled final bonds |
|---|---:|---:|---:|---:|---:|---:|
| 901 | 2 | 2 | 23 | 25 | 20 | 29 |
| 902 | 2 | 1 | 21 | 31 | 27 | 25 |
| 903 | 2 | 2 | 27 | 23 | 22 | 23 |
| 904 | 1 | 1 | 21 | 29 | 24 | 25 |
| 905 | 1 | 1 | 22 | 30 | 25 | 25 |
| 906 | 1 | 2 | 23 | 33 | 22 | 28 |
| Mean | 1.50 | 1.50 | 22.83 | 28.50 | 23.33 | 25.83 |

Across six seeds, local runs formed 319 bonds and broke 179. Shuffled
runs formed 259 and broke 104. The higher local turnover coincided with
lower mean novelty. Both cohorts met the [P9 plateau rule](autopsy.md).
The initial one-level spread permitted the local mean to rise from 1.17
to 1.50 without crossing the threshold. This uses only the plateau
check. The assembler's diagnostic interventions do not transfer here.

The [contract](../tests/contract/chemistry.py) covers the worked reaction,
noninterference by a remote site, seam locality, exact inventory and
energy, shuffle integrity, recording recovery, altered evidence and
campaign replay. These results describe six finite pairs. They do not
establish a general benefit of mixing or open-ended construction.
