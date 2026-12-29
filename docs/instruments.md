# Native observations and work accounting

Use the command below on a standalone native campaign or a project
attempt's result directory. The first read works while a worker is running.
The second requires sealed attempts and the indexed Parquet segments.

```sh
biosphere run examples/gray-scott.yaml campaigns/metered-field
biosphere observe campaigns/metered-field
biosphere observe campaigns/metered-field --replay
```

The [Python client](python-client.md) exposes the same two reads.

```python
from biosphere import Client

client = Client()
campaign = "campaigns/metered-field"
online = client.observe(campaign)
offline = client.observe(campaign, replay=True)
assert online == offline
attempt = online["attempts"][0]
print(attempt["series"][1]["samples"][-1])
print(attempt["activity"], attempt["resources"])
```

## MET01 · Observation records

The native reader reconstructs the attempt roster from the locked study
and journal without dispatching a worker or writing a report. It uses the
latest verified checkpoint prefix per attempt and checks terminal evidence.
Replay reads the [indexed segments](evidence.md) and requires one matching
row for every attempt, series and step. A missing segment, extra row,
incorrect selection, inherited flag, value or missing reason fails the
comparison. Both paths require the campaign evidence. For a detached
catalog and segments alone use `biosphere query`.

The `biosphere.observations.v1` envelope carries campaign and study identity,
profile, backend and planned horizon. Each started attempt has its own run
ID, attempt ID, ordinal, seed, state, reason, worker binary digest, checkpoint
digest when available, selection and branch or restoration context.
Unstarted jobs have no observations. Check the campaign report for the
full planned denominator.

| Observer | Clock | Units | Subject |
|---|---|---|---|
| `live_cells` | tick | cells | Exact Life population count |
| `center_u`, `center_v` | step | dimensionless | Raw Gray–Scott FP32 center channels |
| `live_edges` | batch | edges | Ordered hypergraph population count |

The definition applies to every sample in its series. Ordinals start at
zero. The initial state occupies the first window. Each scheduled state
at logical time t occupies [t, t+1), including the final state. All
observers are exact, use unit stride and have no imputation. Expected
exposure is one. The observed exposure and inclusion fraction are one
for a valid reading, including zero, and zero for a missing reading.
Missing rows have a null value and actual time, plus a reason.

An open attempt ends at its last verified generation. These samples are
provisional until terminal reconciliation. A failed attempt has missing
scientific values even when it left a usable protective checkpoint. A
capacity stop retains the observed prefix, marks the remaining windows
missing and sets right censoring separately. Restores inherit only the
strict parent prefix. The child owns the boundary observation. Forks
start their own series at the intervention. External batch endpoints and
plugin-specific estimators are outside this native series contract.

## MET02 · Interpreting cost

Worker counters and timings are copied from `output/writer.json` into the
attempt outcome. They stay separate from deterministic model evidence.
The reader checks both copies, compares execution counters with the
committed trace and checks graph decisions against the saved pair lists.
A protective stop can expose work through its verified checkpoint even
though its scientific series is missing. An absent meter on older or
interrupted work yields a missing cost status.

- A Life or field update is one site evaluated for one transition.
  Unchanged sites still count. The initial state and inherited steps
  contribute no transitions. Gray–Scott updates a pair of channels at
  each site. Field `dt` is the model integration step.
- A graph update is a rewrite candidate. Rejections count toward attempted
  work. Accepted rewrites each produce two edge writes. A preflight
  capacity stop adds an attempted batch without invoking the rewrite
  kernel. Batch counts and candidate counts have separate denominators.
- Rates use worker wall time from backend initialization through the
  final writer drain. Missing or zero elapsed time yields null rates.
  The host observer timer covers sample capture. A fused device reduction
  stays within its kernel timing. Writer wait measures blocked enqueue
  and drain time. These durations can overlap other activity.
- Host peak RSS is the process high-water mark in bytes at receipt time.
  The writer peak is queued and in-flight payload bytes. Metal reports
  peak requested model buffer bytes, explicit buffer copies and the sum
  of completed GPU command intervals. Shared-memory access, driver
  overhead and physical bus traffic are outside those byte counters.
  Life also dispatches an initial count. Device time is null when a
  timestamp is unavailable. CPU-only work has no device commands.
  CUDA and HIP cost telemetry remains unsupported. No energy measurement
  or conversion from model units to joules is implied.

[Contract tests](../tests/contract/instruments.py) compare a live prefix
against sealed replay, check independent fixture values, change snapshot
cadence, restore a field, fork Life, verify rejected candidates, force a
storage stop and corrupt a segment and a work receipt. Run the CPU test
with `ctest --preset cpu-dev -R instruments_cpu --output-on-failure`.
The Metal fixture runs under the hardware label on a compatible Mac.
