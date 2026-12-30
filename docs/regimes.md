# Persistent regime evaluation

DIS03 evaluates a recorded series. Run the [installed example](../examples/regimes.json)
with the built CLI.

```sh
biosphere project regimes examples/regimes.json
ctest --preset cpu-dev -R '^regime_evaluator$' --output-on-failure
```

The example observes a declared absorbing state. The first two windows
warm up the evaluator. Three more windows confirm `frozen`. The final
checkpoint request fails the policy check because this is a locked control
in observe mode without calibration or execution authority. No command is
issued. The output is JSON on stdout. Keep the input with the result to
allow exact replay.

## Input and evidence

Use schema `biosphere.evaluation.v1` with one [E06 series](../protocols/measurements-v1.md#data-contract),
an ordered list of `detectors` and a `width` from 4 to 256 samples. The
Python entry point is `discovery.evaluator.evaluate(document)`. This
reader accepts up to 4,096 clock slots in the input span. The CLI input
limit is 4 MiB. Existing E06 reports keep their original screening rules.

Samples must arrive in increasing time order with unit stride, full
coverage and unit exposure. The default exposure is one. Each window
covers a separate half-open interval. An omitted census leaves a gap.
A short final window stays visible. Missing data, an incompatible
producer or vocabulary, incomplete exposure and a failed or censored
source prevent confirmation. A lost worker cannot establish extinction.
Source termination and resource status remain in the report. Worker
protection operates independently of the scientific label.

Optional `thresholds` entries are positive integers through 256.
Defaults are `warmup=2`, `enter=3`, `exit=2` and `survival=2`. The first
three count windows. Survival counts subsequent complete samples per
new structural type. These are exploratory settings. Calibrate them
against the clock and appropriate controls before operational use.

Each test reports true, false or null with evidence and a reason for
negative or unavailable results. `states` stores consecutive hits,
consecutive misses and whether a regime is active. A contradiction
immediately suspends confirmation. Two consecutive contradictions
clear active memory by default. Missing evidence interrupts the streak
without counting as a contradiction. A census gap also restarts warm-up.
Confirmation requires fresh consistent evidence. The first currently
confirmed detector in the supplied order sets the display label.

A growing count and a recurring selected projection can coexist in
`flags`. Full-state periodicity requires agreement of the census too.
A positive frozen or extinction test alongside another positive test,
or simultaneous periodic and chaotic evidence, yields `unknown`.
Individual tests remain visible. No supported conclusion, insufficient
persistence or incomplete data also yields `unknown`.

## Detector contracts

Series declarations describe the measurement design and must come from
the experiment. The evaluator checks their values and the recorded
samples. It cannot independently establish that an asserted control was
actually performed.

| Detector | Required evidence |
|---|---|
| `frozen` | Identical full `state` tokens, identical census, autonomous dynamics, `absorbing=true`, `pending_changes=false` and no scheduled activation. |
| `periodic` | Autonomous full state with no pending changes, at least three cycles at declared `lag` ≥ 2, matching census and phase continuity. Constant states fail. |
| `chaotic_candidate` | E06 logistic map test with `dynamics=logistic_r4`, autonomous dynamics and no random source. Each window is a paired test of at least 32 observations with a fresh small initial separation. Both trajectories must follow the map. |
| `noisy` | A named `random_source` and at least 32 binary `bit` observations per window. Both one frequency and switching frequency must lie in [0.25, 0.75]. This diagnostic cannot certify randomness or chaos. |
| `extinction` | Named `viability` class, earlier positive observed `viable` count, complete zero counts throughout the window and explicit exclusion of `dormant_seeds` and `immigration`. |
| `runaway_growth` | Strictly rising totals and a forecast above positive `budget`. The default linear forecast repeats the last increment. Set `growth_model=double_live` for doubling. |
| `growth_treadmill` | Rising totals, zero adjacent Jensen–Shannon divergence, flat normalized `persistence` and `function`. Even one rare new type breaks the plateau. |
| `fragmented_isolation` | At least two persistent `components`, `all_channels=true`, `influence_tested=true` and zero consequential `exchange` throughout. Include shared fields in the influence test. |
| `stable_ecology` | Same component and channel requirements, positive exchange, at least two occupied types, `turnover` in [0, 0.1] and `common_forcing_excluded=true`. |
| `adaptive_candidate` | Named `prespecified_change` at `change_time`, with `all_trials`, `equal_exposure`, `fixed_distribution` and `independent_controls` true. After the challenge every normalized `score` gain must exceed zero and both `control` and `sham` gains relative to the last pre-change sample. |
| `generative_candidate` | At least three positive windows, constant population, structural retention across a continuous census, positive `organization`, `function` above `shuffled_function` and more retained classes per window than the sum of per-sample `shuffled_retained`. Requires `structural_types`, `independent_function` and `shuffled_control` true. |

For spatial recurrence, supply `periodic_grid` as [width, height] and
binary row-major state strings. The [MET05 instrument](instruments.md#dynamics)
checks displacement and reports translated or ambiguous motion separately.
The 50,000 cell-observation limit applies per window. An explicit `moving`
flag also blocks anchored recurrence. A finite classification supports
neither indefinite novelty nor a general chaos claim.

## Action prerequisites

The optional `action` object requests a hypothetical check against the
last window. All declared detectors must have usable current evidence.
The `target` must be confirmed. Eligibility also requires `mode=act`,
`role=discovery`, `locked=false`, `authorized=true`, `calibrated=true`
and a positive integer `cost` no greater than integer `remaining` in the
same budget units. The requested `operation` must be `checkpoint` or
`propose_continuation` and appear in `permitted`. Controls, shams,
validation, random reserves and unknown roles are protected.

The decision records the request, evidence digest, interval, eligibility
and refusal reasons. `issued` is always false. An input document cannot
grant authority. The [DIS06 controller](controller.md) checks grants, review, reservations
and locks separately for its supported Life actions. The evaluator has no queue
or mutation interface.

The [installed contract](../tests/contract/evaluator.py) exercises all
eleven regime categories including abstention, separates noise from
paired divergence, removes required measurements and policy fields,
checks threshold transitions and compares a prefix with extended history.
