# Matched developmental exposure (EVO09)

The [CPU assay](../engines/neural/development.py) uses the [E09 worker](neural-e09.md)
and checks every native action and state against the integer oracle. Run it
after building the CPU preset.

```sh
bin=build/cpu-dev/biosphere
"$bin" project development > build/development.json
"$bin" project development --verify build/development.json
ctest --preset cpu-dev -R '^mind_development$' --output-on-failure
```

Verification reconstructs the fixed experiment with the oracle, including
world settlement, held-out scores and interventions. Each of eight founders
starts from the same encoding, sensor order and weights in all three arms.
All grow at trials 16 and 32 and prune by usage at 48. Every learner sees
64 A cases followed by 64 B cases. The A target is the majority of bits
0–2 and B uses bits 2–4. Each tick and patch has a unique 12-bit cue for
each direction. Generation reserves the entire original E09 deck.

## Three sources of experience

* **Isolated** learners receive generated lessons with alternating targets
  balanced within task. Their actions cannot change the curriculum.
* **Interactive** learners start one per patch on an eight-patch ring.
  They sense a cue encoding the richer neighboring direction, with ties
  going right. Each predicts a direction and moves one step. All arrivals
  consume up to one unit each, limited by patch stock. Every third patch
  receives up to two units on a rotating schedule, capped at five. The
  next observation depends on the new location and shared remaining stock.
  Learners receive supervised direction feedback. Consumption changes the
  environment and does not directly reward or eliminate individuals.
* **Recorded** learners receive the next founder's complete interactive
  tape in cyclic order. This preserves the full population distribution
  of inputs and labels, while changing their assignment to founders.
  The recipient's actions have no effect on subsequent cues. An additional
  replay on each founder's own tape must exactly reproduce its live actions
  and trained state. These replays add no independent observations.

At every tick except the last, reverse one actuator after prediction and
recompute settlement with the other seven moves fixed. Compare the next
cue with the original before discarding the branch. In this fixture all
1,016 reversals change the mover's cue and 176 change a peer's cue. Each
recorded recipient continues to read its fixed tape. No counterfactual
state enters training.

## Transfer and reversible lesions

After training, temporarily remove the unit with largest absolute weight
(lowest ID on ties). Teach the remaining units on 16 fresh B cases, return
the original unit with its saved weight and usage, then teach 16 further
cases. Retain the other units' adaptation. The sham runs all 32 cases with
six units. After every branch is fixed, score seven saved states against
the same 256 A and 256 B held-out cases without feedback. The report
preserves the immediate lesion, adaptation and release measurements.

| Experience | Trained A | Trained B | Recovered B | Sham final B |
| --- | ---: | ---: | ---: | ---: |
| Isolated | 1215/2048 | 1373/2048 | 1381/2048 | 1404/2048 |
| Recorded | 1225/2048 | 1376/2048 | 1348/2048 | 1405/2048 |
| Interactive | 1295/2048 | 1354/2048 | 1444/2048 | 1408/2048 |

Each trajectory has 1,536 training input bits, 128 action and feedback
opportunities and 768 training unit presentations. Repair adds 176 unit
presentations and sham adds 192. The two branches match trials while the
masked unit is inactive. All three experience arms use identical budgets
within each branch. Probes add 20,480 unit presentations for a total of
21,616 per founder per arm. This accounts for learner work only. World
updates, validation replays and diagnostic interventions are excluded.

These fractions describe fixed tasks in one shared population. The
recorded contrast includes founder-to-tape assignment. The isolated
contrast also changes lesson order and class balance. Neither identifies
a general advantage of embodiment or supplies independent population
replicates.
