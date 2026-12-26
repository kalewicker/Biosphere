# Identity, update dependencies and sham replay

These boundaries matter for M08 causal tools in the original plan, especially
section 11.4. A replay, a computation dependency and an experimentally
measured effect answer different questions. Keep their evidence separate.

## How are new objects identified?

[CPU provenance replay](provenance.md) gives live cell lifetimes and
growing edges a birth identity derived from a creating event and its
output ordinal. The table describes the underlying storage and the
profiles outside that diagnostic.

| Path | Identity today | Implication for comparing branches |
| --- | --- | --- |
| [Growing hypergraph](../compute/cpu/hypergraph.cpp) | H2 keeps an allocator handle and a [128-bit birth ID](../protocols/rng-v2.md) per edge. H1 swaps preserve handles. | Match H2 branches by birth ID. Local numbers can repeat across histories |
| [Life](../compute/cpu/life.cpp) and [Gray–Scott](../compute/cpu/field.cpp) | Coordinates index sites in state buffers | A new live cell has a site, with no separate persistent ID for this lifetime |
| [Neural units](../engines/neural/model.py) | Numbered slots can be reactivated | Slot identity alone cannot distinguish two activations |
| [Detected specimens](../science/specimens/detectors.py) | Detector name, frame and ordinal identify detections. Overlap links observations over time | These links are inferences by the detector |
| [Coupled transfers](../engines/coupled/world.py) | Arm, tick, agent and port identify a ledger entry | Transfer identity applies to a recorded exchange |

## Can we reconstruct every update's inputs and outputs?

Ordinary workers retain trajectory evidence. For small CPU campaigns,
the [trace command](provenance.md) replays the native kernels in a
separate process and compares every reproduced scientific artifact with
its source. Life records neighbor and self reads, including fixed boundary
constants. Gray–Scott records the five input cells for each pair of
outputs. Growth records each split. Competing swaps record ordered
tests and claims in a single batch event, including failed matches.
The [durable recorder](event-recording.md) separately resolves each
ordered candidate, its reads, its writes and the winners holding its
inputs. Sparse source frames allow verification only at observed points.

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

The [dense CPU audit](baseline.md#what-the-causal-checks-establish)
checks the E05 journal separately from simulation identity. The sham
forwards the old semantic version. Its extra event shifts producer
indices, while the 4,851 aligned initialization and update IDs agree.
This comparison does not cover GPU event IDs.

Other uses of the word sham have narrower meanings.

* [Cell and object attribution](../runtime/attribution.py) compare the
  replayed Life frames after writing the existing values for each
  candidate group. [Organization](../runtime/organization.py) repeats
  this check against the baseline for that initial context. Identical
  frames under the same detector give the same observations. Track
  correspondence across a real edit remains an inference.
* [Replication](../runtime/replication.py) and [factorial designs](../runtime/factorial.py)
  use the environment comparison above. The factorial sham evaluates
  the joint schedule. Each comparison is conditional on its source.
* [Regulation](../runtime/regulation.py) uses a challenge-free schedule
  for each policy. The matched open-loop command replay must reproduce
  the corresponding closed-loop sham trial. This permits differences
  between policies and exposure histories.
* [Discovery](../discovery/e07.py) compares an unedited control with the
  full parent suffix. It has no extra sham journal. Gray–Scott restore,
  H2 capacity continuation and neural checkpoint continuation also
  lack a separate no-op edit arm. Their replay tests cannot qualify
  an exact sham fork.
* The [H1 suppression experiment](event-recording.md) recognizes a
  selected winner in the sham and lets it claim both inputs. Native
  scientific files must match the source. The recorder also checks
  the sham decisions and edge values against independent arbitration
  within the window. Writer telemetry is excluded.

The [H2 lineage experiment](../protocols/rng-v2.md) adds a separate
sham for the logical birth and priority trajectory. It validates a
suppression request without applying it. Candidate records and live
IDs agree exactly with the control. This check covers the derived
experiment and leaves native device state outside the sham comparison.
