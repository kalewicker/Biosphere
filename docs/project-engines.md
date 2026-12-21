# Add an engine to a campaign project

A project can load a trusted, single-file Python engine by manifest. The
engine supplies the dynamics, a serializable state and one integer measure.
The host schedules the work, writes checkpoints, selects completed attempts
and rebuilds reports. No registration step or Biosphere rebuild is needed.

**Planning runs plugin code.** Use only modules you trust. Each validation
or segment runs under your user account in a fresh Python interpreter with
a temporary working directory. Process isolation and timeouts do not provide
a security sandbox.

## Run the installed example

From the checkout after building the CPU preset, use a fresh project path.

```sh
prefix="$PWD/build/installed"
cmake --install build/cpu-dev --prefix "$prefix"
export PATH="$prefix/bin:$PATH"
work=$(mktemp -d)
cp -R "$prefix/share/biosphere/sdk-templates/sandpile" "$work/model"
biosphere project plan "$work/model/project.json"
biosphere project submit "$work/lab" "$work/model/project.json"
biosphere project run "$work/lab"
biosphere project inspect "$work/lab" demo/pile
biosphere project inspect "$work/lab" demo/suffix
```

The [sandpile](../sdk/templates/sandpile/engine.py) starts with 32 grains
at the center of seven sites. Every site with at least two grains sends one
to each neighbor simultaneously. Grains crossing either end disappear.
The first task records remaining grains at ticks 0 through 24. The second
starts from tick 12, so its 13 values should equal the last 13 of the first
task. Look under `attempts[0].report.runs[0].samples` in the inspection output.

## Write an engine

Copy the [project](../sdk/templates/sandpile/project.json),
[manifest](../sdk/templates/sandpile/manifest.json) and
[recipe](../sdk/templates/sandpile/recipe.json). Use a new project batch name
when changing an experiment. Set the manifest ID, version, state schema,
metric, resource bounds and module path. The project resolves `plugin`
and `recipe` relative to the project manifest. The module path is relative
to the plugin manifest.

Implement four functions in one Python file (up to 1 MiB). Use the standard
library for portability. The host fingerprints the module, normalized
manifest, recipe, interpreter version and runtime. Keep the same module at
its submitted path through execution and restores. External dependencies
and environmental inputs are outside the identity contract.

| Function | Contract |
| --- | --- |
| `validate(config)` | Return `True` for a supported configuration object. Called during planning and every segment. |
| `initial(config)` | Return the complete state at tick zero. |
| `advance(state, tick, config)` | Return the next state. The first update receives tick 1. |
| `observe(state)` | Return one signed 64-bit integer from a copy of the state. Booleans are rejected. |

Treat configuration as read-only. Encode all continuation state, including
any random generator state, as finite JSON with string object keys. The
host round-trips state through JSON at every tick. Globals and temporary
files cannot carry state between segments. Reobserving a checkpoint must
give the same integer as its last recorded observation.

The `biosphere.engine.v1` profile accepts CPU placement and the capability
list `["checkpoint", "integer_series"]`. Use one run per study, 1–256 ticks,
a checkpoint interval from 1 through the horizon, a positive `host_mib`
reservation, 1–60 seconds per validation or segment, and 1–524288 bytes
of compact, ASCII-escaped JSON state. The planner reserves checkpoint space
and the worker checks free space and the project protection threshold at
segment boundaries. Host memory is an admission estimate. Large binary
states, GPU placement, plugin forks and E06 observation adapters remain
outside this profile. Projects can also [discover C engines and observers](extensions.md) and run them alongside Python engines.

## Recover and inspect

Each checkpoint file contains the complete state, segment observations,
run, attempt, tick, predecessor digest and a digest of the body. The host
flushes and atomically renames the file before advancing. A resumed project
checks the committed chain and continues the same interrupted attempt.
A worker failure leaves a failed, unselected run with a gap and no selected
series. When checkpoints exist, a separate `restore` task with
`"step": "latest"` can continue from the last committed state. Numeric
restores require a completed source and an actual saved tick. The child
records the source digest and saves its own starting state.

`biosphere project reindex DIR` verifies retained evidence and regenerates
summaries and the catalog from sealed outcomes without loading the plugin.
Keep the journal, outcomes and checkpoint files. Evidence changes cause
verification to fail.

The [installed SDK regression](../tests/contract/plugin_project.py) checks
the sandpile against a separate implementation, interrupts the coordinator,
forces a worker exit, restores from a failed run, removes plugin sources
before reindexing and tests tamper detection. It also creates a second
engine after installation and schedules it alongside Life.
