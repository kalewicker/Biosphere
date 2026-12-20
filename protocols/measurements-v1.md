# E06 · Measurements and regime evidence v1

The [measurement library](../science/measurements/) runs offline with Python 3.10+ and the standard library. It reads a dataset or a saved native campaign, classifies recorded windows and writes a new directory. It has no worker, scheduler, controller action or RNG interface. Run from the repository root.

```sh
python3 -m science.measurements evaluate examples/histograms.json build/histograms
python3 -m science.measurements observe campaigns/branches build/branch-observations
python3 -m science.measurements verify build/branch-observations
```

Use an existing [Life fork](life-fork-v1.md) or another native campaign for the second command. Choose a fresh output directory outside the input. For Python callers, `from science.measurements import evaluate` exposes `evaluate(series, survival=2)`, returning metadata, long-form rows and the report for one run.

## Data contract

The [seven examples](../examples/histograms.json) use a JSON object containing `version` 1 and a `series` array. Each run supplies a unique `run`, `producer`, logical `clock`, `vocabulary_version`, a `types` dictionary from stable structural IDs to meanings and a `samples` array. Each sample gives an integer `time` and either a sparse `counts` mapping or an `objects` array with unique instance `id` and structural `type_id`. Object IDs serve only to reject duplicate instances in a census. Renumbering them does not create types. The dictionary fixes the alignment for a run. The evaluator makes no cross-vocabulary comparisons.

The default sampling interval `every` is one. Omitted times inside the observed interval become missing. Declare missing endpoints with `counts: null`. For complete samples, an absent dictionary key means zero. A supplied `total` must match the sum. Counts and totals fit unsigned 32-bit integers. Unavailable or invalid observations have null counts and totals, with explicit status.

| Condition | Result |
|---|---|
| Complete, nonempty census | Valid totals and proportions |
| Complete empty census | Zero total and richness. Proportions, effective diversity and divergence are undefined with status `empty` |
| Missing census or `valid` false | `missing` with producer identity |
| Coverage below 1 | `incomplete`, no extrapolation |
| Unknown type or vocabulary switch | `unsupported` |
| Negative, fractional or inconsistent counts | `invalid_numeric` |

The output contains `series.json` with dictionaries, observation context and the row digest, `histograms.jsonl` with one row per run/time/type, and `report.json` and `report.md`. Verification checks row identities and totals, recomputes metrics and labels from the exported rows and context, and compares both reports. The CLI performs this check before publishing the output. Digests detect changes to the records. They do not authenticate a producer.

## Instruments

Each instrument uses the v1 report version and the run's declared clock. Measurement records include value and status. Only compare runs with matching projections and sampling designs.

| ID | Definition and interpretation |
|---|---|
| `total`, `richness` | Sum of counts and number of nonzero types, in instances and types |
| `proportions` | Counts divided by total in the report's `type_order` |
| `effective_diversity` | exp(−Σ p ln p) over positive proportions, in equally abundant types |
| `js_divergence` | Equal-weight Jensen–Shannon divergence between adjacent scheduled censuses, in nats. No bridging gaps or empty baselines |
| `equal_sample_richness` | Expected type count in a uniform draw without replacement at the smallest positive valid total in the run. For each type of count k, add 1 − C(N−k,n)/C(N,n). No random subsample is drawn |
| `novelty` | The first census defines the baseline. A first-seen type must remain present for two further sampled intervals by default. Use `--survival N` to set this in advance. Late discoveries stay pending. A gap invalidates subsequent first-seen claims |

The equal-size comparison addresses detection opportunities for rare types. Raw census diversity and divergence still describe the whole observed population. A different minimum total changes the comparison. Storage scales with samples times dictionary size, capped at one million rows per series. Rarefaction uses up to min(n,k) factors per present type.

## Native projections

The reader checks attempt identity, terminal evidence and frame hashes. It tracks stopped attempts separately. Missing files produce missing observations. Corrupt bytes reject the export. All classification runs on the host after the simulation.

- `life.live_moore.v1` counts live sites by number of live neighbors (0–8), respecting periodic or fixed-zero edges. Viability means live cells. Recurrence compares absolute grids. A translation check covers periodic patterns of up to 128 live cells at lags one through four. Density and neighbor counts alone cannot distinguish translated shapes.
- `gray_scott.v_bins.v1` counts sites in fixed V bands below 0.01, from 0.01 to below 0.1, and at least 0.1. Recurrence uses both full FP32 channels. Band crossings depend on chosen thresholds.
- `ordered.distinct_nodes.v1` counts triples by number of distinct nodes. Recurrence includes ordered rows and allocator state. The census is insensitive to fresh edge IDs and many topology changes. Unrecorded batches are missing. Doubling uses the exact next size for budget pressure.

## Regime rules and limits

These are explicit screening rules for controlled fixtures. They are exploratory and have no independent validation cohort. Evidence flags can coexist. The primary label follows detector order. Missing observations, a changed representation, a declared scheduled event, unverified autonomy, a resource stop, a sampling stride above one, fewer than four samples or conflicting detectors force `unknown` with reasons. Set `autonomous: true` only for autonomous intervals. Native inputs assume no unlogged interventions. A frozen suffix says nothing about earlier activity or future scheduled changes.

| Candidate | Required evidence |
|---|---|
| Extinction | Declared `viability` class, earlier positive `viable` count and two final zeros. Missing viability blocks the label |
| Runaway growth | Four strictly increasing totals and a next total above `budget`. Linear last-increment forecast unless `growth_model` is `double_live`. A machine stop remains censored |
| Periodic | Three consecutive copies of a nonconstant cycle, smallest observed period 2–256 in `state` tokens with `state_scope` full or selected. A moving flag blocks the label |
| Frozen | Four identical final full states with consistent sizes and composition, no motion |
| Chaotic candidate | Restricted to `dynamics: logistic_r4`. At least 32 paired x and perturbed samples in [0,1], initial separation up to 1e-6 and positive, both obey 4x(1−x) within 1e-12, positive mean log absolute derivative, peak separation at least 0.1 and no exact x recurrence |
| Growth treadmill | Four increasing totals with unchanged richness and proportions and constant measured persistence and function in [0,1] |
| Fragmented isolation | Complete channel coverage, same two or more component identities and zero consequential exchange for four samples |
| Stable ecology | Complete channel coverage, positive consequential exchange, at least two types and turnover in [0,0.1] for four samples |
| Adaptive candidate | Prespecified change at the start of the final four samples, all trials accounted for. Score gain over the preceding baseline beats zero and both control and sham gains throughout |
| Generative candidate | Structural dictionary, fixed population, at least three distinct retention times and a positive organization score throughout |

The logistic-map test cannot diagnose other models. Ecology, function, organization and adaptation depend on independently meaningful input signals. A finite retention pattern does not establish open-endedness. Deterministic branches share a prefix and are paired observations.

## Reproduce the checks

```sh
ctest --preset cpu-dev -R '^observe_e06_cpu$' --no-tests=error --output-on-failure
python3 -m science.measurements evaluate build/cpu-dev/e06-cpu-controls.json build/regime-controls
```

The [contract](../tests/contract/e06.py) covers the seven histogram fixtures and 32 controlled regime cases, checks report tampering and compares every campaign file digest before and after observation. The [CPU](../benchmarks/receipts/e06-cpu-arm64.json) and [Metal](../benchmarks/receipts/e06-metal-m1-pro.json) receipts refer to the backend producing the recordings. No actions or discovery trials run in E06.
