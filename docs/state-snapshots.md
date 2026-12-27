# Deterministic environment snapshots

An [environment](environments.md) commits its worlds, exposed ports,
logical clocks and pending events together. A snapshot also carries
active flow budgets, nested controller memory and measurements when
those features are in use. With scheduled parameter edits, the saved
state includes the effective values of all editable parameters, the
next command index and the next random draw index for each target.

The immutable recipe and provider bindings supply the rest of the
configuration. Use the same providers and implementation for replay.
A provider must keep all mutable state in its returned world or
controller memory. Hidden process state cannot be recovered.

## Change a parameter at a commit boundary

For the [open water example](open-systems.md#run-the-water-example),
add this field at the top level of a copy of the environment recipe.

```json
{
  "parameter_edits": {
    "seed": 17,
    "commands": [
      {"tick": 3, "node": "fast", "parameter": "rate", "choices": [1, 2, 3]},
      {"tick": 6, "node": "fast", "parameter": "rate", "choices": [1, 2, 3]},
      {"tick": 9, "node": "fast", "parameter": "rate", "choices": [4]},
      {"tick": 12, "node": "fast", "parameter": "rate", "choices": [1, 2, 3]}
    ]
  }
}
```

Each command targets an existing top-level coupler parameter under
`plugin.environment.<node>.params` in the project manifest. Use strictly
increasing integer ticks from 1 through the horizon, at most one edit
per tick. A command takes 1–16 distinct choices of the original type
(integer, Boolean or string), each at most 128 encoded bytes. All
choices must pass the coupler's validation. The seed is in [0, 2³¹).

The environment settles the exchange and advances due engines before
applying the edit. The resulting ports are visible at that tick and
supply the next exchange. An edit that changes resource stocks fails
the interval. The exchange's `parameter_edit` receipt records the
zero-based command index, target, old value, new value and draw index.

A single choice sets a fixed value and leaves the draw counter unchanged.
Multiple choices use the [SYS08 mutation stream](../protocols/rng-v1.md)
for the node, addressed by global tick, parameter name and the target's
next draw index. Every such command consumes one index, even when the
chosen value equals the old value. In this example the rate starts at 2.

| Tick | New rate | Draw index | Next command | Next draw |
|---:|---:|---:|---:|---:|
| 3 | 1 | 0 | 1 | 1 |
| 6 | 1 | 1 | 2 | 2 |
| 9 | 4 | — | 3 | 2 |
| 12 | 2 | 2 | 4 | 3 |

## Restore and compare

The existing `restore` task selects a committed tick or `latest`.
The worker loads the saved queue and installs every edited parameter
before checking the exposed ports. It checks the schedule digest,
cursor, values and counters against the locked command prefix. This
check has no effects on the simulated worlds. Execution starts with
the next pending event. The coordinator checks the exchange and edit
records again when reopening existing segments.

In the example, the tick 5 checkpoint contains the rate 1, draw index 1,
controller memory 2, rain expenditure 4 and all five events due at tick 6.
A restore must continue from that exact state. A second restore at tick
10 must retain the fixed rate 4 and draw index 2.

Run the [installed acceptance test](../tests/contract/state_snapshots.py)
after building the CPU preset.

```sh
ctest --preset cpu-dev -R '^state_snapshots$' -V
```

The test compares a single 16-tick interval with segmented execution,
a continuation at tick 5, a chained continuation at tick 10 and a
fresh worker given the tick 5 state and locked configuration. It checks
every suffix exchange, measurement series and final state. The expected
final state SHA-256 is
`f8eacf029b782889ec7504024763943cb4758f45e57ecc7f822294a37f177b1f`.

For a project run, inspect `attempts[0].report.checkpoints` using
`biosphere project inspect`. Compare `sha256` for the same boundary.
The separate `manifest_sha256` binds the checkpoint envelope, which
includes run and attempt identity and can differ across continuations.

SYS09 covers committed CPU environment boundaries. Parameter changes
are declared when planning. Interactive command injection, device
interchange and fault injection during publication have separate gates.
