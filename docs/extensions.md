# Discover extensions and run native SDK studies

Projects can select C and Python engines and observers, Python initializers,
interventions, controllers and [couplers](environments.md) from a
project-local list. The host loads only explicitly named providers.
**Use trusted code.** Native discovery loads shared libraries and calls
their ABI entry points. Planning can execute provider code. The child
process has your account's permissions.

## Run a native project

Follow [Install and develop outside the checkout](sdk.md#install-and-develop-outside-the-checkout)
to build the torus engine and perimeter observer. In the same shell and
directory, with the installed CLI on PATH, run the following.

```sh
biosphere project discover torus/build perimeter/build "$prefix/share/biosphere/sdk-templates/sandpile"
biosphere project discover torus/build perimeter/build --kind engine --capability checkpoint
cp "$prefix/share/biosphere/sdk-templates/native-project.json" .
biosphere project plan native-project.json
biosphere project submit lab native-project.json
biosphere project run lab
biosphere project inspect lab native/grid
biosphere project inspect lab native/suffix
```

The [example](../sdk/templates/native-project.json) uses the scaffold's
`torus/rule.json`, a 16-step outer-totalistic rule. It records 17 views
and perimeter values, including tick zero. The second study restores
tick 8 and returns nine values through tick 16. Inspect
`attempts[0].report.runs[0].views` and `samples` to compare the suffix.
The observer measures live/dead interfaces along orthogonal edges.

## Provider selection

Add an optional top-level `extensions` array of up to 64 directories
or manifest paths to the [project manifest](project.md). Relative paths
start at the project manifest. Each directory supplies `manifest.json`
and a native `plugin.so`, [Python engine](project-engines.md) or [role module](composition.md).
No recursive search or global installation is involved.

Discovery sorts by ID and rejects duplicate IDs. Use `--kind` with `engine`, `observer`,
`initializer`, `intervention`, `controller` or `coupler` and repeat `--capability` to require every named capability.
Native discovery verifies the descriptor against the manifest. Python
discovery checks the declaration and hashes the module. Python validation
runs during planning. Use `biosphere sdk describe DIR` for a single native
descriptor and binary digest, or `biosphere sdk check DIR` for behavioral tests.

A study's `plugin` may specify a query per role. For example, the installed
project uses the following selection.

```json
{
  "engine": {
    "operation": "outer-totalistic.v1",
    "state_schema": "torus-u8.v1",
    "capabilities": ["checkpoint", "state_view"]
  },
  "observer": {"operation": "perimeter.v1", "measurement_type": "uint64"},
  "checkpoint_every": 4
}
```

Each query must match exactly one provider. Add `id` to resolve ambiguity.
The fields `api`, `version`, `backend`, `operation`, `state_schema`,
`measurement_type` and `id` match exactly. The `capabilities` list is
a required subset. There is no automatic fallback by registration order.

| Role | API | Required capabilities | Data |
| --- | --- | --- | --- |
| C engine | `biosphere.c.v1` | `checkpoint`, `state_view`, `checked_read` (1.2) | ABI 1.1 save and restore, 16 × 16 periodic binary grid |
| C observer | `biosphere.c.v1` | `integer_series` | ABI 1.0 prefix accepted, unsigned 64-bit measurement |
| Python engine | `biosphere.engine.v1` | `checkpoint`, `integer_series` | JSON state and signed 64-bit measurement |

For Python, use an engine-only query such as
`"plugin": {"engine": {"id": "example.sandpile"}}` with the Python recipe.
The direct Python manifest path remains supported. The singular `observer` format
requires one C observer, matching CPU placement and state schema, and a
checkpoint interval from one through the rule's step count (at most 24).
The default host reservation is 64 MiB. Each native subprocess has a
10-second timeout. Use [composition](composition.md) for multiple named observers,
initialization, interventions and feedback control. GPU plugins and other
C state schemas remain outside this profile.

## Evidence and recovery

The study identity includes the rule, checkpoint schedule, both provider
manifests and binary digests. Keep the matching build, manifests and libraries
available while running or restoring. Each segment starts a fresh native host.
The engine restores the snapshot through its ABI. The host compares the
leased view to the saved grid, rechecks the boundary measurement and checks
the new snapshot against the final leased view before publication. Only
the tick and row-major cell values are serialized. The observer receives
a temporary copy of the leased grid.

Use `biosphere project resume lab` after a coordinator interruption.
A failed segment leaves the run unselected. A separate restore task using
`"step": "latest"` can consume the last committed state of a failed run.
After execution, `biosphere project reindex lab` verifies retained evidence
and reconstructs reports without either library.

Project catalogs expose plugin `measurements` by attempt, run and tick,
with a metric name, type and decimal text value. This preserves unsigned
values above SQLite's signed integer limit. Native `state_views` contain
the schema and 256 row-major bits for each tick. Failed runs contribute
a gap and no measurement or view rows.

The [installed SDK test](../tests/contract/e12.py) compares the grids and
observer values with an independent Python calculation. It exercises an
ambiguous observer, a missing checkpoint capability, changed code, an
update failure, inconsistent saved cells, the maximum unsigned value and
offline reconstruction after library removal.

## Learning plugins

From the installed `share/biosphere/sdk-templates` directory, run the
delay-line reservoir with a fresh project directory.

```sh
biosphere project discover reservoir --kind learner
biosphere project plan learning-project.json
biosphere project submit /tmp/biosphere-echo learning-project.json
biosphere project run /tmp/biosphere-echo
biosphere project inspect /tmp/biosphere-echo adaptive/echo
```

The [manifest](../sdk/templates/reservoir/manifest.json) declares a
`biosphere.learner.v1` module and both reset policies. Discovery reads
metadata and hashes the module. Planning rejects requests for gradients
or optimizer state. Submission captures the UTF-8 module and protocol.
Treat project data as containing that source and use only trusted plugins.
Fresh Python processes isolate interpreter state but have your file permissions.

Implement three functions as in [model.py](../sdk/templates/reservoir/model.py).

* `initial(config)` returns JSON channels for encoding, development,
  learned parameters and transient state. Each full state fits in 16 KiB
  of canonical JSON.
* `step(state, signal, feedback)` returns the next state and a signed
  binary prediction. Signals and training targets are −1 or +1.
  Predict before updating. A frozen probe supplies `None` for feedback.
* `reset(state, policy)` clears activations on an episode boundary and
  retains learning. A founder rebuilds from the same encoding and clears
  learning. The host compares every channel with the expected value.

This CPU conformance study uses one trajectory, 2–32 training pairs and
1–32 identical probe inputs per reset. Choose training that changes both
learned and transient state by the end. The host checks the frozen core
after each step, repeats the suffix from a serialized midpoint, and checks
that probes preserve learning. The example learns a one-step delay with
readout `[0, 2]`. The founder returns to `[0, 0]`. Project verification
replays the complete report. This fixture tests interoperability only.
Additional solver qualification remains separate under EXT06.

## Event-only engines

The [chimes example](../sdk/templates/events/engine.py) tests whether an
external substrate can work without a spatial layout, entity inspector or
dense scalar measurement. In a new directory outside the checkout, use
an installed CLI to create a private copy and run it.

```sh
biosphere sdk new events bells
biosphere project discover bells --kind engine --capability dated_events
biosphere project plan bells/project.json
biosphere project submit experiment bells/project.json
biosphere project run experiment
biosphere project inspect experiment chimes/bells
```

Open the project in Studio and select **Project actions → Experiment
queue**. Select the completed bells task to see ten dated events. The
suffix starts at tick six and contains seven, including both chimes at
the boundary. The silent control covers all 13 instants with no events.
Changing the first recipe path to `invalid.json` should fail at planning
because a zero period cannot advance.

A trusted `biosphere.events.v1` module implements the same `validate`,
`initial` and `advance` functions as a CPU Python engine. Its
`observe(state)` returns an ordered list of zero to four records per
tick. Each has a `kind` identifier and signed 64-bit integer `value`.
The host limits each list to 512 canonical JSON bytes and assigns
`tick` and zero-based `ordinal`. The module cannot supply its own clock
or overwrite another record at the same time. Checkpoint boundaries
are reobserved and checked before joining intervals. A failed interval
leaves the prior checkpoint intact and the attempted run unselected.

The plan exposes the event ceiling and projected storage, including the
repeated checkpoint samples and published reports. Reindexing rebuilds
the `dated_events` table keyed by attempt, run, tick and ordinal.
The [installed test](../tests/contract/event_provider.py) checks queue
holds, resume, rollback, offline history and tamper detection. These
engines support campaign controls and checkpoint restoration. They do
not advertise a live worker mailbox or a composable state view.

## Portable research templates

Use `biosphere project template` to transfer a single CPU discovery task.
The four [research examples](../examples/research) and custom designs
using the same schema are supported. The optional companion is a
separate Python SDK engine or dated-event study. It has its own project
and cannot change the base experiment's task list or budget.

On the sending installation, set `prefix` to the installation root and
put its `bin` directory on PATH. The example includes the event study.
Omit `--optional` to send just the research template.

```sh
share="$prefix/share/biosphere"
biosphere project template pack "$share/examples/research/explore.json" exchange \
  --optional "$share/sdk-templates/events"
```

Copy the entire `exchange` directory to the receiving machine. Set
`prefix` and PATH for that installation. Use fresh output directories.

```sh
biosphere project template inspect exchange
biosphere project template unpack exchange received \
  --provider "$prefix/share/biosphere/sdk-templates/events"
biosphere project plan received/project.json
```

`lock.json` lists the byte lengths and SHA-256 digests of the canonical
manifest, protocol, settings and any optional recipe. For bounded custom
designs the receiver also regenerates and checks initial grids and rule
proposals. The full E07 example uses its fixed protocol and settings.
Extra entries, symlinks, incompatible formats and mismatched assets
prevent unpacking. A lock checks consistency. Establish the sender's
identity separately before relying on the supplied design.

The exchange contains no provider code. Packing, inspecting and unpacking
do not invoke a plugin. Without an explicit local provider the optional
action reports `missing`. A provider with a changed version, capabilities,
schema or module digest reports `incompatible` with a reason. In both
cases the base project remains available. Only a match generates
`received/optional-project.json`, bound to that local provider path.
Unpack the original exchange again after moving the provider.

Review the recipe and trust the local provider before planning or
submitting the optional project. Planning rechecks the descriptor,
module digest and recipe before invoking provider validation. Neither
project starts automatically. Submit the desired manifest through
Studio's **Import manifest** or the regular CLI workflow.

```sh
biosphere project submit lab received/project.json
biosphere project run lab
```
