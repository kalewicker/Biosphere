# Compose a checkpointed experiment

A project study can combine one Python or C SDK engine with one to eight
named observers, an optional initializer, up to eight named interventions
and an optional controller. All bindings use the existing
[extension registry](extensions.md). Use trusted code only. Discovery,
planning and execution may run provider code with your permissions.

To run an assembly alongside other engines, see [nested experiments](open-systems.md#embed-an-assembly).

## A sandpile with feedback

From the checkout after a CPU build, install into a fresh prefix and use a
fresh project directory.

```sh
prefix="$PWD/build/installed"
cmake --install build/cpu-dev --prefix "$prefix"
export PATH="$prefix/bin:$PATH"
examples="$prefix/share/biosphere/sdk-templates"
biosphere project discover "$examples/composition/regulate.json" --kind controller
biosphere project plan "$examples/composition/project.json"
biosphere project submit campaigns/feedback "$examples/composition/project.json"
biosphere project run campaigns/feedback
biosphere project inspect campaigns/feedback control/suffix
```

The [example project](../sdk/templates/composition/project.json) uses the
existing sandpile engine. An initializer splits 32 grains across two sites.
Two bindings of one observer count grains and unstable sites. A scheduled
pulse adds three grains at the left edge before ticks 6 and 12. When fewer
than 43 grains remain, the controller requests a four-grain deposit at the
center, subject to a five-tick cooldown.

The independent [regression](../tests/contract/composition.py) expects
deposits at ticks 1, 6, 11, 16 and 21. At tick 12 the pile holds 42 grains.
Remembering the deposit at tick 11 prevents an early deposit at tick 13.
The restored run contains 13 observations per metric and 12 decisions.
Inspect `attempts[0].report.runs[0].series` and `decisions` in the CLI output.

## Binding components

Use `plugin.observers` as an object mapping metric names to provider queries.
Each binding can include a `params` object of up to 4096 encoded bytes for a
Python role. The engine uses its original recipe. A Python engine takes its
cadence from that recipe. A native engine requires `plugin.checkpoint_every`
as in the [native example](../sdk/templates/native-project.json). Replace
the singular `observer` in that example with an `observers` map to use this
mode. The original single-observer format remains supported.

The optional `initializer` and `controller` each take a query. Bind actions
by name in `interventions`. Schedule up to 256 entries in `schedule`, each
with an integer `tick` from 1 through the horizon and an `action` name.
All providers must match the engine state schema. Queries must resolve
uniquely. Provider identities, code digests, parameters, schedule order,
recipe and checkpoint cadence contribute to experiment identity.

A [role manifest](../sdk/templates/composition/statistics.json) declares
`biosphere.role.v1`, CPU placement, a role, version, ID, operation, state
schema and module path. Observers also declare `measurement_type`. Implement
a single Python module of at most 1 MiB. Every role supplies
`validate(config, params)` returning exactly `True` for supported inputs,
plus the function below. The engine configuration is the Python recipe's
`config` or the complete native rule.

| Role | Function | Return value |
| --- | --- | --- |
| [Initializer](../sdk/templates/composition/split.py) | `initial(config, params)` | Complete tick-zero world |
| [Observer](../sdk/templates/composition/statistics.py) | `observe(world, params)` | One `int64` or `uint64` value, excluding booleans |
| [Intervention](../sdk/templates/composition/deposit.py) | `apply(world, tick, params)` | Edited world immediately before the named update |
| [Controller](../sdk/templates/composition/regulate.py) | `decide(measurements, tick, memory, params)` | Object with `action` (declared name or null) and `memory` (up to 4096 encoded JSON bytes) |

Worlds, memory and parameters must round-trip through finite JSON.
The engine defines the meaning of its Python state schema. Native
`torus-u8.v1` worlds contain a `tick` and 256 row-major binary characters
in `bits`. An intervention before tick N must preserve tick N−1. The C
host validates the edited snapshot on restore. C observers take no
parameters and require a native engine. The new initializer, intervention
and controller functions run in Python for either engine type.

## Execution and evidence

1. Initialize once or load the world and controller memory from a verified
   checkpoint. New controller memory starts at null. Measure the initial
   state. On restore every boundary measurement must match.
2. For each update N, the controller reads the measurements from N−1
   and returns its next memory and optional action.
3. Apply scheduled interventions for N in list order, then apply the
   controller action. Repeating an action applies it twice.
4. Advance the engine once and observe the resulting world. Each observer
   receives a private copy. Record the scheduled names, controller choice
   and memory digest for this update.
5. Commit the complete interval, including world and controller memory,
   at the checkpoint cadence and final tick. Restores reobserve the boundary
   and begin decisions at the following tick.

The project catalog stores completed series in `measurements`, decisions
in `decisions` and native grids in `state_views`. Failed attempts have a
gap and no selected series. Use a separate `restore` task with step
`"latest"` to recover from a committed interval. Offline reindex verifies
retained evidence without executing the providers.

The current profile runs locally on CPU. It reserves 64 MiB beyond the
engine estimate and runs each interval in a fresh process. Python engines
use their declared segment timeout. Native compositions have a 30-second
interval limit and use a fresh C host for each tick, with a 10-second
limit per invocation. This favors small reproducibility tests. Keep all
persistent information in the world or controller memory. Hidden globals,
stateful observers, GPU plugins and distributed component execution are
outside this contract.
