# E09 · Learning, retention and lesion controls

The [design](../protocols/neural-e09.md) and [settings](../examples/neural-e09.json) were committed at `4dc8ba0` before scoring. The [CPU receipt](../benchmarks/receipts/e09-cpu.json) contains the counts, per-founder B scores and evidence digests.

For the separate delayed-cue and inherited-weight controls, see
[EVO07 and MET09](learning.md). The fixed E09-v1 study remains unchanged.

## Reproduce

Build the CPU preset and run from the repository root. Use a fresh destination.

```sh
python3 -m engines.neural run campaigns/neural
python3 -m engines.neural replay campaigns/neural/checkpoint.json
python3 -m engines.neural verify campaigns/neural
```

The native worker loads signed cues into sparse recurrent units. Two updates halve the rates before the output decision. The Python oracle computes each delayed sign directly and uses the signed prediction error for its weight update. The runner compares every action and every returned model with the oracle. Training accepts only the specified cue sequences at the specified episode boundaries. All training, lesion and sham branches finish before the worker sees any test cue. Evaluation jobs omit feedback and must return the same state.

Inspect `splits.json` for the cues and `states.json` for the networks. Each active unit ID indexes one sensor in the founder's permutation. Each episode starts with fresh activity. The episode-40 checkpoint carries all 40 networks, including usage traces before pruning, sensor assignments, initial weights, removal order, counters and the next unit ID. Replay checks the prefix independently, reconstructs from the checkpoint and matches the remaining training actions and states at episodes 64 and 128.

The local archive also contains training actions, all predictions, per-founder results and the aggregate report. Offline verification rebuilds these from the Python oracle without launching the native worker. The contract test independently counts correct answers using bit masks for each task.

## Held-out accuracy

Each entry is a percentage across eight matched founders with 256 test examples per task. The same cues are reused across founders, interventions and time points. The final two columns follow 32 extra training examples on B in the damaged or intact branch.

| Model | A after A | A after B | B after B | B immediately after lesion | B after repair | B after sham training |
|---|---:|---:|---:|---:|---:|---:|
| Developmental | 71.14 | 47.22 | 71.04 | 61.91 | 63.67 | 71.92 |
| Random pruning | 67.14 | 44.73 | 59.08 | 60.99 | 63.23 | 63.23 |
| Static six | 68.31 | 53.47 | 69.34 | 62.60 | 62.74 | 71.00 |
| Static four | 66.16 | 47.71 | 61.62 | 61.08 | 64.70 | 63.53 |
| Frozen six | 53.61 | 53.61 | 42.87 | 44.43 | 44.43 | 42.87 |

Developmental minus static six on the primary B endpoint was +35 correct answers across 2,048 predictions. The paired differences in founder order 901–908 were −22, −6, +48, −7, −2, 0, +10 and +14. Founder 903 alone accounts for more than the net difference. The developmental model lost 490 correct A responses after B training, compared with 304 for static six. B accuracy after developmental repair remained 169 correct responses below the trained sham branch.

These findings describe a fixed task pair and eight founder permutations. The cue combinations on the five signal bits recur across splits. Held-out cues have new nuisance bits. Growth changes sensor coverage and lifetime usage favors older units. The work proxy matches active unit presentations, excluding pruning costs. Damage removes one active unit, so repair and sham receive the same examples but perform different amounts of work. The assay cannot establish a general developmental advantage or recovery mechanism. It covers CPU learning and replay only.
