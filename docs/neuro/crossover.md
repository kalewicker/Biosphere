# M1 Pro point-circuit crossover

**Keep CPU as the small-run default.** For independent LIF cells, the median winner changed between 16,384 and 20,480 cells. Metal won all twelve paired rounds at 24,576 and 32,768. The result is specific to this simulation length and the fresh-process workflow. At 65,536 independent cells Metal completed the run in 105 ms versus 273 ms for CPU, a 2.60× speedup.

The [main receipt](../../benchmarks/receipts/neuro-crossover-m1-pro.json) contains 1,296 timed launches and 108 excluded warm-ups. These are median wall milliseconds. Each pair shows preview off / on.

| Cells and connectivity | CPU | Metal 8 | Metal 128 |
|---|---:|---:|---:|
| 257 independent | 8.64 / 9.28 | 67.85 / 70.04 | 62.36 / 64.39 |
| 257 ring | 14.30 / 14.86 | 79.60 / 82.68 | 74.59 / 76.68 |
| 4,096 independent | 24.04 / 24.74 | 71.65 / 73.19 | 67.01 / 64.92 |
| 4,096 ring | 135.38 / 138.09 | 237.31 / 221.34 | 230.63 / 221.50 |
| 65,536 independent | 273.00 / 274.88 | 112.45 / 114.04 | 104.82 / 105.96 |
| 65,536 with 4,096 in ring | 381.88 / 386.69 | 263.82 / 271.99 | 261.05 / 263.03 |

Across 648 timed plots the drawing step took 1.32 ms median and 1.54 ms at the 95th percentile. Process variation sometimes exceeded drawing time, so a lower wall median with preview on is inconclusive.

The [follow-up receipt](../../benchmarks/receipts/neuro-bracket-m1-pro.json) adds 168 timed launches and 14 excluded warm-ups. Values show median wall ms with the observed range. The overlap near the transition argues against a fixed automatic switch.

| Independent cells | CPU | Metal 128 | Metal wins |
|---|---:|---:|---:|
| 8,192 | 39.82 (39.16–41.29) | 75.46 (65.97–86.17) | 0/12 |
| 12,288 | 56.58 (55.54–57.49) | 76.82 (64.49–97.31) | 0/12 |
| 16,384 | 73.06 (72.52–73.69) | 82.95 (69.43–97.03) | 1/12 |
| 20,480 | 89.59 (88.60–98.99) | 79.92 (67.96–101.42) | 8/12 |
| 24,576 | 105.86 (104.60–111.85) | 87.48 (69.08–99.07) | 12/12 |
| 32,768 | 139.03 (137.84–143.11) | 98.74 (72.69–107.12) | 12/12 |

CPU won all twelve fan-in workloads with preview off and on. With 256 contacts per receiver, the silent and fully driven cases used 72.90 and 74.27 ms of GPU time at 128 ticks per buffer. The fully driven case took 315.44 ms wall on Metal versus 120.11 ms on CPU. The single-tick startup check took 59.02 ms wall on Metal, including only 0.55 ms inside its batch timer, versus 6.13 ms wall on CPU.

**Next optimization experiment.** Reuse the worker, compiled pipelines and immutable circuit across trials. Compare fresh launch and reuse on identical inputs while retaining end-to-end timing and exact event checks. The large wall cost outside the solver and small silent-to-dense change give this test priority over sparse-event compaction. No persistent-worker speedup has been demonstrated.

| Main sweep measure | Maximum absolute CPU–Metal difference | Allowed |
|---|---:|---:|
| Voltage (mV) | 0.00002452 | 0.005 |
| Final contact current (pA) | 0.000000140 | 0.002 |
| Interval charge (fC) | 0.00004772 | 0.0001 |
| Crossing time (µs) | 0.000000244 | 5 |

All discrete event checks passed. Both probes in each run reported nominal thermal state and low-power mode off.

## What was timed

The [main sweep](../../benchmarks/neuro_crossover.py) uses the Step 7 Release installation. A run simulates 24 ms in 192 intervals of 125 µs. The CPU uses scalar FP64. Resident Metal uses private FP32 state, a single outstanding command buffer and either 8 or 128 intervals per submission. That gives 24 or 2 solver submissions plus a layout check. Every mode records cells 0 and 1.

Each workload has six alternatives. One first pass per alternative is retained as round zero and excluded. Twelve subsequent rounds rotate the starting alternative, giving each alternative two turns at each position. The [follow-up](../../benchmarks/neuro_bracket.py) alternates CPU and 128-tick Metal without a plot. It uses the same independent model at six intermediate sizes plus a one-interval 257-cell run to estimate the floor for a fresh invocation.

* **Wall** starts before launching the installed CLI and ends after stdout capture, exit, JSON decoding and optional drawing. Request generation, writing, numerical checks and digesting are outside the timer. CLI time stops before decoding. Every invocation starts a new process. The warm rounds can benefit from system caches. No forced cache eviction or persistent worker was measured.
* **Preview** draws the installed Studio voltage and raster widget once into a 640 × 360 offscreen surface after decoding. Both modes collect the same two traces. This isolates one completed plot. It does not measure display refresh, streaming overhead, acknowledgement latency or simultaneous simulation and drawing.
* **Batch** is the worker's elapsed timer after pipeline creation and layout validation through completion of the solver loop. **GPU** sums solver command buffer intervals. These overlap wall time and each other. The residual includes setup, parsing, checkpoint construction, transfers outside the solver timer and serialization. It cannot be attributed entirely to dispatch.
* **P01** uses one externally driven source in a population starting at −60 mV. The 30,000 pA pulse lasts one interval. A connected case adds one 80 pA contact per ring member with 1 ms delay. Only the first 4,096 cells form a ring at 65,536 cells. The point contract caps populations at 65,536 and contacts at 4,096. A full 65,536 ring and the 262,144 shapes are deferred.
* **P02** fixes 100 source cells and 16 receiving cells. Respectively 0, 1, 10 or 100 sources spike once in the first interval. Activity is the fraction of driven sources, not a per-tick firing rate. Each receiver has 8, 64 or 256 contacts at 0.5 pA each. At 256, parallel contacts reuse source identities. The dense case delivers 4,096 events at one boundary. These workloads compare the current implementations only.

## Correctness and scope

The CPU reference must produce the prescribed cells and emission bins, link IDs and delivery times. The sweep checks every Metal replay against that reference. All recorded voltages and charges, final voltages and contact currents, continuous spike crossings and discrete state are checked. The two recorded cells do not give a full population trajectory. The same backend must reproduce its checkpoint and event and sample streams across preview and batch choices. The negative control compiles a temporary library missing the named gather function and requires rejection with no stdout.

AdEx, separate push and pull implementations, optimized vector CPU, sustained load, full hardware traces and interactive frame pacing remain open. The results apply to the named binary, shader, OS and numerical modes. They do not change automatic placement or establish an acceptance gate for other workloads.

## Reproduction

Use the [Studio environment](../studio.md) with PySide6 6.12.1 and a Release installation containing the offline Metal library. Specify a directory containing the matching metal and metallib executables. Use fresh output paths. Run the two jobs consecutively without competing GPU jobs.

```sh
prefix=build/neuro-demo/payload
tools=$(sed -n 's/^BIOSPHERE_METAL_BIN:PATH=//p' build/neuro-metal/CMakeCache.txt)
python3 -I -B benchmarks/neuro_crossover.py "$prefix" build/sweep "$tools"
python3 -I -B benchmarks/neuro_bracket.py "$prefix" build/bracket.json
python3 -I -B benchmarks/check_crossover.py build/sweep/measurements.json build/bracket.json
```

The [offline checker](../../benchmarks/check_crossover.py) verifies workload digests, executable consistency, case and trial coverage, measured order, bounds, placement counters and recomputed summaries. Run it on the measurement revision because it checks the fixture, widget and driver digests. A summary triplet is minimum, median and maximum in milliseconds. Null timing fields mean the counter does not apply. Separate beginning and ending probes record thermal and low-power state.
