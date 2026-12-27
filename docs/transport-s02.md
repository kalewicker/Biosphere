# S02-001 · Energy transport and encounter constraints

**Level three is reachable under the original local law.** It occurred
in 1 of 16 unmodified worlds and 19 of 256 trajectories overall. All
other trajectories reached level two. None exceeded three. The
[S01](scaling-s01.md) plateau was a finite-sample observation.

**No factor established an improvement** under the registered rule.
Reduced cleavage (D) cleared the effect-size threshold but missed the
corrected sign-test threshold. The clearest lead for another experiment
is whether longer-lived precursors benefit from more frequent encounters.

## Primary comparisons

Each seed contributes one difference per factor, averaging over the eight
matched settings of the other switches. The success criterion is at least
one confirmed type at level three or above by tick 384. Each off/on column
has 128 trajectories, with 16 independent seed blocks for inference.

| Factor | Off successes | On successes | Change in percentage points | Wins / losses / ties | Exact upper p |
|---|---:|---:|---:|---:|---:|
| Heat diffusion | 11 | 8 | −2.34 | 4 / 8 / 4 | 0.9270 |
| Extra movement | 12 | 7 | −3.91 | 5 / 8 / 3 | 0.8666 |
| Reduced cleavage | 3 | 16 | +10.16 | 11 / 3 / 2 | 0.0287 |
| Global shuffle | 5 | 14 | +7.03 | 10 / 4 / 2 | 0.0898 |

Passing required both ≥10 percentage points and a one-sided sign test
at p ≤ 0.0125 excluding ties. The negative estimates do not establish
harm. All 256 scheduled keys started once and completed. The local
journal matched the public rows. Replay reproduced all 256 trajectories,
including their event digests. Both control laws also reproduced the
S01 event digests, depth and novelty for seed 1101.

## Where encounters were lost

Across 98,304 transitions, at least one previously confirmed level-two
type was present 38,538 times. Two distinct types coexisted 10,128 times.
Only 145 of those transitions (1.43%) had such types on neighboring sites,
including periodic seams. The reaction matching selected 38 pairs.
Of these, 25 had compatible oriented ends and bonded. Twenty-one products
survived two full intervals, four disappeared earlier and none were
censored. Two trajectories each had two surviving products.

The following descriptive breakdown pools the four H and M settings
within each row (64 trajectories). Coexistence and adjacency count
transitions. Matches, bonds and survivors count pairs or their products.
The last column counts trajectories.

| Cleavage | Positions | Coexistence | Adjacent | Matched | Bonds | Survivors | Level three |
|---|---|---:|---:|---:|---:|---:|---:|
| Original | Local | 1,470 | 27 | 5 | 3 | 2 | 2 |
| Original | Shuffled | 707 | 12 | 2 | 1 | 1 | 1 |
| Reduced | Local | 5,109 | 35 | 6 | 5 | 3 | 3 |
| Reduced | Shuffled | 2,842 | 71 | 25 | 16 | 15 | 13 |

Reduced cleavage increased coexistence from 2,177 to 7,951 transitions
while total bonds formed fell from 94,378 to 33,999. With reduced cleavage,
shuffling gave fewer coexistence transitions but more selected pairs.
This is an exploratory interaction. Shuffling also changes access to heat.
The design cannot isolate encounter mediation from changes in turnover.

Heat diffusion moved 1,536,629 units cumulatively. Among oriented
chain–vacancy pairs eligible for cleavage apart from heat, the fraction
with local heat rose from 32.4% to 43.1%. Cuts rose from 40,792 to 57,238.
Extra movement produced 1,273,177 additional hops but only 18 selected
level-two pairs versus 20 without it. Movement volume alone is a poor
proxy for encounters between reusable types in these worlds.

## A local construction

In seed 2103, arm 0000, `CABABCBA` and `CAC` formed `CABABCBACAC` at
tick 81. `AB` and `CAC` formed `ABCAC` at tick 82. Those types qualified
at level two at ticks 83 and 84. At tick 85 the oriented bond
`CABABCBACAC` + `ABCAC` formed `CABABCBACACABCAC`. This chain persisted
to tick 87. Levels describe reuse of structural types, so copies can
participate after a type qualifies. This example establishes reachability
within the window. Sustained record growth remains open.

### First confirmation tick by seed and arm

Each entry gives an HMDX arm and its first qualifying tick. A dash
means no success in any of that seed's 16 arms.

| Seed | Arm → tick |
|---|---|
| 2101 | `0111` → 76, `1011` → 53, `1110` → 263 |
| 2102 | `0101` → 130 |
| 2103 | `0000` → 87 |
| 2104 | `0011` → 47 |
| 2105 | `1100` → 258 |
| 2106 | `0011` → 24, `1011` → 24 |
| 2107 | `1011` → 52, `1111` → 80 |
| 2108 | `0111` → 48 |
| 2109 | `0011` → 55 |
| 2110 | `0010` → 140 |
| 2111 | — |
| 2112 | `0011` → 69 |
| 2113 | `0011` → 41, `1011` → 52 |
| 2114 | — |
| 2115 | `0011` → 332 |
| 2116 | `1110` → 133 |

## What changed

The [registration](../protocols/transport-s02.md) fixed a complete factorial
design before launch. Each of 16 seeds (2101–2116) supplied one initial
16 × 16 grid of 144 atoms for all 16 arms. Every trajectory ran for 384
transitions. The four bits in each arm name read left to right as HMDX.

| Bit | When enabled |
|---|---|
| H | Move one unit of heat across matched neighboring sites from hotter to colder. For a gap of one, move the excess with probability ½. |
| M | Give chains an additional move into a neighboring vacancy on a separate matching. Heat stays at its site. |
| D | Veto three quarters of successful cleavage draws. A veto becomes a hop. Eligible cleavage probability falls from ½ to ⅛. |
| X | Shuffle chains and vacancies globally, keeping heat at its site. |

The engine applies X, H, M, then the usual reactions with D, using separate
random keys for each intervention. It checks atom identities and total
energy after each stage. No operation reads a construction level.
The detector freezes a type's level at first confirmation after two
intervals of survival. The analysis checks this against a second census
using molecule identities. A type already confirmed at a lower level
cannot be upgraded by a later assembly.

## Reproduction

From the checkout containing this [receipt](../benchmarks/receipts/transport-s02.json)
with Python 3.10 or newer, run

```sh
python3 benchmarks/transport.py verify benchmarks/receipts/transport-s02.json
python3 benchmarks/transport.py replay benchmarks/receipts/transport-s02.json
python3 benchmarks/transport_trace.py
```

Verification checks the digest, roster, pairing, count constraints and
recomputed summaries. Replay also checks source hashes and regenerates
every row, including its rolling event digest. For a separate reproduction,
use `python3 benchmarks/transport.py run campaigns/s02-reproduction` with
an existing parent and a fresh directory. The local journal records the
roster, starts and terminal outcomes. There are no retries. Replaying
the same seeds adds no independent evidence.

The post-run trace check reproduced all 19 first confirmations.
`transport_trace.py` rebuilds
confirmations directly from event reads and writes, checks event digests
and reports the first qualifying types and their level-two precursors.
It shares the engine with the original run.

## Proposed next test

Use fresh seeds to test the cleavage × mixing interaction directly, with
H and M fixed off. Compare the paired change from mixing under reduced
cleavage with the paired change under ordinary cleavage. Register a
sample size and interaction threshold before launch. Include a local
spatial control that varies encounter opportunities while tracking heat
exposure. This would test whether the pattern survives outside S02.
