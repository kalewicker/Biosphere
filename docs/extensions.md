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
