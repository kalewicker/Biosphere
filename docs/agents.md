# Agent phases (SUB06)

The [CPU reference model](../engines/coupled/agents.py) advances one
committed phase per call. Start with the [two populations](../examples/agents.json)
and pass the first result to the [next phase](../examples/agents-next.json).

```sh
bin=build/cpu-dev/biosphere
"$bin" project agents examples/agents.json > build/agents-1.json
"$bin" project agents examples/agents-next.json build/agents-1.json > build/agents-2.json
ctest --preset cpu-dev -R '^(agent_phases|coupled_e08)$' --output-on-failure
```

Agents `a` and `b` each request two units from a spring containing three.
The stable tie gives `a` two and `b` one. Agent `a` funds a child with one
unit and returns its remaining unit to the spring on death. Its delayed
message reaches `b` at tick two, enabling the reserve request. The child
has one unit, `b` has three, and the spring has one. Both receipts show
zero residual.

## Inputs and ordering

Supply `initial` only on the first call. It fixes activation, the resource
representation, shared store capacity, named stocks and the agent list.
Agent IDs are unique across populations. Optional `components` hold named
signed 32-bit integers. With no resource exchange, use an empty stock
map, zero capacity and zero stores. No metabolism is implicit.

Each `phase.actions` entry names one agent and may contain the following
actions. An omitted agent still participates and receives its inbox.

| Field | Semantics |
|---|---|
| `requests` | Each claim has a unique `id`, named `source` and nonnegative `amount`. An optional `signal` requires that byte in this inbox. An optional `minimum_stock` tests the source before this activation group clears. |
| `send` | Each message specifies a live `to` ID, byte `value` and `delay` from 1 to 4,096 ticks. Send order within one agent defines distinct event slots. |
| `birth` | Transfer this amount from the post-exchange store to one child. The child inherits the population and components. Its ID derives from the parent, tick and birth event type. |
| `inheritance` | Choose [parent intervals and vertical fields](inheritance.md) for a genome-bearing birth. |
| `variation` | Supply a seed and ordered edits for a genome-bearing birth. Omission clones the genome. |
| `death` | Name the stock receiving the remaining store after birth. The agent retires permanently. |

Synchronous activation reads the same committed stocks for every agent.
The [shared E08 ledger](../engines/coupled/ledger.py) reserves each
receiver's full eligible demand across sources before clearing. Excess
demand over store capacity rejects the phase. For a source containing
`S` with total demand `D`, each claim `d` gets `d × min(S,D) / D`
when `D` is positive. Zero demand transfers nothing.

Use `resource: rational` with reduced strings such as `"3/2"` or `"0"`
for exact shares. Use `resource: integer` with JSON integers for
indivisible units. Floor every share, then distribute each source's
remaining allocatable units in descending fractional remainder order.
Ties use ascending agent ID then request ID. Buffer and storage order
cannot determine a synchronous winner.

Asynchronous activation requires `phase.order` listing each current ID
exactly once. Each agent senses and clears against the previous agent's
updated stocks. The receipt records this order. Births, stock returns
from deaths and outgoing messages commit at the phase boundary in both
models. A newborn can first act in the next phase.

For comparisons across reproductive policies, [selection](selection.md)
branches from the same settled population and records every candidate.

Use [population histories](population.md) to preserve births, deaths,
rejected conceptions and donor contributions across committed phases.

## Recovery and limits

Messages survive sender death. Recipient death cancels outstanding
deliveries and records their IDs. Due messages are consumed once in
event ID order. The checkpoint includes future deliveries, retired IDs
and every used request ID, including suppressed claims. Reusing a
request ID in a later phase fails. The CLI verifies the checkpoint
digest and structure. The Python `restore(checkpoint, expected)` API
also accepts a separately retained digest. The receipt is explanatory
and does not participate in restoration.

A phase stages private balances and checks total inventory before returning
a new state. Invalid actions, overdrafts or capacity errors leave the
caller’s state unchanged. Limits include 256 live agents, 512 sources,
16 components, 64 requests and 16 outgoing messages per agent per phase,
2,048 pending deliveries and 8,192 entries each for request and retired
IDs. Integer amounts fit 63 unsigned bits. Canonical rational strings
have up to 96 characters and the combined denominator budget is 1,024
bits. The checkpoint state is bounded to 2 MiB and CLI files to 4 MiB.

The [installed contract](../tests/contract/agents.py) compares synchronous
receipts across permutations and worker counts, checks integer allocations
against independent quotient and remainder calculations, tests asynchronous
order sensitivity and resumes delayed deliveries across processes.
This CPU interface runs explicit action buffers. [Genome variation](genomes.md) is optional at birth. Accelerator
qualification remains separate.

## Device allocation

Select **Substrate examples → SUB06 Agent** in Studio or use an installed
worker for synchronous integer exchange. The default remains CPU. The
device path rejects asynchronous and rational models, missing workers
and unavailable hardware.

```sh
biosphere project families --plan SUB06 --backend metal
biosphere project families --run SUB06 --backend metal
biosphere project agents examples/agents.json --backend metal > first.json
biosphere project agents examples/agents-next.json first.json
```

The host checks identities and receiver reservations and filters claims
using committed stocks and delivered messages. It groups eligible claims
by source, preserving agent ID then request ID order. Each nonempty
batch uses two dispatches of `agent.integer_shares.v1`.

1. One lane per request computes its integer floor and remainder.
   Three unsigned 32-bit words hold aggregate demand and intermediate
   remainders. Processing the 63 bits of the request in order avoids
   storing a potentially 126-bit product.
2. Each lane ranks its remainder within its source, counting earlier
   requests first on ties. It adds one unit if its rank is below the
   remaining allocatable stock.

The second pass takes quadratic work within each source. Device storage
is 64 bytes per eligible claim, at most 512 KiB for 8,192 requests.
Preflight allows for all submitted claims. An idle phase reports zero
dispatches. Before committing, the host verifies each share, the total
spent per source and the ordering across the rounding boundary. The
existing host lifecycle applies births, deaths and deliveries. Placement
metadata stays outside the checkpoint and phase receipt. A CPU run can
resume a Metal checkpoint and vice versa.

The [contract](../tests/contract/agent.py) compares 13,720 grants with
independent integer division and sorting. It includes zero stock,
maximum 63-bit requests, randomized contention and an 8,192-claim
single source. Phase tests cover permuted storage, multiple sources,
tied ports, suppressed claims and delivery after sender death. The
[M1 Pro receipt](../benchmarks/receipts/agent-metal-m1-pro.json) records
the physical device and result digests. The host arithmetic test runs
the same kernel serially and provides no device evidence.

```sh
ctest --preset cpu-dev -R '^(agent_kernel|agent_phases)$' --output-on-failure
ctest --preset macos-metal -R '^agent_metal$' --output-on-failure
```
