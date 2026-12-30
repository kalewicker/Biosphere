# Hybrid resource campaign (LIB03)

Use the [single project recipe](../examples/resource-panel.json) to compare
five versions of a coupled world across six initial fields. A field,
token processor, threshold regulator and particle boundaries advance on
periods of one, two, three and four ticks. The controller observes the
last committed state. Its new command takes effect at the next exchange.

```sh
prefix="$PWD/build/installed"
cmake --install build/cpu-dev --prefix "$prefix"
bin="$prefix/bin/biosphere"
recipe="$prefix/share/biosphere/examples/resource-panel.json"
"$bin" project plan "$recipe"
"$bin" project submit campaigns/resources "$recipe"
"$bin" project run campaigns/resources
"$bin" project inspect campaigns/resources resources/repair
```

Use a fresh campaign directory. To reproduce an interrupted publication,
run `biosphere project resume campaigns/resources`. The worker regenerates
the deterministic trajectories and checks existing files before filling
gaps. A conflicting file fails verification.

## Design

The recipe uses one `resource_panel` task. Choose six distinct horizontal
offsets from 0 through 8, a committed intervention boundary from 1 through
23, and a positive loss fraction up to one with denominator at most 1,024.
Planning normalizes equivalent fractions and offset orders. The default
design shifts the same gradient across two fixed particle centers. Treat
the offsets as matched initial conditions, not independent random samples.

| Model | Change from the reference |
| --- | --- |
| reference | Use feedback, transport and development |
| constant | Hold each command at 1/8 |
| shuffled | Swap the two actions at each regulator update |
| frozen | Keep the starting radii |
| no_transport | Submit no transfer requests |

Each model runs through tick 24 without the fixed E08 shock. The original
E08 study keeps its scheduled shock. Each of the 30 models supplies two
children from the exact same committed state. The sham replays the
unmodified suffix. Damage removes the declared fraction of each field cell
and resets particle radii to one. It leaves stores and processed tokens
intact. An empty background per offset adds six controls, for 96 catalog
rows. The empty backgrounds have no children.

## Reading the result

The selected attempt's `result/report.json` indexes one JSON file per
trajectory. Each file contains states and transfer ledgers. Children
identify their parent's boundary and state digest. Use the trial ID
to join the report to the project catalog.

* Function is the number of units processed per exchange. A child's
  `processed_difference` subtracts its parent's matched suffix total.
* Shape difference counts particle and site pairs present on only one
  boundary. Models use the matched reference and children use their
  own intact parent. Recovery requires an initial displacement followed
  by equality through the final tick. A null recovery time with
  `shape_displaced` false means there was no initial shape change.
* Inventory includes the field and agent stores. Opening inventory plus
  source minus damage loss and processing must equal closing inventory.
  The [worker](../engines/coupled/panel.py) checks each source debit,
  receiver credit and full field update. An accounting error fails the
  task. Verification reruns in reversed request order.

In the bundled example the damaged reference shapes match their shams
again after four ticks. Processing still falls short by three to five
units. The scheduled development rule can restore a radius directly.
These observations alone do not establish adaptive repair.

Run the [installed test](../tests/contract/resource_panel.py) with
`ctest --preset cpu-dev -R '^resource_panel$' --output-on-failure`.
