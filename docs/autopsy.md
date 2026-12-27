# Plateau diagnosis in planted assemblers

## Fixed protocol v1

The primary endpoint is maximum confirmed reuse level at tick 48,
with survival two, join probability one and the P8 clock. Use seeds
101–106 for screening and 201–206 for single confirmation. Reserve
301–306 for pair confirmation. Never replace a parent. Reject resource
stops, incomplete histories and invalid instruments before diagnosis.

At tick 30 compare the cohort mean running best with the means at 36,
42 and 48. Call a plateau only if none beats the tick 30 value by more
than the tick 30 range across the six independently seeded parents.
This is a finite resolution rule. It can pass despite small gains.
Branch after tick 12, before all three windows. Require an exact sham.
For each proposed change also run the altered recipe from initialization.

The four available actions multiply live capacity by four, divide decay
by 25, multiply the distinct type budget by four, or use every eligible
scheduler offer. Screen each action on the first two parents. Then buy
eight additional paired comparisons using the existing allocator's
expected reduction in effect uncertainty for the smaller of the two
depth gains. Every fourth additional allocation is uniformly randomized
from remaining actions with a fixed seed. Take the next unused parent
for that action. No repeats within an action.

Require at least two thirds of tested parents to improve strictly in
both timings and a mean gain of at least one level for each timing.
Select the largest smaller mean gain, breaking ties by action name.
Apply the same thresholds to all six fresh confirmation parents.
If no single confirms, repeat on all six unordered pairs. Otherwise
stop. An unconfirmed case returns unexplained. The benchmark passes
only for four correct single diagnoses and an unexplained timer.

## Reproduction

Run the fixed five-case benchmark with the [CPU build](../README.md#build-and-run).
Use new export and project paths.

```sh
biosphere project autopsy --export build/autopsy.json
biosphere project submit campaigns/autopsy examples/autopsy.json
biosphere project run campaigns/autopsy
biosphere project report campaigns/autopsy
```

The direct command prints a summary with an export, or full JSON without
one. The [campaign template](../examples/autopsy.json) runs the same panel
as one CPU task, binds its implementation at submission and reruns the
panel to verify the complete report. Inspect the attempt's
`result/report.json`. The benchmark returns a failure if any diagnosis
misses its scoring key. Replay uses the same seeds and earns no extra
replicates. The task has one attempt. A missing report on interrupted
execution cannot pass verification.

## How the decision is made

The [world adapter](../runtime/autopsy_panel.py) owns the fault setting,
checkpoints, private counters and scoring key. The
[decision function](../runtime/autopsy.py) calls a request interface with
a seed, actions and timing. It receives the stop reason and public events.
Only after all decisions does the adapter compare them with the labels.
The published report includes both. This is a code-level separation
within one process. It does not provide independent custody of the labels.

* A stopped parent blocks diagnosis. The detector checks the four initial
  atoms, complete clock sequence, links and consumed inputs. It compares
  every confirmed type's level and first confirmation tick with a direct
  census of balanced event trees using public producer links. The
  assembler has no spatial radius and uses the full event stream. This
  test assumes the simulator delivers all events. An incomplete or
  malformed instrument, absent endpoint or still-growing cohort cannot
  produce a diagnosis.
* Each [checkpoint](../engines/assembler/world.py) is an in-memory copy
  including inventory, birth records, prefix, producer depths and offer
  count. A sham resumes without changes. Its public event digest and
  private ledger digest must both match the uninterrupted parent. Every
  treated fork also has to match the prefix through tick 12. A failed
  sham or incomplete treatment aborts the experiment.
* Each decision records its seed, changes, allocation method, available
  scores, event digests, levels and gains. The first gain compares the
  fork with its matched sham, the second compares the changed start
  with the original. The sham and original are interchangeable after
  exact replay. All arms use the same keyed random draws where the
  underlying events correspond.
* The adaptive phase uses the [allocation model](../runtime/allocation.py)
  with effect scale and weight one, zero tick price and 84 transition
  ticks per additional comparison. Random draws use seed 9001 in each
  stage. The number of trials per change can vary. Confirmation uses a
  fixed denominator and disjoint seeds. Only the best qualifying candidate
  per stage receives confirmation. Pair success identifies a joint
  intervention and does not establish a statistical interaction.

## Reference results

The [calibration worlds](assembler.md) gave the following cohort means
and held-out gains. Joint wins require improvement in both timings.

| Planted fault | Mean depth at ticks 30, 36, 42, 48 | Spread | Decision | Fork gain | Start gain | Joint wins |
|---|---|---:|---|---:|---:|---:|
| Population limit | 3.33, 3.50, 3.67, 3.83 | 1 | Capacity | +1.50 | +1.33 | 4/6 |
| Fast decay | 0.67, 0.67, 0.67, 0.67 | 1 | Protection | +4.00 | +4.17 | 6/6 |
| Type limit | 1.67, 1.67, 1.67, 1.67 | 1 | Diversity | +3.17 | +3.33 | 6/6 |
| Scheduler starvation | 2.17, 2.50, 2.83, 2.83 | 1 | Throughput | +2.67 | +2.17 | 6/6 |
| Hidden timer | 3, 3, 3, 3 | 0 | Unexplained | — | — | — |

Across the five cases the runner checked 54 shams, screened 80 single
comparisons and 20 pair comparisons, and ran 24 held-out comparisons.
The timer had no qualifying single or pair. The separate intact control
grew from 5.00 to 5.83 with zero initial spread and skipped treatment.
The [tests](../tests/contract/autopsy.py) also cover a synthetic pair-only
rescue, a screening gain that vanishes on new parents, resource stops,
bad observations and sham divergence.

These are bounded intervention responses in deliberately impaired
assemblers. The range rule tolerates some ongoing growth and a broad
range can hide a trend. The gains are descriptive, with no population
significance claim. An unexplained case may have a cause outside the
menu. Spatial mixing, other substrates and diagnosis from arbitrary
native archives remain open.
