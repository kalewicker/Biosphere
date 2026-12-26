# Identity, update dependencies and sham replay

These boundaries matter for M08 causal tools in the original plan, especially
section 11.4. A replay, a computation dependency and an experimentally
measured effect answer different questions. Keep their evidence separate.

## How are new objects identified?

There is no shared birth-event identity scheme.

| Path | Identity today | Implication for comparing branches |
| --- | --- | --- |
| [Growing hypergraph](../compute/cpu/hypergraph.cpp) | Each output edge receives the next integer in traversal order. The [checkpoint](../io/checkpoint/hypergraph.cpp) retains the next unused ID. Competing swaps preserve edge IDs. | A restored allocator repeats the sequence for identical histories. Different births can consume the same local number across branches |
| [Life](../compute/cpu/life.cpp) and [Gray–Scott](../compute/cpu/field.cpp) | Coordinates index sites in state buffers | A new live cell has a site, with no separate persistent ID for this lifetime |
| [Neural units](../engines/neural/model.py) | Numbered slots can be reactivated | Slot identity alone cannot distinguish two activations |
| [Detected specimens](../science/specimens/detectors.py) | Detector name, frame and ordinal identify detections. Overlap links observations over time | These links are inferences by the detector |
| [Coupled transfers](../engines/coupled/world.py) | Arm, tick, agent and port identify a ledger entry | Transfer identity applies to a recorded exchange |

For a feature that needs birth provenance, preserve existing local IDs
for storage and replay. Record the creating event and output ordinal
separately. Decide how to represent common history before the fork and
how to match corresponding events after it. A branch-local counter alone
cannot answer either question.

## Can we reconstruct every update's inputs and outputs?

The native CPU kernels do not emit complete per-update read and write
sets. Life samples neighbors and writes the next grid. Gray–Scott calls
the field stencil and swaps buffers. The [hypergraph worker](../engines/hypergraph/hypergraph.cpp)
records candidate pairs and conflict decisions for competing rewrites.
Those entries identify participating edges but omit some dependencies,
including unsuccessful searches and arbitration reads. State diffs also
miss reads and writes that preserve the value.

For a bounded causal slice, a useful first test would trace a small CPU
world over a specified interval, identify the producer of each input
version, preserve no-op writes and mark unknown inputs and dropped
records. Verify that enabling tracing leaves the state trajectory unchanged.
The current engines do not provide this facility.

## Does a sham fork reproduce its parent?

The [Life comparison](../engines/lattice/fork.cpp) checks every suffix
count and every available parent frame digest against the control. It
compares all sham frame digests and counts with the control. The sham
writes the existing value back. Its command, run ID and attempt ID remain
distinct. The standard parent records every fourth grid. The
[E05 regression](../tests/contract/e05.py) also records a dense parent
and compares all 37 serialized grids at ticks 12 through 48 directly
against its sham.

[Environment branches](../runtime/branch.py) check exchange records
against the source suffix after removing the intervention receipt,
and compare recorded measurement series. The sham evaluates a candidate
without applying it. This checks observable replay and state digests.
Unrecorded internal engine activity is outside that comparison.

The [neural sham repair](../engines/neural/study.py) has different
semantics. It gives an intact model additional training to control for
repair work. Its performance can change. Exact replay of a no-op fork
is a profile-specific contract.
