# Multi-step experimental portfolios

Compare several research questions under one pilot tick budget and one
project disk budget. A portfolio uses the [information gain model](allocation.md)
for exploratory work. It does not admit a confirmatory design, pool
contrasts across questions or perform a test for efficacy.

## Preview the open-water example

```sh
b=build/cpu-dev/biosphere
p=build/portfolio-example
config=sdk/templates/open-water/portfolio.json
$b project portfolio "$p" "$config" --preview
```

The [configuration](../sdk/templates/open-water/portfolio.json) asks about
the fast and slow tanks. It permits two batches using 441 ticks. The fast
question has weight 1 and the slow question 0.35. These illustrative
preferences and the price of 0.00002 per tick determine the tradeoff.

| Policy | Initial action | Predicted net value over both decisions |
| --- | --- | ---: |
| Best fixed schedule | Three fast founders, then six fast founders | 0.124608 |
| Greedy | Six fast founders first | 0.124608 |
| Adaptive | Three fast founders first | 0.124982 |

After the smaller batch, enough ticks remain for six founders on either
question. The preview assigns probability 0.25 to all three founders
being valid. In that case it anticipates switching to the slow tank.
For zero, one or two valid founders it anticipates spending the remaining
budget on the fast tank. The advantage is a prediction from the model.
The [installed regression](../tests/contract/portfolio.py) checks the
fixed value independently by treating all nine fast founders as a
single pooled experiment.

## Execute the adaptive policy

Preview compiles trusted providers without creating a project. Omit
`--preview` to register the configuration and queue one selected batch
in a fresh project. Check `decision.next_task` before launching.

```sh
$b project portfolio "$p" "$config"
$b project run "$p"
$b project advance "$p"
$b project status "$p"
```

Repeat `run` and `advance` only while the decision is `continue`.
The first launch in the example consumes 147 scheduled ticks. After
checking those outcomes, the regression chooses the slow question for
the remaining 294. Only the adaptive policy executes. Baseline values
come from the same predictive model and consume no experimental ticks.

The journal preserves the input digest, compiled batch identities,
decisions, per-question charges and evidence digests. Each review
rechecks the registration and prior evidence. Reported failures count
against the budget and update the completion model. A missing seal or
cancelled task blocks review. A terminal review can be repeated without
queuing another job. Results are available via `project status` in
`looks`. Portfolios have no held-out export.

## Specify questions and limits

- `questions` holds 1–8 distinct question IDs. Across the portfolio
  declare at most eight batches. Each question has one trusted
  single-task `manifest` template. Its `designs` list replaces the plan
  field with each listed design in turn. Paths resolve relative to the
  portfolio file. Template assets retain their manifest base directory.
- All templates declare the same project limits. Designs for a question
  share a protocol. Every founder ID and configuration must be distinct
  across the portfolio. Avoid dependence between questions when using
  this model. Use `paired` for a replicated difference or `A`, `B` or
  `AB` for a factorial contrast.
- `effect_scale` and `effect_weight` define the same normalized squared
  loss as [adaptive allocation](allocation.md). Multiply expected error
  reduction by the question's positive `weight`, then subtract
  `tick_price` times the full scheduled ticks. Weights are absolute.
  Multiplying all weights also changes the tradeoff against cost.
- `max_ticks` and the manifest's disk limit apply to every possible
  schedule. The horizon counts total batches, including those already
  run. It is 1–3 for paired portfolios and 1–2 when any factorial
  batch is present. These bounds keep enumeration finite and small.
  A batch can be selected only once. `exhausted` indicates no remaining
  admissible action. `low_value` means stopping at zero is at least as
  good as the highest expected continuation value.

## Interpreting the comparison

The planner enumerates valid founder counts using the beta-binomial
predictive distribution within each stratum. In factorial experiments it
includes confirmation observations only after completely valid discovery.
The remaining budget always pays for the entire scheduled batch.

For each action the planner adds immediate net value to expected future
net value. It updates the active question's completion distribution for
each possible count. For k additional valid observations at prior mass m,
expected remaining contrast-mean variance is the current variance times
m/(m+k). Other questions retain their models. The adaptive calculation
maximizes future value separately in each count branch. The greedy policy
chooses the largest positive immediate value at each step. The fixed
baseline evaluates each affordable ordered schedule across all outcomes
before choosing one. All three can stop, with fixed schedules choosing
their length in advance.

Inspect `candidates[].branches` and `next_probability` for contingent
choices. At a real review, the planner observes actual contrast magnitudes
as well as completion counts and recomputes the best remaining policy.
Future magnitudes are averaged out in the preview. The search therefore
optimizes a count-based approximation. It cannot establish that the
adaptive policy will outperform either baseline in a population.
