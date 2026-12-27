# S05-001 · Parallel production and constructive coexistence

**Two distinct confirmed level-three types lived simultaneously in one
chamber for 21 clocks.** The isolated and delayed arms both recorded
the same episode in seed 5106, before the connection opened. This is
one independent observation. Neither increased capacity nor delayed
exchange passed the registered improvement test. No level-three pair
was selected for reaction and no world reached level four.

## Registered outcomes

A success requires two different confirmed level-three types alive
at the same census anywhere in the two-chamber world, even if separated.
Count ticks 0–191, leaving at least one reaction step. Copies of one
type cannot qualify. No additional overlap appeared at the terminal
census (192). Each arm comprises 32 trajectories.

| Atoms per chamber | Connection | Level ≥3 | Multiple level-three types over time | Simultaneous | Overlap clocks | Longest run |
|---|---|---:|---:|---:|---:|---:|
| 144 | Isolated | 12 | 6 | 1 | 21 | 12 |
| 144 | Continuous | 4 | 1 | 0 | 0 | 0 |
| 144 | Delayed | 14 | 8 | 1 | 21 | 12 |
| 224 | Isolated | 6 | 4 | 0 | 0 | 0 |
| 224 | Continuous | 5 | 3 | 0 | 0 | 0 |
| 224 | Delayed | 7 | 3 | 0 | 0 | 0 |

Of 192 trajectories, 48 reached level three. The two positive
coexistence rows share the full event prefix through tick 96. No
overlap spanned the opening or occurred after it. The measured
diversity peaked at two. The counts above describe trajectories.
Inference uses the 32 paired seed blocks.

| Seed-level comparison | Mean change | Wins / losses / ties | Exact upper p | Decision |
|---|---:|---:|---:|---|
| Higher minus lower capacity, averaged over schedules | −2.08 pp | 0 / 1 / 31 | 1.000 | Unconfirmed |
| Delayed minus continuous, averaged over capacities | +1.56 pp | 1 / 0 / 31 | 0.500 | Unconfirmed |

Both comparisons required a mean gain of at least 10 percentage points
and one-sided sign p ≤ 0.025 among nonzero differences. One informative
block gives little power. Neither result establishes that higher stock
hurts or that timing is irrelevant. The delayed arm can score before
release, so its one success cannot be attributed to opening the bridge.

## Reconstructing the shared episode

The [post-run trace](../benchmarks/coexistence_trace.py) replayed seed
5106 and checked chamber A event by event against the original single
chamber S04 E engine. It reconstructed levels directly from births,
bond inputs and survival. The same intervals appeared with the original
chemistry alone. Neither extra material nor inter-chamber transfer was
necessary for this example.

![Isolated chamber A shows three overlap intervals before the scheduled release.](coexistence-s05.svg)

| Inclusive ticks | Qualifying molecules | Duration |
|---|---|---:|
| 64–71 | 28 and 46 atoms | 8 |
| 75 | Another copy of the 28-atom type and the 46-atom chain | 1 |
| 78–89 | 30 and 46 atoms | 12 |

The first two types came from separate bonds of 16 + 12 and 20 + 26
atoms. The first 28-atom molecule split at tick 72. At tick 75 a
different molecule matched its already confirmed type. Its own birth
history only earned level one. It counted immediately under the frozen
type rule. Even excluding this copy, the first eight clocks establish
overlap between independently constructed level-three molecules.

The pair had compatible ends in at least one orientation on all 21
subsequent reaction steps. After transport they shared a tile only
at step 76, at sites 86 and 103 (diagonally separated in a 16-wide
grid). Nearest-neighbor reactions could not select those sites together.
This spatial diagnosis applies to one observed history.

## Independent production and the effect of shared measurement

The primary detector uses a common type history across chambers, checked
against a second census based on uninterrupted molecule identities.
A supplementary detector uses separate type histories in the isolated
arms. Across 64 isolated worlds, **zero produced level three in both
chambers** under separate scoring. The observed overlap was entirely
within chamber A. Independent production in parallel remains unresolved.

The two scoring conventions agreed on every isolated coexistence
outcome. They disagreed on whether level three was ever reached in
three isolated worlds. Shared scoring alone credited LI seed 5121.
Separate scoring alone credited LI seed 5132 and HI seed 5113.
Shared histories can supply earlier precursor confirmations or freeze
a type at a lower level. Physical isolation alone does not isolate
measurement. Future tests of independent production should keep
separate histories through the isolation period.

## Material and reaction counts

| Arm | Intact transfers | Atoms transported | Bonds | Cuts |
|---|---:|---:|---:|---:|
| LI | 0 | 0 | 12,060 | 3,783 |
| LC | 15,002 | 103,497 | 12,100 | 3,747 |
| LD | 5,515 | 54,103 | 12,071 | 3,769 |
| HI | 0 | 0 | 20,127 | 7,002 |
| HC | 17,144 | 152,449 | 19,711 | 6,429 |
| HD | 6,890 | 77,780 | 20,219 | 7,030 |

Transfers count crossings, including repeated movement of the same
material. No selected level-three pairs means zero candidate bonds,
survivors and right-censored products. Product survival at level four
therefore remains untested.

**Next question.** How often do independently qualified level-three
molecules overlap before any connection is allowed? Estimate this
under local scoring with a fixed number of independent regions and
a fixed observation horizon. Separate within-region overlap from
cross-region overlap before testing a release intervention.
## Experimental design

The [registration](../protocols/coexistence-s05.md) fixed 32 fresh seed
blocks (5101–5132), six arms per block and 192 transitions. Each world
contains two 16 × 16 chambers. Each chamber runs the [S04 exchange-only
law](exchange-s04.md) with internal movement across its sixteen 4 × 4
tiles, reduced cleavage and reactions confined to tile interiors.
The chamber seeds are the block seed and the block seed plus 10,000.

| Setting | Meaning |
|---|---|
| L | 144 atoms per chamber, 288 in the world |
| H | 224 atoms per chamber, 448 in the world |
| I | Physically isolated throughout |
| C | Connected for every transition |
| D | Isolated through tick 96, connected for ticks 97–192 |

The high inventory contains the low inventory at the same sites with
the same atom and molecule identities. Higher stock changes density,
vacancy supply and initial energy too. All schedules share exactly the
same starting states within a capacity. I and D share event histories
through tick 96. Each trajectory has 49,152 oriented reaction slots.

At every connected transition a keyed permutation selects 16 corresponding
site pairs after internal transport and before reactions. An intact
chain can move in either direction into a vacancy. Heat stays at its
site. A transfer can change an individual chamber's energy balance.
The engine checks the combined atom inventory, identity uniqueness and
energy balance throughout, and each separate chamber while isolated.
The connection schedule never reads a measured level.

## How to reproduce

All 192 keys started once and completed. The journal matched the public
receipt. Full replay reproduced all 192 rows and event digests.

Run the following commands from this checkout with Python 3.10 or newer.

```sh
python3 benchmarks/coexistence.py verify benchmarks/receipts/coexistence-s05.json
python3 benchmarks/coexistence.py replay benchmarks/receipts/coexistence-s05.json
python3 benchmarks/coexistence_trace.py
```

Verification checks the [receipt](../benchmarks/receipts/coexistence-s05.json)
digest, roster, inventory signatures, prefix pairing, intervals and
recomputed decisions. Replay checks source hashes, reruns the detector
and compares all trajectory fields including the event digests.
For a separate reproduction use
`python3 benchmarks/coexistence.py run campaigns/s05-reproduction`
with an existing parent and a new destination. The local journal
records the roster, starts and terminal outcomes. Replays add no
independent evidence.
