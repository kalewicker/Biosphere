# E09 v1 · Development, retention and repair

Freeze this [CPU comparison](../examples/neural-e09.json) before scoring any held-out data. Engineering acceptance requires exact replay, frozen evaluation and complete paired results. There is no minimum accuracy gate. Use all eight founders and all five arms once. No selection of successful seeds, retries, tuning or adaptive stopping.

## Examples and matching

A cue contains 12 signs. After two blank ticks, predict the majority sign of sensors 0, 1, 2 for A or 2, 3, 4 for B. No task ID is sensed. Each block covers all 32 patterns on the first five sensors exactly once. For each pattern permute the 128 nuisance codes independently and assign a different code to each block, in order train A (2 blocks), train B (2), repair B (1), test A (8), test B (8). Thus every split is balanced and no full cue occurs twice. Shuffle within each block. All founders and arms see the same examples in the same order.

Use ascending SHA-256 of UTF-8 `E09-v1/domain/index`, breaking ties by integer index. Domains are `noise/PATTERN`, `order/BLOCK` (global zero-based block), `sensors/FOUNDER`, `weight/FOUNDER` and `prune/FOUNDER`. The least significant cue bit is sensor 0. Each set bit denotes +1. Initial weights are +1 for odd last digest bytes and −1 otherwise, indexed by unit ID.

## Network and controls

Unit IDs 0–11 index a founder's permutation of sensors. Only active units are instantiated. Each has one sensor input, one recurrent self edge and one plastic output edge. Load signed rate ±4 on the cue, halve on each blank tick, then threshold the weighted sum at zero (ties predict +1). Reset activity between episodes. The hidden features are fixed. On an incorrect training action add minus the action times each final rate to its output weight and clip to ±16. Accumulate the absolute pre-update output contribution per unit as a lifetime usage trace during plastic training. No updates to weights, traces, schedule or structure during testing.

- Development starts with four units. Append two fresh IDs after episodes 16 and 32. After episode 48 remove the two lowest traces, breaking ties by smallest ID. Keep the survivors for all later tasks.
- Random pruning uses the same schedule and removes the first two IDs in the founder's prune permutation of the eight active units.
- Static six matches final size and total active unit presentations during initial training (768). Static four matches starting size. Frozen six keeps the static six initialization untrained. All shared IDs start identically.

Train 64 A then 64 B episodes without resetting learned state. Save a committed episode-40 boundary including the next ID, topology, traces, weights, founder, arm and schedule position. Require exact continuation including pruning. Report active unit presentations as a work proxy, excluding evaluation and structural overhead.

## Frozen endpoints

Score each task on its own 256 held-out cues before training, after A and after B. Primary endpoint is correct B predictions after B. Report transfer as B after A minus initial B and forgetting as A after A minus A after B. Each contrast reuses identical test cues. Scores across founders share examples.

Fork after B. Silence the largest absolute output weight by removing that unit permanently, breaking ties by smallest ID. Keep an untouched sham. Score immediately, then expose both to the same 32 fresh B repair examples under their original learning rules. Score both tasks again. Report B recovery as post-repair minus immediate, alongside sham change. Test labels are for scoring only. Repeated endpoints and replay executions contribute no extra independent samples. This small deterministic assay supports engineering comparisons only.
