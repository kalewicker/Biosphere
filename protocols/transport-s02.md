# S02-001 · Energy transport and encounters

## Registered design

Use the P11 law and S01 detector at 2cda609b6d270407a339c008f3291a3b27540959.
Run all 16 combinations of four binary switches for each seed 2101–2116
inclusive. Each of 16 independent blocks starts from the same grid across
its arms. Each arm uses side 16, 144 atoms, 384 transitions, every census
including tick zero, and survival two. No warm-up or early success. The
bit order is H, M, D, X. Zero means the original treatment at each step.

Apply enabled operations in this order before the ordinary edge reactions.

1. X permutes whole chains and vacancies, keeping site heat fixed as in S01.
2. H uses a separate keyed nearest-neighbor perfect matching. Transfer
   one unit from hotter to colder if the difference is at least two.
   For difference one, exchange the excess with probability 1/2. No
   transfer on ties. This also lets isolated heat move.
3. M uses another independent keyed nearest-neighbor matching. Exchange
   an occupied site with a vacancy on each mixed edge. Heat stays put.
   This gives an extra movement opportunity without an extra reaction.
4. D retains only one quarter of otherwise successful cleavage draws,
   with a separate keyed gate. Vetoes become ordinary hops. This lowers
   eligible cleavage probability from 1/2 to 1/8, keeping the original
   cut location on retained events.

Keep the same baseline matching and random keys for shared reaction
inputs, bond eligibility, species, energy and inventory accounting.
Neither transport nor reactions consult measured levels. The 0000 and
0001 arms must reproduce the corresponding S01 laws on test seeds.
X is a mixing control. In shuffled arms M acts after the permutation.
These factors can affect one another through site heat and occupancy.

## Decisions

The primary outcome per trajectory is any confirmed type of frozen
reuse level at least three by tick 384. A first qualifying instance must
survive two full intervals. Report every positive arm and first tick.
The unit of inference is the seed, never a tick, pairing or arm.

For each factor subtract the mean outcome with it off from that with
it on within each seed (eight contexts each). Require both a mean
increase of at least 0.10 probability units across all 16 seeds and an
exact upper-tail sign test against 1/2 among nonzero block contrasts
at p ≤ 0.05/4. All ties give p = 1. This tests directional consistency
assuming independent seed blocks. A passing factor warrants fresh
confirmation. Otherwise report no established improvement. A rare event
alone does not establish an effect. No selection by secondary outcomes.

## Descriptive checks

For every arm record maximum depth, persistent novelty, bond and cut
counts, heat moved, additional hops, vetoes and the following opportunity
counts. Immediately before reaction, count transitions with at least one
chain of a previously confirmed level-two type, at least two distinct
such types, and adjacency between different such types including seams.
Count selected pairs of distinct level-two types, compatible oriented
ends and actual bonds. Count their products surviving two intervals and
separate those still censored at the horizon. Distinguish survival from
first confirmation of a new level-three type. Count cleavage opportunities
with and without local heat. Factor contrasts on these counts are
descriptive only. Cross-check the detector against an identity census.

## Stopping and evidence

Fix 256 trajectories, one attempt per key, at most four concurrent
workers and a 20-minute launch deadline. Stop launching after a detected
failure and drain pending work. Preserve the roster, starts and terminal
outcomes. Any incomplete block, missing endpoint, inventory or energy
violation, mismatched pairing or detector disagreement blocks decisions.
Use a fresh output folder. No replacements or retries. Replay checks
reproducibility only and contributes no samples.
