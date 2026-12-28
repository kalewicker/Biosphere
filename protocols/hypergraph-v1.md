# Ordered hypergraph v1

The [competing rewrite](../examples/hypergraph.yaml) and [growth](../examples/growth.yaml) recipes use `biosphere.hypergraph.ordered` version `0.1.0`. Each study has one treatment and one seed. The seed is recorded for provenance. Both rules are deterministic. Choose a required backend from `cpu`, `metal`, `cuda` and `rocm`. Device preflight runs a conflict and a doubling before a campaign is created.

## H1 · Competing writes

Each edge carries a unique integer ID and an ordered triple of unsigned 32-bit nodes. Equal triples with different IDs remain distinct. Match a left edge (a,b,c) with a right edge (c,d,e) when all five nodes are distinct and b < d. The `swap_middle` rule exchanges b and d, retaining both IDs. Only writes to the same edge conflict.

The CPU visits pairs in lexicographic order of **left and right edge IDs**. It takes a pair if neither edge is claimed. The input stays fixed until all winners have written to a separate output. For the example the first batch has three candidates.

| Pair | Decision | Result |
|---|---|---|
| (10,20) | Accept | 10 becomes (0,3,2) and 20 becomes (2,1,4) |
| (10,30) | Reject because 10 is claimed | 30 remains (2,5,6) |
| (40,50) | Accept | 40 becomes (7,10,9) and 50 becomes (9,8,11) |

With a longer horizon the second batch accepts (10,30). The third attempt finds no matches and reports `quiescence` at committed batch 2. The endpoint `accepted_rewrites` counts all winners, including those from before a restore.

The GPU uses two dense rank tables over sorted edges. Each pending pair checks for earlier pending pairs incident on either edge, in either role. Pairs with no such predecessor win together. A separate dispatch removes their conflicts. The host reads back the marks and repeats while any pair remains pending. For the chain (1,2), (2,3), (3,4), the last pair wins in round two. A final dispatch writes the next state. The serial worker reports zero parallel rounds.

## H2 · Allocation and recovery

The `double_live` rule treats every stored edge as live. Starting from one edge, it replaces each parent with two copies with fresh consecutive IDs in parent ID order. Capacity and ID space are checked before a batch writes anything. The [growth recipe](../examples/growth.yaml) requests five batches with a cap of 20. Its fifth attempt stops with `edge_capacity` at 16 live edges. A stopped run returns CLI status 1 and retains its checkpoint and evidence. The report leaves the endpoint missing.

```sh
biosphere run examples/growth.yaml campaigns/growth
# After checking the expected capacity stop, start a child.
biosphere restore campaigns/growth 4 campaigns/growth-child --edge-cap 40
```

The child records the parent campaign, original run, old cap, batch and checkpoint digest. Increasing the cap changes the study and run IDs. The parent stays intact. The child commits one batch and returns `live_edges` of 32. This fixture tests allocation and recovery only.

## E03 · Recover after writer interruption

Each new hypergraph checkpoint has a data file `B.hg` and a commit record `B.manifest.json` in the attempt output. The worker writes each file to an exclusive temporary path in the same directory, calls `fsync`, verifies the bytes by reading them back, renames the file and syncs the directory. It finishes the data file first. **The manifest rename commits the checkpoint.** Each manifest binds the run, attempt, model digest, batch, binary schema, byte length and SHA-256 digest.

```sh
biosphere restore campaigns/interrupted latest campaigns/recovered
```

Under the campaign lease, `latest` checks the locked attempt input and scans final manifest names within the attempt horizon. It chooses the highest batch whose canonical manifest matches the attempt and data and whose state decodes successfully. A loose data file or temporary manifest has no authority. If no generation validates, the command exits with status 2 before creating a child. A numeric restore still requires a completed or stopped parent and the exact requested checkpoint. Use numeric restore for older campaigns that predate manifests.

Recovery copies the verified checkpoint into a new campaign and records the parent attempt and manifest digest in the lock. The original failure remains unselected. Neither a terminal result nor a SQLite row is needed to recover an interrupted attempt. Reindexing rebuilds the checkpoint table transactionally from verified generations. For completed and stopped attempts, reporting also requires the full set promised by the terminal evidence.

### Reproduce the interruption test

```sh
ctest --preset cpu-dev -R '^checkpoint_e03$' --no-tests=error --output-on-failure
```

The [contract](../tests/contract/e03.py) runs the 20-edge parent and a 40-edge control child. Two additional children use a [test-only worker](../tests/contract/e03_writer.cpp) that executes the production writer and raises SIGKILL at batch 5. Both die after writing all 32 edges and before publishing terminal evidence. The [CPU receipt](../benchmarks/receipts/checkpoint-e03-cpu-arm64.json) records the outcomes.

| Interruption | Valid batches on reindex | Recovery starts at | Batches replayed |
|---|---|---|---|
| Temporary manifest flushed, before rename | 4 | 16 edges | 1 |
| Manifest renamed and directory synced | 4, 5 | 32 edges | 0 |

Both recovered checkpoints match the control byte for byte. The contract also covers a missing coordinator outcome, a truncated manifest, a manifest copied from another attempt, damaged state bytes and loss of all valid checkpoints. E03 tests worker process death on a local filesystem. Power loss, device cache behavior, disk exhaustion and network filesystems remain untested.

## Bounds and artifacts

- The reference implementation accepts up to 128 input edges and 128 committed batches. The live cap is 1–4096. ID 4294967295 is reserved for allocator exhaustion. An attempted allocation that would use it stops with `id_exhaustion`.
- For n input edges the GPU scratch buffer uses 12n words plus two n² tables for H1. H2 uses only the 12n words. These bounds apply to the kernel buffers. Driver memory, process overhead and JSON reporting are outside this estimate.
- Each nonempty H1 attempt saves `output/B.matches.json` with sorted candidates, accepted pairs, rejected pairs and rounds at old batch B. The evidence distinguishes attempted batches, committed batches and accepted rewrites. A restore starts fresh attempt counters and preserves cumulative rewrites.
- Checkpoints are written at the start, at the configured cadence and at the last committed state. Each `B.hg` starts with ASCII `BSHGRF01`, followed by little-endian unsigned 32-bit words for growth flag, batch, next unused ID, cumulative rewrites and edge count. Rows follow in ID order as four words each (id,a,b,c). Reindex checks logged digests. Restore verifies the selected checkpoint and its structural invariants.
- The [directed graph view](../engines/graph/view.hpp) accepts binary arcs. For triples, explicitly choose `Projection::first_to_last` to expose a → c and discard b. The view preserves parallel edges and shares source indexing with the CPU matcher. Projection leaves the simulation state untouched.

The [contract](../tests/contract/hypergraph.py) checks decisions against an independent serial oracle and compares canonical bytes at every tested batch. See the [CPU](../benchmarks/receipts/hypergraph-cpu-arm64.json) and [Metal](../benchmarks/receipts/hypergraph-metal-m1-pro.json) receipts. The hardware test also imports CPU batch 1 into the device worker and device batch 1 into the CPU worker. It verifies the imported bytes before the next commit and compares batch 2 with the destination’s uninterrupted output. This worker test leaves the CLI’s required campaign placement unchanged. The M1 Pro passed both directions. The full four-backend matrix remains open.

## H1 candidate diagnostics

[CPU event recording](../docs/event-recording.md) resolves left and right blockers, preserves failed tests and checks a single winner suppression against an exact sham replay. H1 ordering, checkpoints and the existing batch trace are unchanged.

## H2 checkpoint manifest v2

New growth campaigns set `birth_protocol` to 2. The host maintains
an ordered vector of [event-derived birth IDs](rng-v2.md) next to the
device-compatible edge buffer. Handle allocation and the `BSHGRF01`
scientific state bytes are unchanged. H1 continues to use v1 manifests.

An H2 v2 manifest adds `birth_ids` in serialized edge order, their compact
JSON digest `birth_sha256`, and `lineage` (`complete` or `truncated`).
The host reconstructs the unique binary tree from the single initial
edge and batch before it commits the live vector. Recovery checks the
same canonical record, so reordering the list and updating its digest
invalidates that generation. Catalogs keep the digest and lineage status.
A complete restore pins the parent birth digest, reconstructs the IDs
and verifies them before dispatch. Increasing the cap preserves identity.

A v1 source can still be inspected and resumed. Its child marks the
reconstructed lineage truncated and carries this status forward. The
paired experiment requires complete evidence. Historical snapshots
remain untouched. The reconstruction depends on the exact H2 topology
and cannot be reused for arbitrary edits or unequal branching.

## Sparse ordered rewrites

The B03 [sparse backend](../compute/common/sparse.hpp) accepts one
immutable, strictly ID-ordered batch of 1 to 1,000,000 edges. It
indexes right rows by first pin and row number, then looks up each
left row's third pin in order. A counting pass refuses more than
8,000,000 joins before allocating pair storage. Each entry holds two
32-bit row indices. Lexicographic order gives the same priority as
the dense rank without multiplying the two dimensions. A join may
still fail the distinctness or middle-pin predicate and be marked
absent. No state is published until the whole batch returns.

The CPU claims edges greedily. The accelerator uses a host-built index
of incident joins ordered by rank. A separate dispatch freezes each
edge's first pending pair. Mutual choices win. Other pending matches
touching either endpoint of a winner lose, and the next round sees only
unresolved matches. Because each winner precedes every competing
pending pair, these disjoint swaps can be committed together. The
device stops with an error after 4,096 unresolved rounds. A final
dispatch copies untouched edges and swaps the winning middle pins.

The [differential test](../tests/contract/sparse.cpp) checks every mark
and output edge against the dense CPU implementation, including H1,
a 63-edge chain, 64 seeded small graphs, absent joins and repeated pins.
At fixed 256 edges it increases fan-in and fan-out together from 1 to
128. Joins increase from 128 to 16,384 while commits remain at 128.
A larger hub must fail the join budget. The dense path retains its
existing campaign role and rejects oversized rewrite calls before
allocating quadratic mark storage.
