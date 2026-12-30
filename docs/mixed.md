# Mixed dynamics in CPU environments

The [mixed recipe](../sdk/templates/environment/mixed.json) adds three laws to
the [reservoir example](environments.md). Copy the template into a fresh
working directory after installing the CPU build.

```sh
cp -R build/installed/share/biosphere/sdk-templates/environment build/mixed-water
cp build/mixed-water/mixed.json build/mixed-water/recipe.json
build/installed/bin/biosphere project plan build/mixed-water/project.json
build/installed/bin/biosphere project submit campaigns/mixed-water build/mixed-water/project.json
build/installed/bin/biosphere project run campaigns/mixed-water
build/installed/bin/biosphere project inspect campaigns/mixed-water water/loop
```

The fast pump initially receives a closed gate. Charge increases by 0.5
per tick until the first reset. Tick 3 opens the gate using tick 2's
charge of 1. The reset law sees the mean of 0, 0.5 and 1. Its hazard
is 1 per time unit over 1.5 units. With seed 27 the reset fires, sets
both registers to 0.25 and blocks the lower priority increment. The
gate sees that change on tick 4. The source switch controls whether
the start law can restart the drive.

## Recipe contract

The optional version 1 `mixed` object owns one to eight dimensionless
binary64 registers in `initial` and two to eight named laws. Supply one
to four `sensors` mapping distinct input names to Boolean switch outputs
(false becomes 0, true becomes 1). Each of one to four `gates` names a
linked switch input. It passes the original signal only when the previous
register value reaches its threshold. Resource transfers still use the
existing exact settlement rules.

At settlement tick t, every law reads the committed snapshot at t−1.
A law runs at positive multiples of its integer `period`. Sampling
`hold` uses the latest snapshot. Sampling `mean` averages the last
period snapshots including t−1. The time interval is period times
the positive `dt`. Each law computes x = bias + gain × sample.

* `euler` proposes adding x times the interval to every target.
* `probability` uses x in [0, 1] once per activation.
* `hazard` treats x as a nonnegative constant rate over the interval.
  The probability of at least one event is −expm1(−x × interval).
  Each activation can produce at most one jump.

A jump applies the same `set` or `add` value to all its targets.
The simulation stream uses the recipe seed, law ID, absolute tick,
site `mixed`, local activation number and slot zero. Every due jump
records its draw and probability before conflict resolution.

With `conflict` set to `ranked`, proposals compete in descending
priority then ascending law ID. Additions fold in this order. A set
conflicts with any other write. A losing proposal changes none of
its targets and reserves none for later proposals. The trace names
the first accepted owner of each conflicting target. With `reject`,
any such conflict fails the exchange. Invalid rates, overflow and
nonfinite values also fail before publishing a new checkpoint.

The checkpoint stores registers and unfinished sums. The global tick
determines each activation number. Interval verification recomputes
the gated signals, proposals, draws, outcomes and final mixed state.
The [contract](../tests/contract/mixed.py) checks same-runtime CPU replay.
Cross-device floating point equivalence and continuous event times
are outside this contract.

## Generated laws

The CPU [generated project](../sdk/templates/environment/generated-project.json)
uses the [inheritance recipe](../sdk/templates/environment/generated.json).
From the repository root with a fresh campaign directory, run

```sh
build/installed/bin/biosphere project submit campaigns/generated sdk/templates/environment/generated-project.json
build/installed/bin/biosphere project run campaigns/generated
build/installed/bin/biosphere project inspect campaigns/generated generated/suffix
```

In `report.runs[0].rule_registry`, follow `versions.heir.parent` to the ID
of `boost`, then to `pulse`. The journal stores each request and its
creator row when available. Match the creator event to the corresponding
mixed law row in the full run. Both accepted and rejected decisions before
the restore point remain visible. Reindexing stores the full journal per run
in `rule_proposals`, so a restored run repeats its inherited prefix.

At tick 4 the committed pulse proposes boost for the fast node. Boost
runs on ticks 5–7. At tick 5 it passes its sampled drive to heir as a
constant. Heir runs on ticks 6–8, outliving its parent. Twin has the same
program as boost and a separate identity. At tick 8 heir cannot copy the
expired boost. The charge sequence is 1, 2, 3, 4, 7, 13, 17, 19, 20, 21.

Only committed rows can issue the recipe's scheduled proposals. Each tick
freezes eligible parents before evaluating laws. Requests compete for
capacity in name order after conflict resolution. The parent and creator
must share an owner. A request may narrow targets and replace one existing
bias, gain or jump value with a number or `$sample`. Stochastic rate edits
require a constant resulting rate. The receiver must have explicit read,
write and effect permissions. Scheduling, priorities and permissions are
immutable. Each child starts a fresh sampling period next tick and expires
at its exclusive expiry tick. Generated stochastic laws draw by version ID.

The registry retains at most 16 versions including founders, 16 requests,
16 children per parent and 16 KiB of encoded programs. Complexity costs
three units plus one per target and one per stochastic operation, capped
at 12 per law. Each run allows up to 1024 evaluations and 64 per law.
Recipes may lower these limits. Exhausted laws skip writes and creation.
Checkpoint validation replays the recorded switch inputs to reconstruct
registers, sampling state, versions, decisions and counters. Interval
verification also checks mixed events against the preceding port snapshots.
