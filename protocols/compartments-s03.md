# S03-001 · Spatial organization, persistence and permeability

## Fixed design

Freeze S02 at 3c7574aced46cfc675578982a61e99788e949946. Run 48 fresh
seed blocks (3101–3148), seven arms each. This is a bounded screen with
48 independent contrasts per question. It can resolve six unanimous
nonzero blocks at the thresholds below, with limited sensitivity to
rare or opposing effects. Use identical initial grids within a block,
16 × 16, 144 atoms, ticks 0–384, survival two, no warm-up. No added
heat diffusion or vacancy movement.

* L, G, DL, DG reproduce S02 arms 0000, 0001, 0010, 0011. G shuffles
  globally before reaction. D reduces eligible cleavage from ½ to ⅛.
* C0, C25, C100 all use D. Divide the grid into sixteen fixed 4 × 4
  tiles. Before each reaction matching, uniformly permute chains and
  vacancies within each tile using the same keyed ordering across C arms.
  Heat stays at its site. Use the ordinary matching direction, phase
  and orientation. When closed, wrap each edge crossing a tile boundary
  back around the same tile, forming independent tori. When open, use
  the original global torus. Open on 0%, keyed probability 25%, or
  100% of clocks respectively, with one gate for the whole grid.
  These are imposed compartments. No rule uses type levels.

All arms have 128 oriented reaction slots per tick with identical
chemistry apart from D. Match site heat policy and reaction budgets,
record realized heat exposure and occupied pairs separately. Check atom
inventory and energy throughout, and per tile in C0. Verify the four
reference histories on a prior S02 seed before launch.

## Decisions

Score Y = 1 for any confirmed type at level ≥3 by tick 384, otherwise
zero. Freeze levels as in S02. Compute two predeclared seed differences:

1. (DG − DL) − (G − L), confirming the direction of the S02 interaction.
2. C25 − C100, testing whether intermittent confinement helps compared
   with the same local shuffle and unrestricted reaction edges.

For each require mean ≥0.10 across 48 seeds AND one-sided exact sign
p ≤0.025 on nonzero differences under equal sign probability (all ties
p = 1). This tests consistency of direction, separately requiring a
material mean. No arm substitution. Report every first level-three and
level-four confirmation tick. No inference on secondary outcomes.

## Diagnostics and custody

At each post-reaction census enroll each molecule once when its type
is confirmed at level two, including copies. Among those with eight
further clocks available count uninterrupted identity survival to +8
and continuous residence in the enrollment tile at every census through
+8. Report late enrollments separately. Before reactions count clocks
with distinct confirmed level-two types globally and in a common tile,
selected distinct level-two pairs, resulting bonds and products surviving
two intervals, including a separate count of right-censored products.
Record cross-tile slots, occupied pairs, hot and cold cleavage opportunities,
bonds and cuts. Tile labels also apply to controls. These are diagnostics
of organization and exposure, not proof of mediation.

One fresh directory, 336 scheduled keys, four workers maximum, 20-minute
launch deadline. Journal roster, starts and terminal results. Stop new
launches on detected failure and drain pending workers. No retries,
replacements or early success. Block decisions on missing or mismatched
rows, detector disagreement, failed conservation or incomplete histories.
Replay checks event digests and outcomes without increasing sample size.
