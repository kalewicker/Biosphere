# Active regulation, homeostasis and exposure memory

This diagnostic asks whether feedback reduces deviations in two agents'
resource stores, whether both agents settle inside a target band and
whether transferring memory from a previous exposure changes either
outcome. The controllers are programmed. This experiment can test a
specific mechanism but cannot demonstrate that regulation evolved.

## Reproduce the experiment

With the CPU binaries on PATH, use fresh files for each export.

```sh
biosphere project regulation examples/regulation.json --preview --export build/reg-plan.json
plan=$(python3 -c 'import json; print(json.load(open("build/reg-plan.json"))["plan_sha256"])')
biosphere project regulation examples/regulation.json --expect-plan "$plan" \
    --export build/reg-results.json --html build/reg-report.html
```

Open the standalone HTML locally. Each panel plots the larger absolute
error of the two stores, so a point inside the band means **both** agents
are inside it. The vertical scales vary by panel. Tables cover all eight
policies. The JSON export includes exact rational values, commands,
memory, state digests, per-agent flows and the resource ledger. The plan
binds the configuration, E08 profile and simulator source digests.

## What is regulated?

The assay uses the [E08 CPU world](../protocols/coupled-e08.md) with a
different initial reserve and optional command replacement. The original
E08 study stays unchanged. Both agents start with five units. At nominal
intake they gain one unit per tick and process two on even ticks. Their
targets are therefore six on odd ticks and five on even ticks. The
acceptable range is half a unit either side of the current target.

The field diffuses, refills and loses half its resource at tick 12 in
every arm, including the sham. The original agent clocks, capacity,
proportional allocation and field competition still apply. Scheduled
disturbances change both stores **after** the tick's exchange and
processing. Withdrawals and injections are clipped to available stock
and capacity. If either arm receives an incomplete dose, the report
withholds its causal contrast. The trajectories remain available.

The [example](../examples/regulation.json) specifies signed half units
per agent. It withdraws two units once at tick 2, repeats that withdrawal
at ticks 2 and 14, withdraws half a unit every tick from 2 through 7, or
adds two units at tick 2. These are four separate challenges. Custom
plans allow one to eight named schedules with increasing ticks 1–24
and nonzero integer doses from −12 to 12. Priming uses ticks 1–8.
Reserve can range from 2 to 9 and hold time from 1 to 24.

## How to distinguish mechanisms

The example runs two nine-tick histories, then eight policies on each
of the four challenges and the sham, for 42 trajectories in all.

* **Feedback.** The E08 threshold controller uses field and store
  readings. The new store controller reads the previous committed error
  every third tick. It requests 1/8 per port in band and changes that
  rate by 1/32 toward the target outside the band. A set memory bit
  doubles this adjustment. A disturbance at tick 2 can affect a decision
  at tick 3 and intake at tick 4.
* **Open loop.** Each of the E08 threshold, unexposed and exposed
  policies has a replay arm. It uses that policy's entire sham command
  sequence regardless of the challenged stores. Sham trajectories must
  match exactly. A separate constant policy always requests 1/8 per port.
  The response counts compare decisions with the replay schedule in
  the direction of the sensed error. They exclude decisions too late
  to act. Actual intake can still be limited by the environment.
* **Exposure.** During conditioning, each agent latches one bit if its
  absolute sensed error reaches 1.5. The primed history receives the
  specified disturbance. The unexposed history receives none. Test arms
  restart the entire physical world and pending commands identically,
  carrying only the frozen bits. Reset clears both bits. Equal bits must
  produce identical trajectories. A clipped prime or identical memory
  prevents a prior-exposure claim. This design tests a specific memory
  transfer, independent of physical carryover.
* **Cost.** Each tick checks exact conservation after replenishment,
  processing, field loss and the signed disturbance. The report separates
  actual transfers, processing and the sum of absolute command deviations
  over the eight ports. Command excursion is a control-effort proxy.
  The model assigns no energy cost to sensing or memory.

## Interpreting the results

The cumulative error is the sum of absolute deviations over 48 agent
observations. A contrast reports raw right-minus-left error and the
same difference after subtracting each policy's own sham error.
Positive reduction favors the left policy. Extra resource use is
left minus right in the challenge itself. The two exposure bits both
set in the example, and neither sets during sham conditioning.

| Challenge | Primed open-loop error | Primed feedback error | Reset error | Primed episode outcomes |
|---|---:|---:|---:|---|
| Depletion | 101.78 | 36.07 | 44.07 | Unresolved |
| Repeated depletion | 145.78 | 53.08 | 75.00 | Unresolved, recovered |
| Sustained drain | 132.78 | 32.81 | 62.00 | Recovered |
| Surplus | 82.22 | 26.27 | 30.25 | Recovered |

Consecutive disturbances form one pressure episode. Its window closes
just before the next episode or at tick 24. Recovery requires a deviation
and a final run of at least three in-band ticks **after** pressure ends.
The report records whether the episode began in band, time outside the
band during pressure and the final stable interval. It separates continuous
maintenance, recovery, unresolved deviations and insufficient follow-up.
An episode can begin while the previous disturbance still has effects.

After one depletion the primed policy reduces raw error by about 8 units
versus reset, transfers 1.93 more units and spends 26 agent observations
outside the band versus 22. Reset settles from tick 13. The primed
trajectory leaves the band again at tick 24. The original E08 controller
also increases error versus its own open loop under surplus, and its
repeated-depletion contrast is withheld for clipping. Preserve these
results when comparing designs. The shared world and deterministic
replays provide no independent population replicates.

See the [installed tests](../tests/contract/regulation.py) for independent
balance and error calculations, reversed allocation order, command lag,
memory and sham checks, clipping and censored follow-up.
