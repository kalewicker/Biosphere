# Local learning in point circuits

The [two-cell example](../../examples/neuro-reward.json) isolates the effect of delayed reward. From the repository root, run the CPU reference and inspect the final contact state.

```sh
bin=build/macos-metal
"$bin/biosphere" substrate examples/neuro-reward.json > "$bin/reward.json"
python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["checkpoint"]["body"]["learning"])' "$bin/reward.json"
python3 -I -B tests/contract/neuro_learning.py "$bin/biosphere" cpu
python3 -I -B tests/contract/neuro_learning.py "$bin/biosphere" metal
```

The [contract](../../tests/contract/neuro_learning.py) installs a temporary copy and accepts an optional new output path after the backend. It selects FP32 and a 37-tick Metal batch for resident learning. The single-step Metal reference keeps learning on the CPU.

## Expected result

A source spike at 25 µs arrives at 50 µs. The target fires at 75 µs. At 20,075 µs the reward acts on eligibility that has decayed for 20 ms. The predicted weight is `0.5 + 0.1 exp(−0.025 − 1)`. The next arrival at 20,150 µs uses the new weight. A separate check starts eligibility at one without spikes.

| Measurement | [CPU FP64](../../benchmarks/receipts/neuro-learning-cpu.json) | [M1 Pro FP32](../../benchmarks/receipts/neuro-learning-metal-m1-pro.json) |
|---|---:|---:|
| Delayed weight | 0.535879647 | 0.535880327 |
| Increment from seeded eligibility | 0.036787944 | 0.036788642 |
| Absolute weight tolerance | 1e-11 | 5e-5 |

The contract checks negative, simultaneous and positive lags, signed rewards, clipping, seven interruptions, and mixed fixed and plastic contacts. Within a backend, interrupted reward traces and final checkpoints must agree exactly. Across devices the test checks the final weight within tolerance and the remaining arrival records exactly.

## Boundary convention

A contact without `plasticity` stays fixed. For a plastic contact, transmission uses its amplitude times the entering dimensionless weight. At boundary t, pre means a delivered arrival and post means a target spike already stamped t. A run ending at t processes those learning events on resume.

* `pair.v1` adds the entering pre trace on post and subtracts the entering post trace on pre. Simultaneous events do not pair with each other.
* `triplet.v1` multiplies the positive term by one plus the entering slow post trace. Its `slow_us` must exceed `tau_us`.
* `reward.v1` adds the pair term to eligibility, then multiplies that eligibility by the signed reward at t, or zero if absent. Specify `initial_eligibility`, `eligibility_us` and ordered, unique, grid-aligned rewards.

Multiply the resulting signal by `eta`, add to `weight` and clip to [low, high]. Count each clipping operation. Increment the event traces and decay traces and eligibility exponentially to the next boundary. All time constants are in microseconds. The plastic checkpoint retains contact identity, weights, traces, eligibility and clipping counts in canonical contact order. Fixed slots in a mixed circuit are null.

## Fork a saved state

Follow the [branch example](point.md#branch-while-a-signal-is-in-flight) with the reward fixture. Stop at 20,075 µs and resume to 21,000 µs with this branch to freeze the state just before reward.

```json
{"action":"set_mask","contact":10,"generation":1,"boundary_us":20075,"mask":"freeze"}
```

The default example uses `open`. With `freeze`, transmission continues and all learning state holds. With `block_expression`, traces continue while the weight holds. With `block_induction`, old traces decay and previous eligibility can still drive reward updates. With `silence`, new releases stop while learning continues.

Alternatively, stop at 25 µs and resume with the following branch.

```json
{"action":"retire_contact","contact":10,"generation":1,"boundary_us":25}
```

Retirement records the canceled 50 µs delivery in the journal, clears the current and prevents further scheduling for that identity. The slot retains its learning history. A lineage accepts one branch command. This covers explicit retirement only. Growth, relocation, identity reuse and user-defined rules remain open.
