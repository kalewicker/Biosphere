# Couple SDK engines in one environment

Use a project study to connect two to eight CPU SDK engines. A Python
coupler translates each engine's state into named signals and resource
accounts. Engines can run at different rates. They share one exchange
clock, one attempt and one checkpoint history.

Use trusted providers. Discovery, planning and execution can run code
with your account's permissions. See [extension discovery](extensions.md)
for provider selection and [single-engine composition](composition.md)
for observers and controllers.

## Run the reservoir and pumps

After the CPU build, install to a fresh prefix and choose a new project path.

```sh
prefix="$PWD/build/installed"
cmake --install build/cpu-dev --prefix "$prefix"
export PATH="$prefix/bin:$PATH"
example="$prefix/share/biosphere/sdk-templates/environment"
biosphere project discover "$example/valve.json" "$example/intake.json" --kind coupler
biosphere project plan "$example/project.json"
biosphere project submit campaigns/water "$example/project.json"
biosphere project run campaigns/water
biosphere project inspect campaigns/water water/loop
biosphere project inspect campaigns/water water/suffix
```

The [project](../sdk/templates/environment/project.json) connects a
reservoir to two instances of a pump. A pump reports demand to the
reservoir, which sends an enable signal to both pumps. The reservoir
updates every tick. The pumps move up to one unit into their tanks on
every second and third tick respectively. Their inlets can receive
water at every exchange.

At tick 1 both pumps request two units from an outlet holding three.
Each receives exactly `3/2`. The reservoir then releases two more units
from its reserve. Those units first become available at tick 2. At tick
24 the tanks contain eight and seven units. The declared inventory is
15 throughout. This is a bookkeeping fixture with abstract water units.

The second task restores tick 5, when the source and pump clocks are
5, 2 and 1. Its 19 exchanges reproduce ticks 6 through 24. Inspect
`attempts[0].report.runs[0]` for the initial port values, inventory,
integer series and exchange trace.

## Assemble a project

List the engines and couplers in the project's `extensions`. Each entry
under `plugin.environment` names an instance and provides an `engine`
query or a [nested assembly](open-systems.md#embed-an-assembly),
a `coupler` query, a positive integer `period` and optional
`params` for the coupler. Reusing an engine creates separate worlds.
The registry checks checkpoint support and matches each coupler to its
engine's state schema.

The [recipe](../sdk/templates/environment/recipe.json) sets the global
`stop` and `checkpoint_every`. Put one engine configuration per instance
in `config`. Python engines take their normal configuration object. Native
C engines take the complete rule with `steps` equal to the integer quotient
of the global horizon and the instance period.

Each entry in `links` maps a destination input to a source output, using
`instance/port` names. Every input must have exactly one source on another
instance. An output may supply several inputs. A signal is copied to each
recipient. Resource recipients compete for the same supply. An output
account may be unlinked, as with water already stored in a tank. Links
must agree on type and unit. Feedback cycles read the previous snapshot.

## Write a coupler

Use a [coupler manifest](../sdk/templates/environment/intake.json) with
`api` set to `biosphere.coupler.v1`, a unique ID, version, CPU backend,
engine state schema, module path and `ports` containing `inputs` and
`outputs`. Every port declares a type and a unit name. Resource ports
also declare a positive integer capacity. Input and output names on
one instance must be distinct.

| Type | Representation |
| --- | --- |
| `int64`, `uint64` | Signed or unsigned 64-bit integer, excluding booleans |
| `bool` | JSON boolean |
| `bits256` | Exactly 256 ASCII binary digits, such as a complete native grid |
| `resource` | Exact nonnegative canonical rational string for a stock or request, such as `"0"`, `"2"` or `"3/2"` |

Implement three functions in one Python module. The
[intake](../sdk/templates/environment/intake.py) and
[valve](../sdk/templates/environment/valve.py) examples use the standard library.

- `validate(config, params)` returns `True` for supported inputs.
- `expose(world, params)` returns all outputs and each resource input.
  Resource outputs give their stock. Resource inputs give an object with
  `stock` and `request`. Reserve enough capacity for the entire request.
  Expose each holding once. This function must be deterministic and pure.
- `apply(world, signals, deltas, params)` returns the updated world.
  Signals contain incoming non-resource values. Deltas give the exact
  signed change for each local resource port as rational text, including
  zero. Apply every debit and credit once. Keep the native grid tick
  unchanged. Store any persistent coupler state in the engine world.

## Closed exchange, validation and recovery

1. Read all ports from the same committed state. Clear competing requests
   with the [E08 proportional ledger](../engines/coupled/ledger.py).
   Incoming credits cannot fund outgoing requests in this exchange.
2. Call every coupler with a private copy and check each resulting balance
   against the settlement. Coupling runs even when a local update is idle.
3. Advance engines whose period divides the global tick. The engine
   receives its local update number. Check each instance's inventory
   separately for each unit. Internal moves between accounts are allowed.
4. Publish all worlds, clocks and ports together at checkpoint boundaries
   and at the horizon. The coordinator recomputes transfers and checks
   clocks, stocks, signals and recorded measurements before publication.

If an interval fails, no partial checkpoint is selected. A separate
`restore` study with `step` set to `"latest"` can resume from the last
verified global boundary. The original failure and observation gap remain.
The project catalog stores `measurements`, `exchanges` and exact
`transfers` for completed runs. Counts include zero-acceptance requests.
`biosphere project reindex DIR` checks sealed evidence and rebuilds
the catalog and reports without loading plugins.

The [water regression](../tests/contract/environment.py) independently
checks each exchange, storage faults in recorded evidence, invalid ports,
reordered declarations, alternate checkpoint cadence and recovery after
an engine creates stock. The [mixed SDK regression](../tests/contract/e12.py)
feeds a native grid into a Python sandpile and checks mid-cycle replay.

## Bounds

This local profile supports 1–64 global ticks, up to 16 ticks per
checkpoint interval, 16 links, 32 total ports and eight ports per
direction per instance. The combined state budget is 256 KiB including
32 KiB for metadata. Each exchange record is limited to 32 KiB.
The interval worker has a 60-second timeout. Native grid invocations
retain their 10-second timeout. Host reservation sums the engine budgets
plus 64 MiB for coordination.

Accounts are closed by default. See [open systems](open-systems.md) for
budgeted flows, conversion, shocks and nested controllers. Accounting
covers declared holdings only. Arbitrary field shapes, GPU execution
and distributed exchanges remain outside this profile.
The [original E08 study](../protocols/coupled-e08.md) retains its fixed
source, shock and processing rules.
