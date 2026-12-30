# SUB12 · Symbolic terms

Run the bundled W12 example with the CPU reference reducer.

```sh
bin=build/cpu-dev/biosphere
"$bin" project symbolic examples/symbolic.json > build/terms.json
"$bin" project plan examples/symbolic-project.json
"$bin" project submit build/term-study examples/symbolic-project.json
"$bin" project run build/term-study
```

The [model](../examples/symbolic.json) starts with
`Pair(F(A,A), F(A,B))`. Its only rule is `F($x,$x) → $x`. The first
child reduces to A. The second fails the repeated-variable test.
The final root represents `Pair(A, F(A,B))`.

## Model and order

Each symbol signature lists argument sorts followed by the result sort.
A constant such as A has signature `["T"]` and term `["A"]`. Binary
F has signature `["T","T","T"]`. Write applications as arrays headed
by the symbol, with one term per argument. Names are ASCII identifiers
accepted by the project compiler. Each rule has a unique ID, a left
pattern with an operator at its root and a right template of the same
sort. Pattern variables are strings beginning with a dollar sign.
They bind within one rule. The replacement may only refer to variables
of the correct sort bound on its left. Initial terms are ground.
This version has no binders or higher-order substitution.

The reducer searches the root before children, visits children from
left to right, and tests rules in declaration order at each occurrence.
The first match wins. Nodes are immutable and structurally interned. A
node row contains the operator followed by child indices. Row indices
stay stable within the arena, including nodes retained for earlier
steps. Equal terms have one ID. Paths distinguish individual occurrences.
The empty path denotes the root. Path `[0]` denotes its first child.
Rewriting there rebuilds only the ancestors on that path.

For a sharing control, set the initial term to `["Pair",["A"],["A"]]`,
the reduction limit to 1 and the rule list to
`[{"id":"forward","left":["A"],"right":["B"]}]`. The result is
`Pair(B,A)`. For a loop, start at A and append the reverse rule
`{"id":"back","left":["B"],"right":["A"]}`.

## Limits and replay

All five quotas are positive integers. The plan reports the initial
footprint and an upper bound on compact report bytes.

| Limit | Maximum | Counted quantity |
|---|---:|---|
| reductions | 4,096 | Committed rewrites |
| work | 2,000,000 | Occurrence visits, pattern nodes tested, replacement nodes visited and copied ancestor positions |
| nodes | 16,384 | Distinct nodes in the arena including retained history |
| depth | 64 | Root-to-leaf length counting the root |
| occurrences | 1,000,000 | Expanded tree size including every shared occurrence |

The input allows 128 symbols, arity through eight, 128 rules and
4,096 source term positions across the initial tree and rules.
Validation and initial construction precede metered search. Every
proposal reserves nodes incrementally. A failed proposal discards its
new nodes and preserves the prior root. The trace gives the matched
path, rule, old and new roots, replacement ID and cumulative work.
A selected but uncommitted match appears under `pending`.

Exit 0 means an exhaustive search found normal form. Exit 1 preserves
a quota stop, including when the last allowed rewrite has just committed
and no final search has run. Exit 2 indicates invalid input. To extend
a run, increase one or more limits in a copy of the model and pass the
previous JSON result as the second argument to `project symbolic`.
The reducer replays the old limits to verify the checkpoint, restores
the committed arena and restarts any incomplete search. Work counts
describe the deterministic logical run. Reverification and discarded
partial searches consume additional host time.

Project submission captures the model. A stopped term remains a
stopped task with evidence. Recovery regenerates incomplete output from
the frozen input and verifies published reports before cataloging.
In Studio open **Home → Traces → Symbolic terms** to run a model or
verify a project attempt directory. Both trees highlight the same
occurrence path. The viewer limits each pane to 1,024 rows. CPU replay
does not qualify K5 accelerator matching.
