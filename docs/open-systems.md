# Open resource accounts and nested experiments

An [SDK environment](environments.md) can admit or remove resources on a
schedule, convert between units and respond to a controller. You can add
flows to plain engines, embed [assemblies](composition.md) in a closed
environment or combine the two. Omit `flows` for closed accounts.

## Run the water example

After building the CPU preset, choose a fresh installation prefix and
project directory. Use trusted providers only. Planning and running a
project can execute their code with your permissions.

```sh
prefix="$PWD/build/open-install"
cmake --install build/cpu-dev --prefix "$prefix"
export PATH="$prefix/bin:$PATH"
example="$prefix/share/biosphere/sdk-templates/open-water"
biosphere project plan "$example/project.json"
biosphere project submit campaigns/plant "$example/project.json"
biosphere project run campaigns/plant
biosphere project inspect campaigns/plant plant/loop
biosphere project inspect campaigns/plant plant/suffix
```

The [project](../sdk/templates/open-water/project.json) reuses two pumps
and a reservoir from the adjacent `environment` template. Keep both
directories together. The reservoir controller operates every second
exchange. Its valve gates rain and signals both pumps. In the
[recipe](../sdk/templates/open-water/recipe.json), rain is scheduled
eight times. The valve blocks it at ticks 3, 9 and 15.

At tick 5 the reserve opens with 25 units. A spill removes `25/4`
even though rain adds two units in that same exchange. Across 16 ticks
the water balance is `31 + 10 - 2 - 25/4 - 8 = 99/4`. Filtering eight
water units produces six filtered units. Both residuals are zero.
These are abstract accounts. The conversion ratio is a model assumption.

Use [environment forks](environment-forks.md) to test the valve and rain supply separately from the same tick-5 checkpoint.

## Declare flows

The recipe accepts up to 16 named entries in `flows`. Each needs a
`kind`, a nonempty strictly increasing array of global `ticks` from 1
through `stop`, and a cumulative `budget`. Use positive reduced rational
strings such as `"2"` or `"3/4"` for quantities. Endpoints are resource
ports named `instance/port`. An optional `gate` names a Boolean output.
A false gate records a skipped posting with zero debit and credit.

| Kind | Additional fields | Budget charge when enabled |
| --- | --- | --- |
| `source` | `to`, `amount` | Amount added |
| `sink` | `from`, `amount` | Amount removed |
| `shock` | `from`, `fraction` | Opening stock times fraction, at most the entire stock |
| `convert` | `from`, `to`, `amount`, `ratio` | Input amount consumed. Output receives amount times ratio in a different unit |

All gates and shocks read the previous committed snapshot. Internal
requests clear proportionally first. Boundary debits must fit the stock
remaining after outgoing transfers. No credit can fund another debit
in the same exchange. Each coupler applies the combined deltas once.
Exceeding a budget, overdrawing stock or exceeding final capacity fails
the interval. The last published checkpoint remains available.

## Embed an assembly

Replace an instance's `engine` query with an `assembly` object containing
`engine`, `observers` and optional `initializer`, `interventions`,
`schedule` and `controller` as in the single-engine guide. Keep `period`,
`coupler` and any coupler `params` on the instance. The enclosing recipe
owns configuration and checkpoint cadence. Local schedules use update
numbers through `floor(stop / period)`. For example, a period-two node
applies a tick-9 edit at global tick 18.

After coupling, a due controller reads fresh measurements. Scheduled
edits run before its selected action, then the engine advances. Each
edit and engine update must preserve that instance's totals by unit.
Changes to outgoing signals first affect the next exchange. Idle nodes
still accept coupling and refresh measurements while controller memory
and the local clock stay fixed.

## Audit a restore

Inspect `attempts[0].report.runs[0]`. For each unit, `inventory.start`
plus `balance` credits less debits must equal `inventory.end`. A restore
at tick 5 reports only ticks 6–16 in its balance. Each flow's
`budgets` entry gives the cumulative start and end usage and the original
limit. Restoring carries forward the four units of rain already admitted.

Joint checkpoints include worlds, clocks, controller memory, measurements
and cumulative usage. Exchange records include flow postings and nested
decisions with inputs, scheduled edits, selected action and memory digest.
The project catalog indexes completed runs in `boundary_flows` and
`nested_decisions`. Reindexing uses sealed evidence offline.
The [regression](../tests/contract/open_environment.py) also checks that
an exhausted budget fails again after recovery.

This profile embeds one level of single-engine assemblies on local CPUs.
Each assembly reserves another 64 MiB of host memory and 8 KiB of state
headroom within the [environment limits](environments.md#bounds).
Accounting covers holdings exposed by trusted providers. Hidden state,
recursive environments, distributed exchanges and device execution
remain outside this profile.
