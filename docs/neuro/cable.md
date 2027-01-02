# Passive branch solver and differential electrode

The [two-compartment example](../../examples/neuro-cable.json) starts at −60 and −70 mV. Both cylinders have 100 pF capacitance and zero leak. Each center contributes 100 MΩ of axial resistance to the shared boundary. The resulting 5 nS link initially carries 50 pA from segment 10 to 20. The electrode records the voltage of segment 10 relative to segment 20 without drawing current.

Run the example from the repository root with a Release build. The [installed contract](../../tests/contract/neuro_cable.py) also accepts a fresh output filename for a compact [measurement record](../../benchmarks/receipts/neuro-cable-cpu.json).

```sh
bin=build/neuro-metal
"$bin/biosphere" substrate examples/neuro-cable.json > "$bin/passive.json"
python3 -I -B tests/contract/neuro_cable.py "$bin/biosphere"
```

## Drive and restart

For a signed current step, replace the electrode in a scratch copy with the following object. The pulse delivers −100 fC to segment 20. The mean falls by 0.5 mV and stays there after the pulse because the cable is sealed and leak-free.

```json
{"site":20,"reference":10,"start_us":2000,"end_us":4000,"current":[-50,"pA"]}
```

The pulse is active on the half-open interval [2000, 4000) µs. Each frame records post-step voltage, the net axial current into each volume at that voltage, the applied current and charge over the preceding interval, and site voltage minus reference voltage. The reference is a high-impedance voltage measurement. The model uses an external current return. This ideal electrode has no series resistance, filtering, noise or field estimate.

For a restart, first set `until_us` to 3000. Pass the entire saved result as the second argument to `substrate` after the same request with `until_us` restored to 10000. The suffix starts at the next sample. Increasing the stop time and reordering segment records preserve identity. Changing the generation, mesh, pulse or electrical parameters invalidates the checkpoint.

## Discretization

The [CPU FP64 implementation](../../engines/neural/cable.cpp) accepts one rooted acyclic tree of uniform cylinders. Segment IDs identify physical locations within a cable generation. Each child attaches to the distal end of its parent through a link between the adjacent volumes. The model adds the two half-cylinder resistances in series per edge. Length and radius use µm (`um`), axial resistivity uses Ω cm (`ohm_cm`), and the half resistance in MΩ is 0.005 ρ L / (π r² m) for m subdivisions. Segment capacitance and leak are totals divided evenly among volumes. Endpoints without neighbors are sealed.

Odd subdivision counts from 1 to 255 keep both electrode locations exactly at their segment midpoints. The layout gives segment ID, fractional coordinate, parent index and axial conductance for every entry in the sample vectors. A run admits at most 4,096 volumes and 200,000 volume-intervals over its horizon.

For timestep h in ms, backward Euler has diagonal C/h + leak + sum of axial conductances, off-diagonal −g and right side C V_old/h + leak E + injected current. The solver factors the fixed system once from leaves to root and solves each step by elimination and back-substitution. It rejects invalid pivots and checks the current balance at every volume. Each edge contributes one current and its exact negation. Only the maximal absolute local residual for the invocation is reported.

## Checks

The passive pair has constant mean −65 mV and 10 ms time constant for the voltage difference. The continuous difference after 10 ms is 10/e ≈ 3.678794 mV. After N uniform backward Euler steps the discrete prediction is 10/(1 + 1/N)ᴺ mV.

| Step | Measured difference at 10 ms | Absolute error vs continuous |
|---|---:|---:|
| 1 ms | 3.855433 mV | 0.176638 mV |
| 100 µs | 3.697112 mV | 0.018318 mV |
| 10 µs | 3.680633 mV | 0.001839 mV |

The test checks the discrete prediction and mean at every step within 1e−8 mV, exact opposite axial currents, and the finest continuous error below 0.002 mV. A separate four-volume Y with unequal capacitances, leak, geometry and a branch pulse matched a pivoted dense solve within 1.24e−12 mV. Three interrupted runs reproduced the uninterrupted samples and checkpoint exactly.

For spatial refinement, the straight pair spans [0, 2] in original cylinder lengths. Its diffusion coefficient is 0.05 length²/ms. The test expands the initial voltage step in sealed-end cosine modes and applies the same 100 µs backward Euler update to each mode. With 1, 3, 9 and 27 volumes per cylinder, the center difference error fell from 1.05533 to 0.001283 mV. This checks one uniform geometry. It does not establish general morphology or active-channel accuracy.
