# Abstract token batches (SUB07)

Use the [CPU token game](../engines/chemistry/tokens.py) to run one
ordered batch at a time. The [example](../examples/tokens.json) begins
with three A tokens, two B tokens and no C tokens.

```sh
bin=build/cpu-dev/biosphere
"$bin" project tokens examples/tokens.json > build/tokens-1.json
"$bin" project tokens examples/tokens-next.json build/tokens-1.json > build/tokens-2.json
ctest --preset cpu-dev -R '^token_batches$' --output-on-failure
```

The join consumes one A and one B to produce one C. The split reverses
that operation. Both decisions read the same starting counts.

| Batch | Requested joins / splits | Accepted joins / splits | Final (A, B, C) |
|---|---:|---:|---|
| 1 | 3 / 2 | 2 / 0 | (1, 0, 2) |
| 2 | 1 / 1 | 0 / 1 | (2, 1, 1) |

In batch one the missing C blocks every split. In batch two the missing
B blocks the join even though the split returns B. The conserved totals
A + C and B + C stay at three and two respectively.

## Model and decisions

The first document includes a `model` and `requests`. For subsequent
batches pass the [requests only](../examples/tokens-next.json) and the
previous CLI result. Requests map transition IDs to nonnegative copy
counts. Omitted transitions request zero. The CLI rejects duplicate keys.

- `stocks` declares a positive capacity per named type. Giving `initial`
  allocates a slot even for zero tokens. Omitting it reserves the schema
  and defers allocation until the first accepted production. An absent
  stock reads as zero. Allocated slots persist after depletion.
- `slots` bounds the number of simultaneously allocated types.
- `transitions` maps each ID to `consume` and `produce` maps with positive
  integer coefficients. Either map can be empty. A rule may also declare
  inclusive lower bounds in `at_least` and exclusive upper bounds in
  `below`. These tests observe the starting counts once per batch.
- `order` lists every transition exactly once. Each enabled transition
  reserves as many requested copies as the remaining inputs permit before
  the next transition reserves its inputs. No product is available during
  this pass. Map insertion order has no effect.
- Optional `conserved` rows assign signed integer weights to tokens.
  Unlisted weights are zero. The engine compiles a signed column for
  each transition by subtracting consumption from production. Every
  conserved row must have a zero dot product with every column.

For example, a single token checked by `"at_least": {"gate": 1}` can
enable many copies. Putting that token in both `consume` and `produce`
reserves it once per copy. Only one copy can use that single token in a
batch, even though the net change is zero.

## Commit and recovery

`TokenGame.prepare(requests)` freezes decisions and checks projected
capacity before emitting ledger entries. `commit(requests, batch)`
checks the model and prior state, repeats input reservation, verifies
one posting per accepted transition, side and token, then compares
the resulting counts with the signed matrix calculation. It checks
conserved totals against the initial quantities. Any failure leaves the
committed state unchanged. `step(requests)` combines both calls.

The receipt includes decisions, separate debits and credits, net changes,
generated types and conserved totals. An incidence index maps changed
stocks to transitions whose inputs or predicates depend on them. Only
those transitions need a new eligibility check. The receipt lists them
under `reevaluated`.

`snapshot()` includes the model, tick, allocated counts and eligibility.
`TokenGame.restore(checkpoint, expected)` accepts a separately retained
digest, recomputes eligibility and checks capacity and conservation.
The digest alone cannot establish the history of an untrusted snapshot.

The model supports up to 128 types, 128 transitions and 32 conserved
rows. Counts range from zero through 2⁶³ − 1. Positive coefficients,
thresholds and requested copies are at most 2³¹ − 1. A batch has at
most 8,192 aggregate ledger entries. Model JSON is bounded to 256 KiB
in canonical form and CLI files to 4 MiB. These are abstract counters.
The [spatial chain benchmark](chemistry.md) has its own fixed dynamics.

The [installed tests](../tests/contract/tokens.py) cover competing
reservations, unchanged gates, generated stock limits, duplicate
postings, interrupted execution at a committed boundary and 1,024
small paired-rule cases.

## Device reservations

```sh
bin=build/macos-metal/biosphere
"$bin" project tokens examples/tokens.json --backend metal > build/batch.json
"$bin" project tokens examples/tokens-next.json build/batch.json
"$bin" project families --run SUB07 --backend metal
ctest --preset macos-metal -R '^token_metal$' --output-on-failure
```

CPU remains the default. The CLI and Studio family selector can request
an installed Metal, CUDA or ROCm worker. A missing worker fails the
request. Placement metadata sits outside the portable checkpoint.

The first dispatch evaluates eligibility against the original counts.
The second reserves inputs in declared order within each group of
transitions connected by shared consumption, including indirect links.
Groups with disjoint inputs run independently. A predicate can inspect
a stock in another group because eligibility is frozen before reservation.
Consumed and returned units stay unavailable until the next batch.

The host groups rules, constructs gross postings and independently
recomputes all decisions before commit. Capacity, generated slots and
conservation checks still apply. For R rules and S stocks the packed
buffer uses 4 × (2 + 4R + 2S + 3RS) bytes on each side, up to 199,688
bytes each. This excludes driver allocations and host JSON objects.

The [M1 Pro receipt](../benchmarks/receipts/token-metal-m1-pro.json)
covers the [device contract](../tests/contract/token_device.py), including
128 rules over 128 stocks, wide counts, ordered conflicts and CPU/Metal
continuation in both directions. Physical CUDA and HIP validation remains open.
