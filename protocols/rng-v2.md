# H2 birth identity and counterfactual draws

The growing hypergraph now keeps a persistent 128-bit identity for each
live edge. The native `double_live` rule still doubles every edge and
consumes no randomness. The optional CPU [lineage experiment](../runtime/lineage.py)
uses these identities for paired candidate selection. Its format is
`biosphere.h2.lineage.v2`.

See [SYS08](rng-v1.md) for threaded execution, observer sampling and the
simulation digest used to compare the resulting exports.

## Run the experiment

With a [CPU build](../README.md#build-and-run) on PATH, use fresh paths.
The supplied parent deliberately stops at the edge cap with exit status 1.
Check for `edge_capacity` and 16 live edges in its report.

```sh
biosphere run examples/growth.yaml campaigns/h2
biosphere project lineage campaigns/h2 --batch 2 --through 4 --export campaigns/h2-paired.json
biosphere project lineage campaigns/h2 --batch 2 --through 4 --keep 5 --export campaigns/h2-limited.json
```

The command replays the CPU attempt, verifies its artifacts and checks the
birth list against a separate derivation from the original seed edge. The
fork must be a committed batch. The endpoint may be any later recorded
batch up to 12. Use `--run` for a particular run ID or treatment. A
restored campaign carries its verified starting commitment. No access to
the parent directory is needed for this comparison.

At each step each surviving parent offers two children. The smallest
`--keep` priorities win, with ties broken by birth ID. The default of
4,096 leaves the entire native growth trajectory eligible. This limit
belongs to the experiment. It never changes the native edge cap.

* The control admits eligible children. For unthinned runs the command
  checks every control birth list against the native growth model.
* The sham checks the suppression target and leaves it eligible. Its
  candidate records, draws, decisions and live IDs must equal the control.
* Suppression removes the target from consideration before ranking. The
  journal records whether suppression was applied. The target defaults
  to the smallest admitted first-batch birth ID. To choose a specific
  admitted child, pass `--suppress` with its 32-digit ID. The default
  depends on admission, so specify a common eligible target when comparing
  different limits.

The export stores each candidate's parent, split event, output slot, birth
ID, priority and admission decision. It includes the initial live IDs,
source identifiers, policy, journal and a digest of the report before the
digest field is added. `shared_priorities` counts common proposals across
batches, including the suppressed candidate at the point of intervention.
Each parent must offer both slots. A shared parent and slot must yield
the same event, birth ID and draw even if admission differs.

With the example above and no thinning, the control reaches 8 then 16
edges. Suppression reaches 7 then 14. There are 22 shared proposals. With
a limit of five, both arms retain five edges at both batches and share
16 proposals. Comparing counts alone would miss the membership change.

## Identity and draw specification

Let H be SHA-256 of UTF-8 compact JSON with no whitespace or newline.
Use JSON arrays, decimal nonnegative integers and the exact ASCII strings
below. Digest strings are lowercase hexadecimal. H128 takes the first
32 hex digits. The H2 initial model permits exactly one edge.

```text
root  = H128(["hypergraph.ordered.v1","initial",0,[a,b,c]])
event = H(["double_live.v1",parent_birth_id,0,0])
child = H128(["birth.v2",event,slot])
word  = uint64_be(first_8_bytes(H(["rng.v2",seed,domain,key,index,retry])))
```

The two zeros in the split key are input version and repeat count. H2
consumes an immutable edge once. Output slots are 0 and 1. Run IDs,
allocation handles, traversal order, batch number and edge cap are absent.
Identical initial contents share a root across seeds. Seed-specific draws
diverge through the explicit seed argument.

The [draw API](../runtime/event_rng.py) accepts a recipe seed in
[0, 2³¹), a domain matching `[a-z][a-z0-9_.-]{0,63}`, a 128-bit birth
or 256-bit event key, a local unsigned 64-bit index and an unsigned
32-bit retry. Both counters default to zero. Each purpose needs a
distinct domain or local index. H2 uses `h2.priority`, the proposed
child's ID and index zero. The 16-digit word sorts in unsigned order.
There is no mutable stream position.

For a uniform binary64 in [0,1), multiply the upper 53 bits by 2⁻⁵³.
For an integer in [0,b), take 1 ≤ b ≤ 2⁶⁴. Reject words at or above
2⁶⁴ − (2⁶⁴ mod b), advancing only the retry field. Return the accepted
word modulo b. Exhausting the retry counter is an error.

### Fixed vectors

For nodes [0,1,2], seed 17, domain `h2.priority` and retry zero, the
[contract](../tests/contract/lineage.py) checks these values.

| Key | Identity | Index | Word |
|---|---|---|---|
| Root | `d9baebac3693dce80f87a50b0c710121` | — | — |
| First split | `fc8e4e808318eef50c56b25c0267d4cff2df148e1d627c04eb82e73babb4bfd8` | 1 | `47176869d21a5f41` |
| Slot 0 | `c93179f4af648cb54b05be65bf8c1c70` | 0 | `c93b98b284d4dcef` |
| Slot 1 | `45eb29225fa4e6cfc13d9138a611570b` | 0 | `9e45c57ba4e86a8a` |

For slot 0 at index zero with bound 2⁶³ + 1, retries 0 and 1 are
rejected. Retry 2 returns 4497133831001414473.

## Scope

The priority experiment compares logical H2 lineages. It does not write
native checkpoints for pruned populations. Native H1 still arbitrates
by ordered handles. Life and Gray–Scott use deterministic cell updates.
E07 keeps its seeded proposal and promotion scheme, and E09 keeps its
founder-specific slot permutations. Their [frozen outcomes](../docs/baseline.md)
remain regression targets. Reused neural slots, asynchronous clocks,
new entities introduced by commands and GPU draw generation require
separate contracts. Matching random words establishes pairing only.
No claim about the effect of suppression across seeds follows.
