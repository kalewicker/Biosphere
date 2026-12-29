# Ordered relational rewrites

The experimental `ordered.rewrite.v1` profile executes bounded, authored
hypergraph replacements on CPU. The [H1 and H2 campaign workers](../protocols/hypergraph-v1.md)
keep their existing fixed rules and checkpoint format. The SDK rejects
accelerator requests for this general profile.

## Run one batch

From the checkout, use the CPU build or substitute an installed CLI and
the examples under `share/biosphere/examples`.

```sh
bin=build/cpu-dev/biosphere
"$bin" sdk compile examples/swap-middle.yaml > build/swap.json
"$bin" sdk execute build/swap.json examples/ordered-world.yaml cpu > build/first.json
```

[The rule](../examples/swap-middle.yaml) matches two distinct triples
`(a,b,c)` and `(c,d,e)`. The guard requires five distinct nodes and
`b < d`. The numeric comparison makes this rule sensitive to node labeling.
Both matched edge IDs survive the exchange of the middle pins.
For the [example world](../examples/ordered-world.yaml), the first batch
accepts (10,20), rejects (10,30) because rank 0 claimed 10, and accepts
(40,50). Inspect `trace[0].proposals` for ordered IDs, bindings, read and
write sets, events, decisions, blockers and committed outputs.

## Continue from a result

Supply the previous result as a final argument and omit initial edges.
Choose a new destination for the output.

```sh
cat > build/continue.yaml <<'YAML'
schema: ordered-world.v1
mode: snapshot
steps: 2
edge_cap: 128
node_cap: 128
YAML
"$bin" sdk execute build/swap.json build/continue.yaml cpu build/first.json > build/rest.json
```

The second batch accepts (10,30). The next search reports quiescence
at batch 2 with three cumulative rewrites. A checkpoint binds the
semantic program digest, execution mode, batch, cumulative count,
ordered edges, live birth identities and both next handles. Its checksum
detects accidental changes. It does not authenticate the supplied history.
The runtime revalidates the compiled program against its source and
restores only the checkpoint from the earlier result.

## Author a rule

Use one rule as above or a mapping with `schema: rewrite-rules.v1` and a
`rules` list of up to 16 rules with unique IDs. Each rule declares
`rule_schema: 1`, its ID and positive integer version, `target: ordered_hypergraph`,
`phase: rewrite` and `conflict: ranked_disjoint_writes`. Identifiers use
1–48 ASCII letters, digits, underscores, dots or hyphens.

- **Match** binds 1–4 distinct edge IDs. Pins are ordered lists of 1–8
  node variables. Repeated names unify, including within an edge. Different
  names can alias. Equal pin tuples with distinct IDs remain separate.
  An optional `read_only: true` pattern supplies context. At least one
  matched edge must be writable.
- **Guard** optionally supplies `distinct` over two or more bound node
  names and `less_than` over one ordered pair of those bound inputs.
- **Replace** emits zero or more edges. Use `preserve` with a writable
  matched name or `create` with a new output name, and supply ordered
  `pins`. Omitted writable edges are deleted. Each output has one owner.
  Declare new node names in `fresh` in allocation order. Every fresh name
  must occur in an output. [Split an edge](../examples/split-edge.yaml)
  demonstrates two children sharing a fresh node.
- **Limits** bounds `emits` and `fresh_nodes` separately at 0–8 per
  proposal. The interpreter checks these limits before matching.

## Arbitration and identity

Each search uses a frozen state. The matcher indexes arity and pin
positions, then joins the smallest available incidence lists. Rank is
descending unsigned `priority` (default 0), ascending rule ID and
lexicographic numeric edge handles in the declared `order`. Order must
mention every matched edge exactly once. Ranks are zero-based.

In `snapshot` mode, the first eligible proposal wins. Later proposals
lose to earlier winners on overlapping writes or deletion of a resource
needed by the other proposal. Shared snapshot reads may coexist with
preserving writes. A losing proposal claims nothing. In `serial` mode,
one winner commits per step. The next search rematches the updated state.
A step with no matches stops at quiescence without advancing the batch.

The engine counts the complete next edge and node sets before allocating.
Nodes are live while referenced. Handles start above each initial maximum
and never recycle. Only winners receive consecutive fresh handles in
rank order and then declaration order. The maximum unsigned 32-bit value
is reserved for exhaustion. Separate birth IDs derive from the rule event
and output name. Events include the batch, normalized rule digest, matched
edge birth IDs and ordered pin birth IDs. Removing an unrelated earlier
winner can shift numeric handles without changing these birth IDs.

Exit 0 means completion or quiescence. Exit 1 returns a stopped result
with `edge_capacity`, `node_capacity` or `id_exhaustion`. No winner in
that batch commits or receives IDs. The last committed state remains
available for continuation with more capacity. Exit 2 covers invalid
requests and work budget violations and emits no result.

A call allows 1–128 steps, up to 4,096 live edges, 32,768 live nodes,
one million candidate edge visits and 4,096 full proposals across all
steps. Sources are limited to 16 KiB and worlds to 256 KiB with the
shared YAML parser's 8,192-location bound. Split long runs into shorter
calls to bound trace size. The [installed contract](../tests/contract/rewrites.py)
compares independent enumeration, conflict chains, two rank orders,
serial rematching, fresh identities, capacity stops and resumed histories.
