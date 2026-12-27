# Substrate combination search v1

## Fixed benchmark protocol

Use four output profiles and four input profiles. Each of two producers
and two receivers retains a normal and a constrained setting. Isolate
the profiles first. Use observed supply and socket demand to propose
one mapping per compatible pair of settings. Draw one random alternative
from the other 23 permutations for each proposal.
Screen both at one pulse every four, two and one ticks. Preserve every
row, including empty inputs and ineffective connections.

* Isolate and screen through tick 24 on seeds 401 and 402. Allocate eight
  extra short comparisons on seed 403, six by current rank and two by
  random sampling without replacement. Freeze the best proposal or
  random alternative per pair, including pulse interval, and the overall
  winner before evaluating longer histories.
* Use maximum confirmed reuse level with two survival intervals. Record
  an empty history as null and assign zero construction credit. Compute
  the smaller of the mean paired gains above the stronger isolated half
  and above a seed-shuffled port permutation. Break ties by mean confirmed
  types above level zero, then stable candidate key.
* Evaluate all 16 frozen pairs on seeds 501–504 through tick 48. Require
  Spearman rank correlation at least 0.70 using average ranks for tied
  primary scores. Undefined correlation fails. Never rerank for selection.
* Confirm the frozen winner on seeds 601–606 through tick 48. Require
  the original split assembler at full transfer, reproduction of the
  intact public history on each seed, both mean gains at least one level,
  and strict gains over both controls on at least four of six seeds.
  No third substrate is admitted by this benchmark.

## Reproduce the search

Use the [CPU build](../README.md#build-and-run) on PATH and fresh paths.

```sh
biosphere project combination --export build/pairing.json
biosphere project submit campaigns/pairing examples/combination.json
biosphere project run campaigns/pairing
biosphere project report campaigns/pairing
```

The first command prints the winner, checks, gains and rank correlation.
Omit the export option for full JSON on stdout. The [project
template](../examples/combination.json) runs one bounded CPU task with
one attempt. It verifies the attempt's `result/report.json` by repeating
the entire search and comparing the canonical reports. A failed benchmark
returns a nonzero status. A replay adds no new observations.

## What is searched

The [port adapter](../engines/assembler/ports.py) wraps the [split
assembler](assembler.md). Profiles are authored variants of the same
producer and reactor. These eight settings deliberately span both
productive and nearly inactive regimes.

| Substrate variant | Normal profile | Constrained profile |
|---|---|---|
| Full maker | s1 emits four types | s3 emits three |
| Narrow maker | s0 emits two types | s2 emits one |
| Fast joiner | r2 joins with probability 1 | r0 joins with probability 1/8 |
| Slow joiner | r3 joins with probability 1/16 | r1 joins with probability 1/64 |

Solo assays census every clock, verify the declared supply and check for
independent construction. A maker accumulates primitive types without
joining. An empty receiver exposes unmet demand. With no input, the
receiver has no confirmed type to track. These diagnostics address the
split world's known failure modes directly. The [plateau protocol](autopsy.md)
requires a measurable endpoint and cannot diagnose an empty receiver.

The [selector](../runtime/combination.py) matches opaque type keys to
sockets, without using the table's probabilities or an answer key.
A proposal predicts that two or more distinct types can enable joins.
One-type profiles remain as negative controls. For each pair the planner
also samples a different permutation using RNG seed 701. Inactive lanes
can make distinct permutations functionally equivalent. Both candidates
can win. Weak, medium and strong transfer send a pulse every four, two
and one ticks respectively, starting at zero.

A second randomization supplies the shuffle baseline. Each replicate
draws a uniform four-lane permutation keyed by its seed. The permutation
is shared across candidates, held constant for the run and can match a
proposed wiring by chance. Wrong-type inputs are rejected. The report
counts offered, delivered and rejected tokens. This preserves offers and
pulse timing, while delivered volume and diversity can change. Identical
conditions reuse the same result. For a separate order check, confirmation
also reverses the accepted batch without changing its contents.

## Selection and evidence

The screen covers 16 pairs × two wirings × three strengths, with 192
initial comparisons. The six highest-ranked configurations and two random
others (RNG seed 702) get a third seed. The report binds all plans, rows,
frozen configurations and the winner in a selection digest. Long runs
use the locked choices. Their results never enter the selection score.
The [benchmark scorer](../runtime/combination_panel.py) checks the chosen
pair and exact reference histories after selection.

The full maker and fast joiner at every tick won with cable destinations
`[2, 3, 0, 1]` in zero-based output order. Its short score of 4 tied the
three-type maker on the same receiver. The tie-break was 18 versus 10
confirmed types above level zero. The 64 longer calibration comparisons
gave Spearman correlation 0.939 across the 16 settings. A supplementary
check excluding all four one-type settings gave 0.852. These are ranks
of related configurations, with shared seeds and controls.

| Confirmation seed | Winning depth | Shuffled depth | Delivered to winner | Delivered after shuffle |
|---:|---:|---:|---:|---:|
| 601 | 6 | empty | 196 | 0 |
| 602 | 6 | 0 | 196 | 49 |
| 603 | 5 | 0 | 196 | 49 |
| 604 | 6 | empty | 196 | 0 |
| 605 | 6 | empty | 196 | 0 |
| 606 | 5 | 1 | 196 | 98 |

All six beat both controls. Mean gains were 5.67 levels above isolation
and 5.50 above shuffled wiring. Reversing the delivered batches left
depth and the number of constructed types unchanged. In the initial
implementation, delivery in cable order failed exact event replay on all
six seeds despite matching event sets. Restoring maker birth order fixed
that discrepancy, with the same winner, rank correlation and gains.

### Supplementary volume control

After seeing the shuffled delivery counts, we added a diagnostic that
keeps the shuffled quota at every tick. It rotates through the source
types and routes the selected tokens to compatible sockets. It has no
role in selection or the acceptance checks. In seeds 602, 603 and 606
the same delivery schedules now reached depths 4, 2 and 5 respectively,
compared with 0, 0 and 1 under the fixed shuffled wiring. The other
three schedules delivered nothing in either condition. This suggests
that which types get through matters even at equal volume. The comparison
also changes token identities and the timing of individual types. Three
informative schedules cannot isolate or quantify a general diversity effect.

The search uses live Python assembler ports. It does not yet discover
arbitrary SDK providers, test unrelated engines or establish that adding
more substrates will improve construction.
