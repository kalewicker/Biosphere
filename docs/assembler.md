# Planted assembler calibration v1

## Fixed engineering checks

Use seeds 41 through 46 inclusive, 48 transitions, four arrivals per
transition and a two-interval persistence threshold. Compare intact worlds
at join probabilities 0, 0.05, 0.25 and 1. Require zero maximum reuse depth
at probability zero in every replicate and strictly increasing mean maximum
confirmed level across the four groups. Individual runs may tie or reverse.
Require exact agreement on confirmed type sets, levels, first confirmation
ticks, novelty, instance parent edges and event depths in every world.
A missed type fails even if the levels of all matched types agree.

At probability one also run the population limit, rapid decay, type limit,
scheduler starvation, timer, maker alone, joiner alone and connected pair
on all six seeds. Require each fault to activate, no joins in either isolated
half, and identical public event histories for connected and intact runs.
Keep every row, including null maxima for empty populations. These checks
test the instrument and fixtures. They do not test blind fault diagnosis.

## Run it

Use the [CPU build](../README.md#build-and-run) on PATH and fresh export paths.

```sh
biosphere project assembler --export build/panel.json
biosphere project assembler --world intact --seed 41 --probability 1 --export build/reference.json
biosphere project assembler --world timer --seed 41 --export build/timer.json
```

The default panel retains the 72 scores, event, ledger and measurement
digests, fault counters, denominators and up to three mismatched keys per
comparison. To inspect a row, rerun its world, seed, probability and
survival. A single run includes the full events, measurement and truth.
Only the events are detector inputs. Keep the rest, including the name and
counters, away from any future blind diagnosis. The report digest covers
canonical compact sorted JSON before adding the digest field. Use the
three component digests to compare a panel row with a single run.
An export prints a summary and refuses an existing file. Without an export
the CLI prints the whole report. A scoring failure returns 1 with evidence.
Invalid arguments or file errors return 2.

## How the control works

The [world](../engines/assembler/world.py) starts with one atom of each
of four types. Each transition proceeds in order.

1. Each live item independently faces decay with probability 0.02.
2. Group survivors by hidden level. An item born at t becomes eligible at
   t + 3, after two complete observed intervals. In seeded order, greedily
   pair distinct types within a group. Each item gets at most one offer.
3. With probability p, consume both partners and create an item one
   level higher. The unordered pair of type keys determines its opaque
   type. The two event identities, seed and tick determine birth identity.
4. Supply another four atoms. Newborns face decay from the next transition.

Decay, order and join draws are keyed separately by seed, clock and item
or pair. A blocked offer leaves both partners alive. A join reads exactly
the two consumed items. Idle items have no update event.

The [detector](../runtime/assembler.py) receives clocked events with
opaque outputs and producer references. It reconstructs live inventories,
assigns frame and ordinal observation keys, and invokes the same
[dependency and reuse measurements](complexity.md) as recorded windows.
It receives no levels, decay parameters, seed, fault label or lifetime
ledger. The scorer derives confirmation from exclusive death times and
baseline membership. For balanced trees the expected depth equals the
hidden level plus one if any leaf entered after initialization, plus one
for a terminal decay. This gives a separate check on the longest-path
algorithm. The comparison covers recorded productive and decay events.
It excludes scheduler decisions and failed offers.

| World | Single change |
|---|---|
| intact | Reference dynamics |
| population | Refuse incoming atoms above 12 live items |
| decay | Raise decay probability to 0.50 |
| types | Admit at most ten distinct types over the whole history |
| scheduler | Admit only every sixteenth offer |
| timer | Disable joining from tick 16 inclusive |
| maker | Keep production and decay, disable joins |
| joiner | Receive empty batches, no internal production |
| connected | Pass four identity and type tokens per tick from maker to joiner |

The split uses a local batch interface. The receiver accepts a separate
source stream and rejects duplicate input identities or a wrong batch
count. The [contract](../tests/contract/assembler.py) also removes each
parent separately from a four-atom input and checks that the target
product type disappears. These fixtures run in Python with in-memory
events. Integration with arbitrary campaign ports and native recording
archives remains open.

## Reference results

| Join probability | Maximum confirmed levels in seed order | Mean |
|---:|---|---:|
| 0 | 0, 0, 0, 0, 0, 0 | 0.00 |
| 0.05 | 3, 3, 3, 3, 3, 2 | 2.83 |
| 0.25 | 5, 4, 5, 4, 5, 5 | 4.67 |
| 1 | 5, 5, 5, 6, 5, 6 | 5.33 |

The panel matched 1,317 type confirmations, 16,382 item parent sets
(including atoms with empty sets) and 20,070 event depths with zero
discrepancies. All five faults activated on each seed. The maker alone
reached level zero. The empty joiner had no confirmed types. Connecting
them reproduced each intact event stream. These counts include repeated
histories and are engineering comparisons, not independent samples.

### Deliberate failure

```sh
biosphere project assembler --world intact --seed 41 --survival 4 --export build/mismatch.json
```

Expect exit 1. This changes the detector without changing when the world
can consume constituents. Fourteen of 16 confirmed types have incorrect
levels. The maximum falls from the true 5 to a measured 1, even though
both sides count 14 novel types. The default exact match depends on
maturation, complete event access and unambiguous type keys. It gives
no error bound for Life, continuous fields, incomplete traces or unknown
construction laws.
