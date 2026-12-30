# SUB10 recursive references

The [CPU arena](../engines/recursive/arena.cpp) implements one ordered
growth law with shared descendants and cycles. It has its own CLI
and checkpoint format. The [Studio trace inspector](studio.md#trace-inspector)
opens completed checkpoints. Campaign scheduling, accelerator operation
sets and arbitrary user-defined growth rules remain
outside this implementation.

## Run a bounded example

Use new output directories. The [example](../examples/recursive.json)
requests four generations under a 20-node cap. The dry run predicts
three committed generations and rejects a fourth that needs 33 nodes.

```sh
bin=build/cpu-dev/biosphere
"$bin" recursive-plan examples/recursive.json
"$bin" recursive examples/recursive.json build/recursive-parent || test "$?" = 1
python3 -c 'import json; p=json.load(open("examples/recursive.json")); p["node_cap"]=33; print(json.dumps(p))' > build/recursive-child.json
"$bin" recursive build/recursive-child.json build/recursive-child build/recursive-parent
```

A horizon returns 0, a capacity stop returns 1 with the last complete
state, and an invalid request returns 2. A child reads the parent's
`state.bin` and matching `report.json`, records its source digest and
continues to the absolute generation in its own plan. The parent stays
unchanged. The two files are published separately, with the report
last. A missing report makes the directory unusable for recovery.

## Identity and traversal

The initial ordered lists are A → [A, B, C], B → [C] and C → [].
C has one identity and two incoming references. A unique breadth-first
walk visits three nodes and examines four links. The other query unfolds
every path from A to a finite depth. At depth two it visits eight
occurrences, including the root. Neither query assigns a numerical value
to a cycle.

Slot and allocation generation together identify a node. Slots grow
monotonically and are never recycled. A fresh pair of identical leaves
has distinct identities. The initial frontier contains C. Each frontier
node receives ordered links to A and two new children. All new children
form the next frontier. The first cohort is generation zero. At generation
`g`, the frontier width is `2^g`, the node count is `2 × 2^g + 1` and
the number of links is `3 × 2^g + 1`.

The plan declares seven nonnegative integer controls.

| Control | Meaning |
|---|---|
| `generations` | Absolute expansion horizon through 32 |
| `node_cap` | Maximum live nodes through 1,048,576 |
| `frontier_cap` | Maximum width of a committed cohort through 1,048,576 |
| `workspace_bytes` | Old plus proposed arena storage during a transition |
| `checkpoint_bytes` | Maximum canonical state size |
| `visit_cap` | At most 4,000,000 scheduled node visits per query, at least one |
| `unfold_depth` | Maximum path length through 64 for finite unfolding |

Byte limits are unsigned 32-bit values. The starting state must fit.
A counted forecast precedes construction of each complete cohort.
The workspace counts 32 bytes per node in both live arrays. Traversal
queues, reports, allocator overhead and file buffers are separate.
A rejected expansion leaves every link and handle unchanged.

The report distinguishes growth generation from evaluated traversal
depth. Each query records discovered identities, visits, examined links
and repeated targets. A repeat can be a cycle or a shared reference.
A traversal that cannot enqueue another required visit sets
`budget_stop`. Its counts are partial and the graph is unaffected.

## Recovery checks

`BSRCRS01` contains an eight-byte tag, generation and row count, all
allocation generations, then ordered rows of degree and target
(slot, generation) pairs. Integers are little-endian uint32. Recovery
checks the extent and budgets, establishes all identities, resolves
every handle and verifies the seed and growth law. This rejects stale
handles, malformed cycles and reordered links even if a modified file
is accompanied by a matching digest.

The [contract](../tests/contract/recursive.py) constructs the expected
bytes independently and checks cap boundaries, traversal counts, forged
inputs and byte-exact continuation. See [B04](release.md#sys27-bounded-growth)
for timed recovery and comparison with H2.
