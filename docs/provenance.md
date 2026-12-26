# Event identity and computational provenance

The CPU diagnostic answers two questions about a recorded run. Which
writes supplied this update? Which events and newborns have the same
computational history in another run? A dependency shows that a value was
read. Use [counterfactual attribution](attribution.md) to test which individual or paired Life edits change an outcome.

Use [durable event recording](event-recording.md) for indexed windows, individual H1 candidates, explicit rivals and native suppression experiments. The trace format described here retains batch-level H1 dependencies.

## Trace a matched Life fork

From the repository root, with the built binaries on PATH, use fresh
campaign and export paths. Skip the first two commands if the examples
already exist.

```sh
biosphere run examples/life.yaml campaigns/life
biosphere fork campaigns/life examples/life-fork.json campaigns/branches
for arm in control sham intervention; do
    biosphere project trace campaigns/branches --run "$arm" \
        --parent campaigns/life --export "build/$arm.json"
done
biosphere project correspond build/control.json build/sham.json
biosphere project correspond build/sham.json build/intervention.json > build/delta.json
biosphere project slice build/intervention.json 1287 --direction forward
biosphere project slice build/intervention.json 1325 --direction backward
```

The 11 by 9 example runs through tick 48. Tick zero and 48 updates give
4,851 cell events. At tick 12, after 13 grids, the sham and intervention
each insert event 1287 at site 37 (x = 4, y = 3). Event 1325 updates
that site at tick 13. Use an event's full ID or its zero-based index.
Indices belong to one trace and can shift across arms.

* Control and sham share all 4,851 simulation event IDs. The extra sham
  write is the actual producer for subsequent reads. It passes through the
  previous semantic version because the journal sets the existing value.
* Sham and intervention differ at 3,333 event addresses including the
  edit. Only 349 of these have different output values. At ten addresses,
  the same live value has a different lifetime identity. The forward
  slice includes reads whose results happened to agree.
* A slice includes the requested event, the reachable indices in execution
  order, their inclusive time window, trace digest and instrumentation
  level. The report counts fixed-zero reads and reads from producers
  outside the slice separately. Both are resolved. Dropped edges and unresolved inputs are zero at that level.
  The exporter refuses incomplete records. Initial values are roots and
  the fixed boundary is a known constant.

## Reading the trace

The export is a checksummed JSON document in `biosphere.provenance.v1`.
It binds the source campaign, run, attempt, evidence and worker digests,
the replay binary and the normalized origin. The checksum detects file
changes under a trusted local workflow. It provides no authentication.

| Field | Meaning |
|---|---|
| `key` | Tick, operation, logical subject. Match these addresses only within the same origin. |
| `id` | Digest of format, origin, key, ordered semantic input versions, output values and decision details. Equal values can have different histories. |
| `reads` | Pairs of earlier event index and output ordinal. A JSON null represents a fixed zero outside the Life grid. |
| `writes` | Local site, value, semantic version and optional lifetime identity. Every write has a distinct producer reference, including unchanged values. |
| `created`, `entity`, `destroyed` | A birth write sets `created`. Its entity ID hashes the birth tag, creating event ID and output ordinal. Survivors retain that ID until destruction. |

The origin includes the model and seed. Growth excludes the allocator's
starting number and graph capacity is a limit outside the update rule.
Swaps retain initial edge IDs in the origin because their order affects
arbitration. The [installed test](../tests/contract/provenance.py) shifts
the growth allocator by 100 and compares an uninterrupted run with a
capacity-stopped run resumed at batch four. All 63 edge births correspond.

`correspond` counts identical event IDs at matched addresses and returns
changed pairs with separate value and lifetime flags. Each entry in
`identical_ranges` gives the starting left and right indices and the
length of a consecutive match. Unmatched indices
stay on their own side. Birth correspondence uses exact entity equality.
A shared ID identifies equivalent computation, which can also arise in
independent deterministic runs. Source records establish recorded lineage.
There is no heuristic rematching of reoccupied sites or reused local IDs.

## Instrumentation and verification limits

* Life records eight samples in row order and the center last. A dead to
  live transition starts a lifetime. A site uses row-major indexing.
* Gray–Scott records center, left, right, top and bottom. Each write stores
  both concentrations as unsigned IEEE binary32 bit patterns.
* Growth reads one old edge and replaces it with two children. Ordered
  swaps use one conservative dependency on the full old edge set per
  batch. Decisions record tested pairs in order, including misses and
  which claim blocked a rejection. A quiescent attempt writes no edges.
  Individual adjacency lookups and claim flags have no separate versions.
* The diagnostic covers logical model state. It excludes machine-level
  memory traffic, scheduling, observers, storage and allocator bookkeeping.
  Ordinary workers and checkpoint formats are unchanged. Accelerator,
  neural, coupled and third-party execution remain outside this coverage.

Choose a unique treatment or run ID with `--run`. For a restore, repeat
`--parent` nearest first, up to eight ancestors. The tracer replays each
source in temporary storage, checks the locked job and result evidence,
verifies checkpoint links and keeps the parent prefix through the restore.
Every reproduced file except writer telemetry must match the source byte
for byte. Between sparse snapshots, the graph describes the instrumented
replay. Only saved observations can be compared against the original.

The limits are 256 steps, 50,000 events, 50,000 grid site versions per
source including initialization, 4,096 live edges and 50,000 possible
ordered pair tests per swap study. Native worker limits still apply. Use
a completed CPU attempt or an edge-capacity stop. The command refuses
ambiguous runs, missing ancestry, incompatible comparisons and existing
exports. Keep generated traces in ignored local storage.

## Persistent growth identities

For complete H2 v2 runs, trace exports add a top-level `birth_ids` map
from replay lifetime IDs to persistent 128-bit checkpoint identities.
The v1 event list and its correspondence rules stay unchanged. Each
growth source reports its lineage status. Use [project lineage](../protocols/rng-v2.md)
to compare counterfactual priorities for shared output slots.
