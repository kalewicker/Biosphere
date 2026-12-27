# S01-001 · Scaling and saturation

**The 16 × 16 local worlds met the registered finite-window saturation
criterion.** All 32 reached reuse level two by tick 384. Only seed 1123
set a higher record after tick 192, rising from one to two. No arm reached
level three. The largest local grids still added a mean of 120.16 persistent
novel types during that last interval.

![Local reuse depth and persistent novelty on doubling time intervals](scaling-s01.svg)

The [registration](../protocols/scaling-s01.md) was committed as
[e526009](https://github.com/kalewicker/Biosphere/commit/e5260090b1636c2032a8417e63173924a8adf08e)
before the experiment. All 192 trajectories finished once, with no failed
or unstarted arms. The 960 readings represent **32 seed blocks**. Each
block includes three grid sizes, the two spatial conditions and five
successive censuses of each history. Initial occupancy is 9/16 throughout.
See the [chain law and detector](chemistry.md).

## Registered decisions

* **Spatial gain was below the target.** At tick 384, four times as many
  atoms on 16 × 16 as on 8 × 8 gave a mean gain of 0.09375 level. There
  were three wins, zero losses and 29 ties. The one-sided exact sign
  probability among non-ties was 0.125. The rule required both a mean
  gain of at least 0.5 and p ≤ 1/60.
* **Late records were rare.** One of 32 local 16 × 16 trajectories
  improved between 192 and 384. Against a 20% record-setting probability,
  the exact lower tail was 0.007131 and upper tail 0.999208. The lower
  tail passed the 1/60 threshold. At this denominator, zero or one gain
  qualifies for finite-window saturation, two through twelve leave the
  question unresolved and thirteen or more indicate continued growth.

The three one-sided tails share a 5% error budget under the registered
seed assumptions. The decisions concern a cumulative, integer-valued
maximum and these particular scales. They cannot establish a permanent
ceiling, absence of a smaller effect or lack of ongoing chemistry.

## Descriptive results

Entries in the five time columns are mean maximum confirmed levels.
Late gains count seeds setting a new record in the final doubling.
Novelty is cumulative through tick 384.

| Arm | Side | Atoms | 24 | 48 | 96 | 192 | 384 | Late gains | Novel types | Per atom |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Local | 4 | 9 | 0.78 | 0.94 | 1.13 | 1.19 | 1.25 | 2/32 | 26.53 | 2.95 |
| Local | 8 | 36 | 1.03 | 1.19 | 1.53 | 1.69 | 1.91 | 7/32 | 96.25 | 2.67 |
| Local | 16 | 144 | 1.41 | 1.84 | 1.94 | 1.97 | 2.00 | 1/32 | 290.56 | 2.02 |
| Shuffled | 4 | 9 | 0.91 | 1.06 | 1.19 | 1.34 | 1.47 | 4/32 | 32.19 | 3.58 |
| Shuffled | 8 | 36 | 1.13 | 1.44 | 1.72 | 1.81 | 1.97 | 5/32 | 117.03 | 3.25 |
| Shuffled | 16 | 144 | 1.38 | 1.75 | 1.91 | 2.00 | 2.00 | 0/32 | 358.84 | 2.49 |

The 16 × 16 local arm reached a mean level of 1.84 at tick 48, close
to the 8 × 8 arm's 1.91 at tick 384. At equal exposure of 13,824
atom-ticks, the 16 × 16 local result at tick 96 exceeded the 8 × 8
result at tick 384 by only 0.03125. The equivalent shuffled difference
was −0.0625. At 3,456 atom-ticks the local means in increasing side
order were 1.25, 1.53 and 1.41. Equal exposure changes elapsed time
and does not hold reaction counts fixed.

At the last census, local minus shuffled depths were −0.219, −0.063
and 0.000 for sides 4, 8 and 16. The largest local worlds averaged 760
joins and 649.81 cuts, leaving 110.19 bonds. Their shuffled counterparts
averaged 611.91 joins and 498.88 cuts, leaving 113.03 bonds. The public
[receipt](../benchmarks/receipts/scaling-s01.json) retains the seed-level
readings, depth histograms, event digests and all contrasts.

## Exploratory check after scoring

To advance from level two to three, two different types already confirmed
at level two must participate in the same bond. The
[opportunity audit](../benchmarks/scaling_audit.py) replayed all 64
largest-grid histories. It checked their event digests and reconstructed
depth and novelty at every registered reading from chain identities and
bond inputs, separately from the shared tracker. It uses the same engine.
These counts were added after observing the results and do not change the
registered decisions.

| Pre-reaction condition, counted once per transition | Local | Shuffled |
|---|---:|---:|
| All transitions | 12,288 | 12,288 |
| At least one chain of a confirmed level-two type | 3,874 | 3,246 |
| At least two distinct such types present | 768 | 437 |
| Distinct such types on adjacent sites | 0 | 12 |
| Selected together by the matching | 0 | 1 |
| Formed a level-three candidate bond | 0 | 0 |

Adjacency includes periodic seams and is measured after any shuffle,
before reacting. The one matched pair in the shuffled arm had incompatible
ends. These data suggest limited opportunities for reuse. Whether changing
encounter rates alone would raise depth remains open. The shuffle changes
access to stationary heat too.

## Verification

From the checkout with Python 3.10+ and the sources at this result:

```sh
python3 benchmarks/scaling.py verify benchmarks/receipts/scaling-s01.json
python3 benchmarks/scaling.py replay benchmarks/receipts/scaling-s01.json
python3 benchmarks/scaling_audit.py
python3 benchmarks/scaling_plot.py
```

Verification checks the receipt digest, cohort and recomputed summaries.
Replay additionally requires matching source hashes and repeats all
trajectories, comparing the per-clock event chain and all five readings
for each. The SVG is regenerated from the receipt. For a fresh reproduction
use `python3 benchmarks/scaling.py run campaigns/s01-reproduction` with an
existing parent and a new output directory. Its journal records the roster
and each start and outcome. Unstarted entries are the roster minus starts.
There is no automatic retry. Replays provide no new samples.

The S01 driver extends the P11 census envelope for the exact registered
sizes and horizon. It streams layers through a digest and retains
observations for the original persistence detector and identity check.
The regular CLI and archive size limits are unchanged.
