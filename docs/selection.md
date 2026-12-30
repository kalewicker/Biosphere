# Matched reproductive opportunities (EVO03)

Run the [four-agent example](../examples/selection.json) from the repository root.

```sh
build/cpu-dev/biosphere project selection examples/selection.json > build/selection.json
ctest --preset cpu-dev -R '^(agent_selection|inheritance|genome_variation)$' --output-on-failure
```

The experiment compares three ways of choosing parents. It lasts two
[agent phases](agents.md). The first phase settles requests, deaths and
messages without births. Every arm then starts its birth phase from that
same checkpoint. The roster, grant, mutation policy, clock, resources
and pending messages are shared. A candidate can attempt at most one birth.

## How to read the example

Four agents start with two units each. They request 4, 2, 4 and 2 units
from a pool of six. Proportional allocation leaves a and c with four
units each and b and d with three. Every survivor can fund the two-unit
grant. The ecological policy also requires two units left after the grant,
so two candidates qualify. That count sets the other arms' attempt budget
before any mutation or viability checks.

| Arm | Decision | Selected in the example |
| --- | --- | --- |
| ecological | Test each funded survivor's local balance against grant plus reserve | a, c |
| explicit | Take the highest external scores among funded survivors | b, d |
| null | Sample funded survivors uniformly without replacement | a, d |

The null removes preferential choice among funded agents. Death and
funding constraints apply in all arms. No global score enters resource
settlement or ecological qualification. The reserve is a modeled
reproductive threshold. The comparison conditions on the resulting
attempt count and cannot estimate an effect on total opportunities.

## Policy and audit

Supply a positive `grant` and nonnegative `reserve` in the world's resource
format. Give every opening agent a signed 32-bit external score in
`scores`, including any agent that will die. Use a nonnegative 31-bit
`seed` for a Fisher–Yates shuffle of sorted eligible IDs. The null uses
this permutation directly. The explicit arm uses its order to break ties
in descending score rank. Supply one [variation](genomes.md) policy valid
for the cohort. Its separate seed and event-addressed streams give a
parent the same mutation draws across arms.

The report retains dead and unfunded agents. Each candidate has an exact
pre-draw inclusion probability conditional on the settled population.
For the null this is slots divided by eligible count. For a score tie it is
the fraction of the tie group that fits after higher scores take priority.
The lottery records each bounded draw. A rejected conception consumes
its slot without charging the grant or drawing a replacement. Compare
`attempts`, `viable` and `rejected` separately. A viable birth alone
does not establish that the child can reproduce independently.

Use [selection.verify](../engines/coupled/selection.py) with the original
state, resource phase, policy and report to replay the comparison and
check inheritance. To continue an arm, save its complete object under
`arms` as a JSON file and supply it as the second argument to
`project selection`. Omit `initial` from the next recipe, use fresh
request IDs and cover the new roster in `scores`. Each arm also works
as the checkpoint input to `project agents`. The 4 MiB CLI limit applies
to the entire comparison report.
