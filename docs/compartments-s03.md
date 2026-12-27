# S03-001 · Compartment boundaries and precursor persistence

**Sealed tiles retained precursors but kept distinct types apart.**
Among 48 sealed worlds, distinct confirmed level-two types coexisted
on 4,040 transitions. They shared a tile on zero of those transitions.
None of the sealed worlds reached level three. With the same within-tile
shuffling, seven intermittently open and twelve fully open worlds did.

Across the study, 26 of 336 trajectories reached level three. None
reached level four. Both registered tests fell short. Each scheduled
trajectory ran once, and the roster and terminal records matched the receipt.
Full replay reproduced all 336 rows and event digests.

## Registered decisions

Within each seed, score 1 for reaching level three and 0 otherwise.
Each contrast had to average at least +0.10 and pass a one-sided exact
sign test at p ≤ 0.025 across nonzero seed differences. Ties count
toward the mean. Counts of molecules and clocks do not increase the
48 independent blocks.

| Contrast | Mean difference | Wins / losses / ties | Upper p | Decision |
|---|---:|---:|---:|---|
| Global mixing effect under reduced cleavage minus its effect under ordinary cleavage | +2.08 pp | 4 / 3 / 41 | 0.5000 | Unconfirmed |
| Intermittently open minus fully open, both with tile shuffling | −10.42 pp | 3 / 8 / 37 | 0.9673 | No established benefit |

Ordinary local and global mixing each yielded one success. Under
reduced cleavage the corresponding counts were two and three. The
exploratory S02 interaction did not replicate at the registered threshold.
The second test asked whether intermittent confinement helps. Its result
does not establish a benefit in the reverse direction.

## Where the precursors met

Each row covers 48 worlds and 18,432 transitions. The first two numeric
columns count pre-reaction clocks with distinct previously confirmed
level-two types anywhere and within at least one common tile. Matches,
bonds and survivors count selected pairs, compatible joins and products
surviving two intervals. No candidate product was right-censored.
The last column counts worlds.

| Arm | Coexistence | Same tile | Matches | Bonds | Survivors | Level ≥3 |
|---|---:|---:|---:|---:|---:|---:|
| L · local | 903 | 42 | 2 | 2 | 1 | 1 |
| G · global shuffle | 471 | 32 | 2 | 1 | 1 | 1 |
| DL · reduced cleavage, local | 3,863 | 351 | 17 | 4 | 4 | 2 |
| DG · reduced cleavage, global | 2,129 | 182 | 9 | 5 | 3 | 3 |
| C0 · sealed | 4,040 | 0 | 0 | 0 | 0 | 0 |
| C25 · intermittent | 3,526 | 339 | 19 | 9 | 8 | 7 |
| C100 · open | 2,564 | 223 | 18 | 14 | 13 | 12 |

C25 and C100 had similar match counts. More of the observed C100
matches had compatible oriented ends (14/18 versus 9/19). The counts
are small and the registered tests did not target compatibility.

## Survival and residence

A precursor enters once at the first post-reaction census where its
type is confirmed at level two. This includes new copies. Eligibility
requires eight more clocks. Survival requires the same molecule at +8.
Residence requires that survivor to remain in the original tile at
every intervening census. A departure and return breaks residence.
The eight-clock criterion is a diagnostic separate from the two-clock
construction detector.

| Arm | Eligible | Late | Alive at +8 | Survival | Resident among survivors |
|---|---:|---:|---:|---:|---:|
| L | 761 | 14 | 256 | 33.6% | 56/256 |
| G | 697 | 19 | 197 | 28.3% | 0/197 |
| DL | 649 | 11 | 424 | 65.3% | 75/424 |
| DG | 690 | 4 | 407 | 59.0% | 0/407 |
| C0 | 491 | 14 | 383 | 78.0% | 383/383 |
| C25 | 778 | 1 | 473 | 60.8% | 289/473 |
| C100 | 710 | 8 | 431 | 60.7% | 40/431 |

Intermittent closure changed where surviving precursors stayed much
more than it changed their eight-clock survival. These are pooled
descriptions of selected molecules. Each treatment also changes which
molecules qualify.

## Matched budgets and realized exposure

Each arm had 2,359,296 oriented reaction slots. Site heat stayed fixed
during permutations. Heat exposure is the share of otherwise eligible
oriented chain–vacancy pairs with heat at the chain site. All histories
passed inventory and energy checks, including within each sealed tile.

| Arm | Cross-tile slots | Occupied pairs | Heat exposure | Bonds | Cuts |
|---|---:|---:|---:|---:|---:|
| L | 588,992 | 56,647 | 35.51% | 36,559 | 31,253 |
| G | 588,992 | 44,788 | 31.23% | 29,517 | 24,118 |
| DL | 588,992 | 22,409 | 36.12% | 13,196 | 7,068 |
| DG | 588,992 | 16,440 | 36.45% | 10,768 | 4,466 |
| C0 | 0 | 36,834 | 33.64% | 13,490 | 8,016 |
| C25 | 149,824 | 18,353 | 36.34% | 11,357 | 5,071 |
| C100 | 588,992 | 17,265 | 36.16% | 11,055 | 4,767 |

C25 opened on 4,710 of 18,432 clocks. Equal reaction budgets still
allow occupancy, turnover and local heat exposure to differ.

## Exploratory trace after scoring

The [event trace](../benchmarks/compartment_trace.py) reconstructed all
19 first confirmations in successful compartment worlds from raw reads,
births and writes. It checked their event digests and confirmation
clocks. Birth tile refers to the actual molecules that bonded, independent
of where those structural types first qualified.

| Arm | Born apart, joined across boundary | Born apart, joined inside one tile | Born together, joined inside one tile |
|---|---:|---:|---:|
| C25 | 2 | 4 | 1 |
| C100 | 4 | 6 | 2 |

For example, in seed 3102 under C25, one parent was born in tile 0
and the other in tile 3. They bonded within tile 0 at tick 173. The
product qualified at 175. Overall, 16 of 19 first bonds used parents
born apart, and ten of those bonds formed within one tile after movement.
This analysis conditions on success and shares the original engine.
It cannot estimate whether migration raises success probability.

**Next question.** Can whole-chain exchange alone recover assembly in
sealed tiles? A fresh comparison could permit exchanges with vacancies
across boundaries while confining all reactions to tile interiors.
Compare with a matched within-tile movement control and measure
precursor origin in all eligible pairs, including failed encounters.

## First confirmations

Each entry gives seed → first level-three tick. No arm had a level-four confirmation.

| Arm | Seed → tick |
|---|---|
| L | 3141 → 250 |
| G | 3112 → 40 |
| DL | 3107 → 55, 3123 → 113 |
| DG | 3106 → 239, 3119 → 84, 3120 → 343 |
| C0 | — |
| C25 | 3102 → 175, 3105 → 77, 3115 → 159, 3122 → 51, 3135 → 163, 3138 → 77, 3141 → 29 |
| C100 | 3102 → 135, 3105 → 173, 3108 → 209, 3109 → 99, 3111 → 42, 3116 → 71, 3132 → 69, 3133 → 108, 3135 → 41, 3138 → 154, 3142 → 61, 3143 → 306 |
## Design and interpretation

The [registered protocol](../protocols/compartments-s03.md) fixed 48 fresh
seed blocks (3101–3148). Each block used the same starting grid across
all seven arms, with 144 atoms on 16 × 16 sites for 384 transitions.
The endpoint was the first confirmation of a type at constructive level
three or higher, requiring two intervals of uninterrupted survival.
The detector froze levels at first confirmation. A second census tracked
molecule identities to check every confirmation time and level.

**Reference arms.** L uses ordinary local chemistry. G shuffles all
chains and vacancies globally before each reaction step. D reduces
eligible cleavage from ½ to ⅛, giving DL and DG. All four controls
reproduced [S02](transport-s02.md) event histories on prior seed 2103.

**Compartment arms.** All use reduced cleavage and the same permutation
within each of sixteen fixed 4 × 4 tiles per clock. C0 keeps each tile
sealed. C25 opens all boundaries together with probability ¼ per clock.
C100 always permits cross-tile reactions. In a closed matching, an edge
that would cross a tile boundary wraps to its opposite edge within the
tile. Chains can still move, react and split inside. Opening reconnects
the global torus. Opening a gate permits crossing only when the matching
selects boundary edges.

These compartments were imposed by the experiment. The engine never
uses construction levels to move chains or select reactions. Tile
shuffling, periodic wrapping and synchronous gates limit what these
results imply for self-organized boundaries or diffusion through pores.

## Verification

Run from this checkout with Python 3.10 or newer.

```sh
python3 benchmarks/compartments.py verify benchmarks/receipts/compartments-s03.json
python3 benchmarks/compartments.py replay benchmarks/receipts/compartments-s03.json
python3 benchmarks/compartment_trace.py
```

Verification checks the [receipt](../benchmarks/receipts/compartments-s03.json)
digest, roster, paired inputs, count constraints and recomputed summaries.
Replay checks the source hashes and regenerates each event digest and
row. For a separate reproduction, run
`python3 benchmarks/compartments.py run campaigns/s03-reproduction` with
an existing parent and a fresh directory. The local journal records
the roster, starts and outcomes. Replays add no independent samples.
