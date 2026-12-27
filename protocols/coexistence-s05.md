# S05-001 · Parallel production and constructive coexistence

## Fixed design

Use S04 arm E at f45e07d14afac48963b39a7cb9a3b80e222971b4 in two
16 × 16 chambers. Use 32 paired blocks (5101–5132 inclusive), each
with six arms. Chamber random seeds are the block seed and that seed
plus 10000. At each capacity use the same two initial states across
schedules. Start with 144 (L) or 224 (H) atoms per chamber, nesting the
smaller inventory in the larger by site, identity and species. This
changes density and initial energy together with material capacity.

Run ticks 0–192, with 256 reaction slots per transition across both
chambers. After the two S04 tile shuffles and internal exchanges,
before ordinary within-tile reactions, apply one of these schedules.

* I keeps the chambers physically isolated.
* C connects them every transition.
* D keeps them isolated through tick 96 and connects them at ticks 97–192.

An open connection selects 16 distinct corresponding sites using a
keyed permutation shared across capacities and schedules. At each,
swap an intact chain with a vacancy in either direction when possible.
Leave site heat fixed. No feedback from measured levels or events.
D and I must have identical event prefixes through tick 96. Check
the L isolated histories against S04 E on a prior seed before launch.

## Decisions

Use the S04 detector over the combined census with survival two,
first-confirmation freezing and an identity cross-check. The primary
outcome is any post-reaction census at ticks 0–191 with at least two
different confirmed level-three types simultaneously alive, even in
separate chambers. This leaves a transition for potential interaction.
Report tick 192 separately. Copies of one type do not suffice.

Test H minus L averaged over three schedules within each seed, and D
minus C averaged over two capacities within each seed. For each require
mean ≥0.10 over 32 seeds AND one-sided exact sign p ≤0.025 on nonzero
block differences (all ties p = 1). These test direction and magnitude
separately. This bounded screen has low sensitivity to rare effects.
No replacement contrasts. I is a matched physical isolation control.
No pooling across seeds as a single world.

## Diagnostics and stopping

Report first level-three and level-four confirmations, number of types,
peak simultaneous diversity, overlap intervals and total and longest
duration, same-chamber and same-tile availability, and overlaps spanning
the opening. Record distinct level-three reaction pairs, compatibility,
products, survival to +2 and censoring. Record transfers, material moved,
bonds and cuts. For each isolated arm also run the detector separately
per chamber, compare independent overlap and count production in both.
The shared detector can credit a type learned elsewhere. Physical
separation does not guarantee independent measurement.

Use a fresh roster and append-only journal. One attempt for each of
192 keys, at most four workers and 20 minutes to launch. On detected
failure stop launching and drain pending tasks. No early success, retries
or substitutions. Block decisions on missing rows, pairing or prefix
failures, detector disagreement or failed inventory or energy checks.
Replay checks reproducibility only.
