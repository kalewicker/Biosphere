# S04-001 · Selective transport and constructive integration

**Whole-chain exchange enabled level-three assembly while all reactions
stayed inside tiles.** Eleven of 48 worlds reached level three with
exchange, compared with zero of the same 48 seeds under sealed boundaries.
The gain passed both registered thresholds. With cross-boundary bonds
already available, the additional benefit of exchange remains unresolved.

Across 288 trajectories, 47 reached level three and none reached four.
The next constraint appeared before partner selection. Across 2,541
pre-reaction clocks with a confirmed level-three type present, no two
distinct such types were present together anywhere in the same world.

## Registered tests

For each seed, subtract the binary level-three outcome without exchange
from the outcome with exchange under the same reaction policy. Each
test required a mean gain of at least 10 percentage points across all
48 blocks and an exact one-sided sign p ≤ 0.025 among nonzero differences.
Ties contribute to the mean. Both results were recalculated from the
first-confirmation ticks.

| Reaction policy | Without → with exchange | Change | Wins / losses / ties | Upper p | Decision |
|---|---:|---:|---:|---:|---|
| Interior only (E − S) | 0 → 11 | +22.92 pp | 11 / 0 / 37 | 0.00049 | Passed |
| Boundary bonds permitted (EB − B) | 6 → 13 | +14.58 pp | 11 / 4 / 33 | 0.05923 | Unconfirmed |

The second estimate cleared the magnitude threshold. Four seeds lost
success when exchange was enabled. These two decisions alone cannot
establish that the effects differ between reaction policies.

## From coexistence to integration

Each row covers 48 worlds. Coexistence and same-tile counts are
pre-reaction clocks with different confirmed level-two types. The
next three columns count selected pairs, compatible bonds and products
surviving two clocks. The final column counts worlds reaching level three.

| Arm | Coexistence | Same tile | Selected | Bonded | Survived | Worlds |
|---|---:|---:|---:|---:|---:|---:|
| S · sealed | 5,417 | 0 | 0 | 0 | 0 | 0 |
| E · exchange | 2,934 | 256 | 25 | 12 | 12 | 11 |
| B · boundary bonds | 5,665 | 108 | 11 | 6 | 6 | 6 |
| EB · exchange and boundary bonds | 3,543 | 307 | 20 | 13 | 13 | 13 |
| U · unrestricted | 2,785 | 285 | 20 | 9 | 5 | 5 |
| P · exchange of chains ≥4 atoms | 2,425 | 272 | 18 | 13 | 12 | 12 |

S reproduced the segregation seen in [S03](compartments-s03.md).
E reduced total coexistence but created opportunities for those types
to occupy the same tile. Of 25 matches in E, 24 paired molecules born
in different tiles. Since every reaction was internal, these encounters
required movement across boundaries. E moved 75,008 intact chains.
P moved 36,517 and reached level three in 12 worlds. This descriptive
comparison cannot establish superiority or equivalence of the size filter.

### Include failed encounters

The S03 trace sampled first successes only. S04 recorded all 94 eligible
matches across the six arms. Birth and reaction locations are properties
of the molecules in each encounter.

| Birth tiles | Reaction tiles | Matched | Blocked ends | Lost before confirmation | Survived |
|---|---|---:|---:|---:|---:|
| Different | Same | 71 | 31 | 4 | 36 |
| Different | Different | 12 | 4 | 1 | 7 |
| Same | Same | 11 | 6 | 0 | 5 |
| Same | Different | 0 | 0 | 0 | 0 |

None was right-censored. All 48 survivors were credited with new
level-three types in their worlds. Different birth tiles were common
in both successful and unsuccessful matches. These pooled counts do
not establish that different origins improve compatibility.

## Exposure and persistence

The eight-clock diagnostic follows each molecule from the first census
where its type is confirmed at level two. Late enrollments have fewer
than eight remaining clocks. Residence requires continuous same-tile
observations through +8. Heat exposure counts hot sites among oriented
multi-atom chain–vacancy pairs, including potential reactions held by
the boundary policy.

| Arm | Exchanges | Occupied pairs | Heat exposure | Alive / eligible | Late | Resident / alive |
|---|---:|---:|---:|---:|---:|---:|
| S | 0 | 38,519 | 33.35% | 420/541 | 13 | 420/420 |
| E | 75,008 | 17,236 | 36.76% | 435/717 | 14 | 50/435 |
| B | 0 | 17,566 | 37.67% | 495/701 | 4 | 495/495 |
| EB | 66,615 | 15,307 | 37.21% | 450/725 | 8 | 48/450 |
| U | 0 | 17,515 | 36.63% | 426/708 | 8 | 51/426 |
| P | 36,517 | 18,947 | 36.15% | 414/715 | 7 | 65/414 |

U has no dedicated exchange step, but ordinary reactions permitted
73,639 cross-tile hops and 1,238 cross-tile cuts. B and EB allowed
2,736 and 2,514 cross-tile bonds respectively, with zero cross-tile
hops or cuts. In S, E and P all reaction edges stayed inside a tile.
E showed lower pooled eight-clock survival than S (60.7% versus 77.6%).
Qualification itself depends on treatment, so the precursor groups
cannot be treated as matched samples.

## Why level four remained out of reach

Twenty-seven of the 47 successful worlds confirmed more than one
level-three type over time. That cumulative measure hides the absence
of simultaneous partners. The [post-run trace](../benchmarks/exchange_trace.py)
reconstructed all 47 positive histories from event births and writes,
checking their event digests, first confirmations and level-three counts
against the registered measurements. At every post-reaction census each
world contained at most **one molecule** of a confirmed level-three type.

| Arm | Level-three types from two distinct level-two types | Types inheriting level three | Clocks with level three present |
|---|---:|---:|---:|
| S | 0 | 0 | 0 |
| E | 12 | 18 | 502 |
| B | 6 | 3 | 457 |
| EB | 13 | 14 | 595 |
| U | 5 | 7 | 298 |
| P | 12 | 23 | 689 |
| Total | 48 | 65 | 2,541 |

Counts sum first confirmations within each trajectory. A bond involving
a level-three type can carry that level into a new chain while consuming
the parent. For example, seed 4127 in P confirmed nine level-three types
over time but had at most one qualifying molecule alive at once. Level
four requires two different confirmed level-three types to bond, then
the product must persist. No trajectory supplied the two concurrent
precursors. This finite-window observation leaves open whether larger
inventories or sustained production would allow overlap.

![In seed 4127 arm P, nine successive types grew from 26 to 81 atoms with no overlap.](exchange-s04.svg)

**Next experiment.** Test whether independent production in separate
regions followed by exchange creates overlapping level-three types.
Use a fixed release schedule independent of observed levels, with
matched stocks and clocks in continuously connected and isolated
controls. Measure simultaneous availability before testing level four.

## First confirmations

Each entry gives seed → first level-three tick. No arm had a level-four confirmation.

| Arm | Seed → tick |
|---|---|
| S | — |
| E | 4101 → 363, 4106 → 327, 4107 → 35, 4110 → 30, 4112 → 133, 4116 → 71, 4117 → 44, 4118 → 51, 4136 → 51, 4142 → 97, 4144 → 232 |
| B | 4110 → 211, 4111 → 37, 4113 → 105, 4114 → 210, 4116 → 37, 4143 → 181 |
| EB | 4104 → 35, 4105 → 70, 4108 → 54, 4110 → 63, 4117 → 77, 4118 → 135, 4119 → 56, 4125 → 50, 4126 → 61, 4129 → 362, 4133 → 131, 4135 → 73, 4143 → 58 |
| U | 4102 → 71, 4107 → 117, 4116 → 54, 4122 → 45, 4148 → 182 |
| P | 4104 → 376, 4107 → 70, 4112 → 91, 4122 → 51, 4123 → 43, 4127 → 76, 4134 → 44, 4136 → 85, 4141 → 46, 4142 → 75, 4143 → 109, 4145 → 139 |
## Design

The [registration](../protocols/exchange-s04.md) fixed 48 fresh seed
blocks (4101–4148), each starting all six arms from the same 144 atoms
on a 16 × 16 torus. Each arm ran 384 transitions. Each tick began
with the same keyed shuffling rule within sixteen 4 × 4 tiles. Reduced
cleavage and stationary site heat during transport were common to all
arms. The engine never inspected measured construction levels.

| Arm | Extra exchange after shuffle | Reaction edges |
|---|---|---|
| S | None | Wrapped within each tile |
| E | Any intact chain | Wrapped within each tile |
| B | None | Global matching, only bonds allowed across boundaries |
| EB | Any intact chain | Global matching, only bonds allowed across boundaries |
| U | None | Global matching, all reactions and hops allowed |
| P | Only chains of at least four atoms | Wrapped within each tile |

Exchange uses an independent nearest-neighbor matching. A chain may
move into a vacancy across a tile boundary in either direction. Its
identity and ordered atoms move together. The four-atom cutoff in P
is a physical size filter. B and EB hold both sites unchanged when
a boundary edge would otherwise allow a hop or cut. A cross-boundary
bond creates a new molecule at the first endpoint. The intact parents
cease to exist. U permits transfer through hops and cleavage as well.

Each arm has 2,359,296 reaction slots. Wrapping edges, holding sites
and adding movement change realized exposure. The registered contrasts
estimate the effect of enabling exchange within each reaction policy.
They do not isolate transport from every change in local chemistry.

## Measurement and verification

The detector freezes the constructive level of a type at its first
confirmation after two intervals of survival. An identity census
checks confirmation clocks and levels. At each reaction, only types
confirmed on a prior clock qualify as precursors. The public
[receipt](../benchmarks/receipts/exchange-s04.json) records every
selected pair of different types sharing level two or three, including
blocked pairs. Each record gives the oriented parent types and molecule
IDs, birth tiles, current tiles, tick, child ID if any, fate and
first-confirmation credit. A tied first confirmation counts once per
type. Birth location refers to the specific molecule in the encounter.

All 288 scheduled keys started once and completed. The local journal matched
the public receipt. A full replay reproduced every row and event digest.
The S and U controls also reproduced the prior S03 histories on seed 3102.

From this checkout with Python 3.10 or newer, run

```sh
python3 benchmarks/exchange.py verify benchmarks/receipts/exchange-s04.json
python3 benchmarks/exchange.py replay benchmarks/receipts/exchange-s04.json
python3 benchmarks/exchange_trace.py
python3 benchmarks/exchange_plot.py
```

Verification checks receipt integrity, roster, pairing, route restrictions,
encounter counts and seed-level decisions. Replay also checks source
hashes and reproduces the full event digest and measurements for every
trajectory. To reproduce separately, run
`python3 benchmarks/exchange.py run campaigns/s04-reproduction` with an
existing parent and a fresh output directory. The local journal records
the roster, starts and outcomes. Replays provide no additional samples.
