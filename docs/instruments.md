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

## Predictive information and compression

MET04 measures a single regularly sampled projection. Try the installed
[alternating example](../examples/alternating.json) or the native field
campaign from the start of this page.

```sh
biosphere project information examples/alternating.json --past 1 --future 1 --gap 0 --circular
biosphere project information campaigns/metered-field --observer center_v \
  --training 6 --bins 3 --past 2 --gap 1 --future 1 --seed 7 --replay
```

For multiple attempts, supply `--attempt` with the attempt ID from
`biosphere observe`. Omit `--replay` to read the latest verified prefix.
Each request recomputes the statistics from that prefix, including
inherited samples after a restore. The source records the attempt,
origin, inheritance count, branch, censoring and missing reasons.
An unfinished prefix can change as further observations arrive.

For standalone traces supply the example's JSON fields, with one value
per clock slot starting at zero. Use null for a missing reading. Choose
stable symbols for the projection before measuring. For example, encode
a structural class consistently across births instead of using instance IDs.
The Python calculation also accepts a list directly.

```python
from science.measurements.information import analyze

report = analyze([0, 0, 1, 1], past=1, future=1, gap=0, circular=True)
assert report["observed_pairs"]["information"] == 0
```

### Reading the report

- The default projection accepts unsigned 32-bit integers. For numeric
  signals fit quantile edges on a complete training prefix with
  `--training N --bins B`. Edge i is the observation at one-based rank
  ceil(iN/B) in the sorted prefix, for i from 1 to B−1. Equal edges
  collapse. Equality goes to the lower bin. Only the remaining samples
  enter the estimates. Reported ordinals are relative to that remainder.
- Each candidate start supplies a past word, a gap in slots and a future
  word. Any missing slot in the span excludes that start. Circular mode
  permits wrapping once when the full span fits. Use it only when the
  endpoint adjacency is meaningful. The report retains all symbol counts,
  observed and expected pair counts and the joint counts for each comparison.
- Entropy uses observed symbols. Predictive information uses both marginal
  entropies and the joint entropy from the same matched pairs. Values are
  empirical estimates in nats with no bias correction or roundoff clamping.
  A constant trace gives zero entropy. Circular alternating bits give
  ln 2 for both entropy and lag-one information. The four balanced pairs
  in the Python example give ln 2 entropy and zero lag-one information.
- The shuffled control permutes whole future words by ascending SHA-256
  of the UTF-8 string `future/seed/index` with decimal numbers and zero-based
  indices. The shift control rotates futures left by half the length
  rounded down within each contiguous run of matched starts. Each
  `shift_runs` entry gives start, exclusive end and shift. A short or
  periodic run can remain unchanged. These single controls give context
  for finite-sample effects and dependence. They provide no significance test.
- Compression compares the scoring sequence, a site permutation using
  the `sites` domain, and two concatenated copies of the scoring sequence.
  Each variant uses one level-9 zlib stream over unpadded little-endian
  four-byte symbols. Bytes per site include the two-byte header and
  four-byte trailer and use the actual variant length. Short streams
  are sensitive to framing. Missing data invalidates compression.
  Compare only under the same projection, encoding and compressor version.
  This proxy alone cannot establish constructive complexity.

Limits are 65,536 input slots, 1–64 slots per word, 0–65,536 gap slots,
2–256 requested bins and at most 1,048,576 word symbols across candidate
pairs. The [installed contract](../tests/contract/information.py) checks
frequency ratios independently, reproduces the compressed lengths from
raw DEFLATE, and compares native observations, restore and segment replay.

## Dynamics

MET05 measures a finite window of a completed CPU Life campaign. Start
at a retained checkpoint and optionally choose an inclusive final tick
with `--through`. The CLI verifies a dense replay against recorded outputs
before analyzing every update. A snapshot alone cannot establish what
happened between samples.

```sh
biosphere run examples/life.yaml campaigns/motion
biosphere project dynamics campaigns/motion --run torus --at 12
biosphere project dynamics campaigns/motion --run torus --at 12 \
  --flip 4 3 --fit 0 4 --band 1 20 --tolerance 0 --hold 3
```

The report binds the campaign, attempt, source evidence, checkpoint,
worker binaries, analysis code and settings to a plan digest. The
[Python instrument](../science/measurements/dynamics.py) also accepts
complete sequences of binary frames as row-major bytes. The CPU replay
limit is 256 updates and 50,000 cell observations including the initial
grid over the original horizon.

### Recurrence and the motion control

The first return is the earliest positive lag matching the initial grid.
For a confirmed period p, require at least 2p elapsed ticks and agreement
between **every** pair of frames p ticks apart from the checkpoint to
the end. Choose the shortest qualifying lag. Transients count against
this test. A later checkpoint defines a different analysis window.

Exact recurrence compares every cell in place. On a torus the second
test permits one fixed translation per period, with no rotations or
reflections. Positive coordinates move right and down. Offsets use
the shortest signed representative, with negative half-width ties.
Prefer zero when exact equality holds. If several nonzero shifts fit,
leave displacement undefined and flag the ambiguity. Fixed walls
disable the translation test.

The motion control retains the first frame and independently shifts
each later frame on the torus. It preserves counts and shape at every
tick. For elapsed tick t the first two little-endian 64-bit words of
SHA-256 over UTF-8 `motion.v1/seed/t` give x and y offsets modulo the
grid dimensions. The seed defaults to zero. A single randomized control
provides a diagnostic comparison without a significance estimate.

In the example the glider returns to its shape every four ticks with
displacement (+1, +1). The control also returns to its shape at tick
offset four but has no consistent period over the window. An anchored
blinker has exact and translation-reduced period two with zero displacement.

### Perturbation and recovery

The final command flips one cell at the checkpoint. A fresh
replay and a same-value write at that site must both reproduce the entire
baseline byte for byte. Their distances are deterministic reproducibility
checks. They provide no estimate of stochastic variability.

Each sample carries absolute tick, elapsed ticks, full-grid Hamming
distance in cells and both control distances. Select the fit and band
before interpreting the trajectory. Both are half-open intervals.
The fit uses elapsed ticks, starting at zero for the edited grid.
Ordinary least squares fits natural log distance against elapsed time
only if all requested samples exist, at least three ticks are included
and every count is inside the declared positive band. The upper bound
cannot exceed the grid size. The instrument leaves the slope null if
these checks fail. A positive finite-window slope cannot establish chaos.

Recovery starts with a distance above tolerance. The first subsequent
run of at least `--hold` consecutive distances at or below tolerance
yields the first return and confirmation in elapsed ticks. Without a
complete run by the horizon, recovery is right-censored. A trajectory
that never leaves tolerance receives `no_departure`.

The [installed test](../tests/contract/dynamics.py) compares all 37
trajectory frames with a separate E05 fork, checks a restored campaign,
and exercises saturation, interrupted recovery and a truncated horizon.
Run it with `ctest --preset cpu-dev -R '^dynamics$' --output-on-failure`.
