# E08 · Coupled resource exchange

This [fixed CPU fixture](../examples/coupled-e08.json) tests resource accounting and replay over 24 synchronous ticks. Quantities are dimensionless resource units. All balances use exact rational arithmetic. A processed token counts one unit removed from the world. It cannot be spent again. This model makes no thermodynamic or biological claim.

## Boundary contract

A periodic 9 by 9 field starts with (1 + x)/4 units per site except column 4, which holds 1/4. Coordinates are zero-based with x increasing across a row and y increasing downwards. Two agents at (3,4) and (5,4) start with empty stores of capacity 12. Each has eight boundary particles at the compass points of a square, numbered clockwise from northwest. Offset components are zero or ±radius. Particles can share sites. Their positions derive from agent index, port and radius.

1. **Sense and decide.** Read only the previous committed world. Every third tick, a threshold unit emits 1/4 per port if mean boundary stock minus store/16 is at least 1, otherwise 1/16. Hold the last command between decisions. All agents start at 1/8. The proposal uses the previous command, so each new decision takes effect one tick later.
2. **Settle.** Limit each request to one eighth of the agent's free capacity. Multiply all requests at a site by the smaller of one and available stock divided by total demand. Zero demand gives zero credit. Reserve capacity before processing. Debit and credit the same accepted quantity. Each request has one ID formed from treatment, tick, agent and port. Validate completeness, uniqueness, proportionality and balances before exposing the result.
3. **Advance.** Every second tick each agent consumes up to two whole units from the credited store. Every fourth tick the radius becomes two if at least four tokens had been processed at the previous commit, otherwise one. Each tick the depleted field keeps 12/16 locally, sends 1/16 to each axial neighbor and receives an external source of 1/16 per site. At tick 12 remove half of the resulting field stock as a recorded sink.
4. **Commit.** Check nonnegative balances and require exactly zero residual. Initial field plus stores, plus source, less processed units and shock loss must equal final field plus stores. Publish immutable state only after validation. A failed step leaves the input unchanged.

## Comparisons

| Arm | Only change from reference | First field difference | Units processed | Field deficit closed |
|---|---|---:|---:|---:|
| Reference | All four clocks active | — | 39 | 79.6% |
| Constant | Hold the initial command | 4 | 46 | 59.9% |
| Shuffled | Swap newly computed commands between agents at each decision | 7 | 39 | 79.6% |
| No transport | Suppress particle uptake, retain diffusion | 1 | 0 | 85.0% |
| Frozen | Hold boundary radius at one | 9 | 30 | 77.4% |
| Empty background | Remove both agents | 1 | 0 | 85.0% |

The swap is the only two-agent permutation that moves both commands. The no-transport and empty fields agree at every tick. Matching total processing for shuffled and reference masks different local field histories. The [CPU report](../benchmarks/receipts/e08-cpu.json) includes peak summed absolute cell differences, rationing and exact balances.

Recovery is the first tick after the shock at which total field stock reaches its tick 11 value. All six times are null through tick 24. Even the empty field can gain only 60.75 units after the shock against a deficit of 71.4375. The supplemental fraction closed is (stock at 24 − stock at 12) / (stock at 11 − stock at 12). Each arm uses its own baseline. Uptake changes this measure directly. It cannot establish adaptation or regulator superiority.

## Evidence and replay

Run from the repository root with Python 3.10 or later. The output directory must be new.

```sh
python3 -m engines.coupled run campaigns/coupled --width 4
python3 -m engines.coupled verify campaigns/coupled
python3 -m engines.coupled replay tests/fixtures/e08-checkpoints.json --width 2
```

Each treatment JSON contains every state, ledger and transfer. The report records trajectory hashes. Exact fractional quantities use rational strings, including whole values such as "0". Counts are integers. Verification rebuilds the full experiment and checks the exports.

Copy just `checkpoints.json` to a machine with the same implementation and profile for detached replay. Each committed tick 12 state includes the post-shock field, stores, token counts, pending commands and geometry. The tick determines clock phases and the next transfer IDs. There are no pending requests or random draws. Replay recomputes the prefix to validate the imported boundary, then continues from the decoded state in reversed request order and checks every suffix through its digest. Digests use SHA-256 over compact, key-sorted JSON. The checked-in [checkpoint set](../tests/fixtures/e08-checkpoints.json) exercises this path in CPU CI.

The [contract test](../tests/contract/e08.py) independently scatters field fluxes, audits per-port accounting and checks the two-agent 3-unit contention case with both request orders at thread pool widths 1, 2 and 4. Width controls CPU scheduling only. This is a standalone reference for the specified clocks and particle geometry. Accelerator execution, general particle dynamics and interactive inspection remain outside this fixture.
