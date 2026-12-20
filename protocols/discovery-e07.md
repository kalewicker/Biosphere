# E07 v1 · Fixed short-horizon selection design

This is an engineering acceptance study. Freeze this design and [its settings](../examples/discovery-e07.json) before inspecting any outcome. An uninterrupted run and a replay interrupted in selection are two executions of the same 432 logical trials. Never pool their observations. No parameter search, replacement draws or outcome-dependent retries.

## Proposals and budget

- Run a synchronous binary outer-totalistic automaton on a periodic 16 by 16 grid. Sample 64 distinct rules uniformly without replacement from 130,560 possibilities. Index i maps to birth mask 2 × (1 + floor(i/512)) and survival mask i mod 512. Bit k controls a cell with k live Moore neighbors. Birth at zero is excluded, so extinction is absorbing.
- For each seed, choose 64 live sites without replacement in row-major order. All rules use the same grid for a given seed. The three discovery and five validation seeds are disjoint. Only initialization and selection use random draws.
- A stream word is the first eight bytes of SHA-256 of the UTF-8 string `E07-v1/70017/domain/counter`, interpreted as an unsigned big-endian integer. Domains are `rules`, `initial/SEED` and `promotion`. Each counter starts at zero. For pool size n, reject words at or above 2^64 − (2^64 mod n), then remove the item at index word mod n, keeping remaining order. Rule and initial pools start in ascending order. Record proposal order and selection draws including rejections.
- Run 192 discovery trials to tick 8. Each promoted rule has five fresh parents to tick 24. From each parent's tick 8 start an unmodified control and a perturbation toggling (8,8) once before tick 9. Each child computes 16 further updates. Maximum 192 + 80 + 160 = 432 logical trials, 6,016 grid updates, 1,540,096 cell updates. One CPU worker at a time, five seconds per trial, no retries. Retain failures. Incomplete discovery blocks selection. A failed parent blocks both children. Missing outcomes are never scored as zero.

## Selection

For each live site encode its eight neighbors up to rotation and reflection of the square. The minimum row-major bit mask over the eight symmetries is the structural type, with the northwest bit least significant and the center omitted. There are 51 possible types. No object IDs enter the score.

At each tick 5 through 8, score expected type richness in a draw of 12 live sites without replacement. For total N and type counts k, sum 1 − C(N−k,12)/C(N,12) over present types. Use exact integer combinations and floor the sum to millionths at each tick. A complete census with fewer than 12 live sites scores zero by design. Sum over all twelve seed/tick observations. Rank descending, breaking ties by proposal order. Select the first eight. Draw eight uniformly without replacement from the remaining 56 in original proposal order. No validation data may enter the ranking. Record all 64 memberships and the rationale for each.

## Endpoints and checks

Measure survival as any live cell at tick 24. Count distinct structural types first seen at ticks 9–22 and present at their first appearance and both following ticks. Include history through tick 8 in the seen set. The perturbation's post-edit tick 8 can establish prior presence, never a discovery. Types first seen at 23–24 are pending. An absent type that returns is not new. This measures local pattern retention over two intervals, not indefinitely sustained novelty.

Report validation parents by policy and by rule, plus paired control and perturbation outcomes. Check every control against its parent's entire suffix. The control duplicates the reference trajectory and supplies no additional independent replicate. Report the number of available observations and missing outcomes. The baseline samples the non-selected remainder. Neither cohort represents all 64 rules. Reserve an independent future study for any claim suggested by these results.

Interrupt a separate acceptance execution after committing the fourth random pick. Resume using the frozen inputs and committed receipts. Require the same proposal order, ranked scores, random stream, selected IDs and final deterministic results as uninterrupted execution. Distinguish blocked, failed and unstarted work from success.
