# Branch a coupled experiment

A project `fork` can ask how one intervention changes a complete
[environment](environments.md) from a particular checkpoint. Choose the
edit and outcomes before submitting. Each arm starts with the same worlds,
controller memories, clocks and [flow budgets](open-systems.md). The
scheduler runs the three arms sequentially in one slot and reserves
storage for all three.

## Run the installed examples

Use a fresh installation prefix and project path after building the CPU
preset. Only use trusted providers. They execute with your permissions.

```sh
prefix="$PWD/build/branch-install"
cmake --install build/cpu-dev --prefix "$prefix"
export PATH="$prefix/bin:$PATH"
example="$prefix/share/biosphere/sdk-templates/open-water"
biosphere project plan "$example/branches.json"
biosphere project submit campaigns/branches "$example/branches.json"
biosphere project run campaigns/branches
biosphere project inspect campaigns/branches branches/valve
biosphere project inspect campaigns/branches branches/rain
```

The [project](../sdk/templates/open-water/branches.json) runs a reservoir
and two pumps for 16 exchanges. Both forks start at tick 5. The
[valve fork](../sdk/templates/open-water/valve-fork.json) toggles the
reservoir valve at tick 6. The [rain fork](../sdk/templates/open-water/rain-fork.json)
reduces the tick-7 inflow from two units to one.

| Edit | Outcome | First difference | Control and sham at tick 16 | Treatment at tick 16 |
| --- | --- | --- | --- | --- |
| Valve | Fast pump tank | 10 | 13/2 | 9/2 |
| Valve | Slow pump tank | 15 | 5 | 9/2 |
| Valve | Reserve | 7 | 47/4 | 47/4 |
| Rain | Reserve | 7 | 47/4 | 43/4 |
| Rain | Fast pump tank | None | 13/2 | 13/2 |
| Rain | Slow pump tank | None | 5 | 5 |

The valve changes the reserve temporarily. Comparing only the final
reserve would miss this response. These differences describe this
deterministic model at one checkpoint. The arms share a history and
cannot be counted as independent replicates.

## Write a plan

Add a task such as `{"id":"valve","kind":"fork","source":"loop","plan":"valve-fork.json"}`.
The source must be a completed environment study when dispatched. It
can be in the same submission or an earlier batch. The plan is frozen
at submission and contributes to the identities of all three runs.

```json
{
  "step": 5,
  "tick": 6,
  "edit": {"node": "source", "action": "toggle"},
  "outcomes": ["fast/tank", "slow/tank", "source/reserve", "source/@observer/level"]
}
```

- `step` is a recorded global checkpoint before the horizon, including
  zero. The intervention `tick` must be later and within the horizon.
  To repeat the edit, replace `tick` with `ticks`, an increasing list
  of 1–16 global ticks satisfying the same conditions.
- A node edit calls a declared nested intervention on a local update.
  The runtime couples the nodes, runs the ordinary scheduled and
  controller actions, then evaluates the extra action on a copy before
  advancing that engine. The action receives the local update number.
  It must preserve holdings by unit. Other engines see changed outputs
  at the next exchange.
- Alternatively, use an edit such as `{"flow":"rain","amount":"1"}` at a
  scheduled source, sink or conversion tick. This replaces one positive
  amount for that exchange only. Conversion uses the existing ratio.
  The target gate must be open. The original limits and all prior
  expenditure still apply.
- Choose 1–16 distinct integer series or resource ports as `outcomes`.
  Resource input outcomes use stock. Exact quantities are rational strings.

## Read the evidence

Inspect `attempts[0].report`. The `restore` entry identifies the common
source checkpoint. The control must reproduce the parent's full remaining
exchange trace and measurements. The sham evaluates the edit and discards
it. Its trace must match control after removing the edit receipt. Treatment
must match before the edit. Receipts in `runs[].exchanges[].probe`
must agree on the candidate world digest or replacement amount whenever
sham and treatment enter an edit with identical state.

For each outcome, `contrasts` records final values, the first global tick
with a difference (null if none), and exact `treatment_minus_control`
values starting at the checkpoint itself. The project catalog stores
these in the `contrasts` table alongside per-run measurements and exchanges.

A failed arm leaves a gap and the other arms retain their evidence.
A matching failure records `matching_error` even if all three runs finished.
In either case the task fails and `contrasts` stays null. The runtime
allows one attempt and can recover interrupted execution from arm
checkpoints. Fork outputs are terminal. This local CPU profile supports
one edit definition per fork. Use [replication](replication.md) to
compare a schedule across multiple founder configurations.

The [water test](../tests/contract/environment_fork.py) checks exact
outcomes, invalid edits, failed gates, exhausted budgets, mismatched
candidates and offline reindexing. The [native SDK test](../tests/contract/e12.py)
clears a C grid at tick 16 and checks the connected Python sandpile's
response at tick 17.
