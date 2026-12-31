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
occurrence path. The viewer limits each pane to 1,024 rows.

## Device matching

```sh
bin=build/macos-metal/biosphere
"$bin" project symbolic examples/symbolic.json --backend metal
"$bin" project families --run SUB12 --backend metal
ctest --preset macos-metal -R '^symbolic_metal$' --output-on-failure
```

The standalone CLI and Studio substrate example support installed Metal,
CUDA and ROCm workers. CPU remains the default and runs project campaigns.
A worker receives sorted symbol IDs, compiled left patterns and newly
interned node rows. Each lane tests one immutable node against rules in
declaration order. A preorder instruction names its parent and child
slot, then checks a symbol, binds a variable or compares a node ID with
the first binding. One dispatch handles up to 128 distinct nodes.

The host caches the winning rule and the cost of earlier failed patterns.
Every occurrence still pays the visit and failed-pattern charges. The
host walks the winning pattern to recover bindings and charge its work,
then constructs the replacement and copies ancestors along just that
path. A quota stop during a failed probe leaves no selected rule.
Precomputing a match for an unvisited node consumes device time without
changing the logical work count.

The peak packed allocation in bytes on each side is four times the sum of
five header words, one offset per rule, three words per pattern position,
ten per uploaded node and one scratch row per active lane. Each scratch
row holds two result words plus one index per position in the longest
pattern. Family preflight uses the node limit and includes two additional
host cache words per node. JSON and driver overhead are separate.

The placement field describes the current invocation. A continuation
discards that field and independently replays the full previous reduction
on CPU before resuming on the requested backend. The [M1 Pro contract](../tests/contract/symbolic_device.py)
checked both directions of checkpoint exchange, malformed inputs, shared
occurrences, the last of 128 rules and all 18 interrupted work prefixes
of a nested priority fixture. The [receipt](../benchmarks/receipts/symbolic-metal-m1-pro.json)
includes a 277-node search spanning three dispatches. Physical CUDA and
HIP validation remains open.
