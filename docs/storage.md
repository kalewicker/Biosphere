# Storage limits and recovery

With the build directory on PATH, inspect a recipe, a submission and an
existing [project](project.md) from the checkout.

```sh
biosphere plan examples/gray-scott.yaml --dry-run
biosphere project plan examples/project.json
biosphere project storage campaigns/lab
```

## Plan and monitor space

Native dry runs include a `storage` estimate. Life accounts for retained
snapshots and rolling checkpoint space. Gray–Scott counts coincident samples
and checkpoints once. Ordered rewrites allow for all candidate pairs and
decisions. Growth uses the edge cap. The projection includes 4 KiB per
manifest plus 35 bytes per potential live edge for H2 birth IDs. Project follow-ups also budget for pinned source copies and
expanded arms or edge caps.

Native tasks default to at least 16 MiB per attempt, with 2 MiB overhead
plus the projection divided by 0.85 and rounded up to whole MiB. Children
inherit at least the parent reservation. Explicit task `disk_mib` must
cover the rounded projection plus overhead and meet the inherited minimum.
Submission reserves all allowed attempts, including previous submissions.

The optional project `limits` settings are integer values.

| Setting | Default | Effect |
| --- | ---: | --- |
| `warn_percent` | 70 | Flag reservations at plan time, measured usage during dispatch and projected evidence in a native worker. |
| `protect_percent` | 85 | Block dispatch at this measured usage and request a protective checkpoint at this projected worker usage. |
| `reserve_mib` | 4 | Leave this much filesystem space free during admission and native worker checks. |

Use 1 ≤ warning < protection ≤ 100 and a nonnegative reserve. Lowering
protection can deliberately stop runs before their planned end. Increase
task space when using a lower threshold. Native workers share the task
allowance equally across jobs after subtracting pinned bytes. Standalone
native campaigns check physical space without a project allowance.

`Project.storage()` and the storage command measure files under `attempts/`
using the larger of logical and allocated bytes per file. Available space
is the smaller of remaining budget and filesystem free space above the
reserve, less outstanding reservations for active tasks. If dispatch cannot
fit work, queued items retain their attempt numbers. These checks can race
other writers. They do not impose OS quotas. External and Python workflows
receive admission checks only. Metadata, logs, concurrent projects and
arbitrary worker output can exceed estimates.

## Writes and failures

A native worker queues sampled grids and ordered rewrite decisions in FIFO
order. At most two items can be outstanding, including the active write.
For largest encoded item size S, capacity is `max(S, min(2*S, 2 MiB))`.
A full queue blocks the producer. Checkpoints and terminal publication
wait for the queue to drain. Write errors propagate to the worker.

When published, `writer.json` records peak pending bytes, waits, maximum
enqueue-to-completion time, policy and stop flags. Payload throughput uses
elapsed worker time including simulation. Payload excludes manifests.
Estimated retained bytes include manifest allowances and subtract retired
Life files. The outcome and reports carry writer statistics.

* `storage_pressure` means the worker stopped protectively. It can commit
  a checkpoint outside the normal cadence using the same validation rules.
* `storage_exhausted` covers full volumes, quota errors and file-size limits.
  The native coordinator releases a temporary 512 KiB allocation to help
  record the outcome and suspends new launches in that campaign invocation.

A failed attempt stays unselected. Its observation gap covers the entire
unverified interval, even when individual snapshots survived. Inspect the
summary or project catalog `gaps` table. No missing measurement becomes zero.
After freeing space, use `biosphere resume DIR` for untouched native jobs.
Use `biosphere restore DIR latest NEW_DIR` for a separate continuation from
a verified common checkpoint. For managed work, submit a restore task
with enough disk space. See [recovery semantics](../protocols/checkpoint-recovery.md).

## Qualification

```sh
ctest --preset cpu-dev -R 'writer_backpressure|storage_pressure' --output-on-failure
# macOS only, requires permission to mount a temporary disk image
python3 benchmarks/storage_pressure.py build/cpu-dev build/pressure-volume.json
```

The ordinary tests stall a writer, inject an error, exercise admission
and protective stops, and check recovery. The separate [volume harness](../benchmarks/storage_pressure.py)
fills a temporary 64 MiB HFS+ image after a checkpoint. It checks failure
reporting while full, then frees space and compares resumed samples and
final bytes with uninterrupted controls. The [arm64 CPU receipt](../benchmarks/receipts/storage-pressure-cpu-arm64.json)
records one unselected ENOSPC failure per case.

| Engine | Restore boundary | Matching samples per run | Matching final files |
| --- | --- | ---: | ---: |
| Gray–Scott | Step 4 | 13 | 1 |
| Life | Tick 12 | 37 | 2 |
| Ordered hypergraph growth | Batch 2 | 4 | 1 |

Life kept its second treatment pending until space returned. This exercise
covers local CPU workers on that filesystem. Accelerator exhaustion, other
filesystems, power failure and multi-host coordination remain unqualified.
