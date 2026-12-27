# Native checkpoint recovery

Life, Gray–Scott and the ordered hypergraph use one [publication implementation](../io/checkpoint/publication.cpp).
A restore creates a new campaign with its own attempts and copies of the selected
state. The parent keeps its outcome and files. The recovered suffix contributes
no additional independent replicate.

## Recover a study

```sh
biosphere restore campaigns/parent latest campaigns/recovered
biosphere reindex campaigns/recovered
```

Use the original CLI and matching backend. The parent must have its lock,
recipe and attempt inputs. For an interrupted coordinator with untouched jobs,
`biosphere resume campaigns/parent` reconciles started attempts and runs untouched
jobs. A recorded failed native attempt stays failed. The separate restore
command can use committed checkpoints from a failed or pending attempt even
when it has no terminal evidence. It does not require an index.

For each logical run, the reader verifies the attempt identity and input,
then finds final manifests whose data decode correctly. If terminal evidence
exists for a completed or stopped run, its list of saved steps and hashes
must agree with the chosen generation. The reader takes the greatest step
in the **intersection across all runs**. For example, if the periodic Life
treatment loses its tick 48 manifest and both treatments retain tick 36,
both children start at tick 36. No common generation means no child.
A numeric step requests exactly that step from terminal evidence. It never
falls back. Life forks also require a specific committed parent checkpoint.

The child records the parent campaign, common step and per-run state
digests under `restore` in its lock and report. For `latest`, `restore.sources`
also records the chosen manifests and their hashes keyed by parent run ID.
The child checks its local copies before use. Moving the parent afterward
does not affect the child. A normal parent report still checks *all*
promised evidence and will reject a damaged study even if an older
generation permits a restore.

## Publication and retention

1. Encode the state at a completed update boundary. Validate its engine
   format, write a temporary file exclusively, sync it and compare the
   readback with the encoded bytes.
2. Rename the payload to its final name and sync the output directory.
3. Write, sync and read back the matching `<step>.manifest.json` temporary
   file. Rename it to the final name and sync the directory again.
4. Only then retire an older rolling Life checkpoint. Remove its manifest
   first. Preserve the payload if it also serves as a recorded frame.
   Initial and pinned generations follow the [Life retention policy](life-v1.md).

An interrupted write may leave temporary files or uncommitted payloads.
Readers ignore these. The manifest binds the format, logical run, attempt,
model, step, byte count and SHA-256 of the payload. Grid manifests also bind
the canonical job including its recording schedule and any restore input.
The graph keeps the [E03 batch format](hypergraph-v1.md). Historical grid
campaigns without manifests retain their original numeric restore and
report behavior. Reindexing cannot retroactively establish a commit point.

A grid campaign's `summary.json` lists verified generations in `checkpoints`.
The campaign SQLite table retains its original `batch` column for the native
clock value. The [project catalog](../docs/project.md) exposes the same value
as `step` and distinguishes the workflow attempt from the engine attempt.
A project verifies its archived evidence before allowing a follow-up.
If evidence has changed since the project recorded its digest, investigate
the changed source separately. The project does not accept a new digest on
reindex.

## Measurement recovery

New native attempts use `sample_protocol` version 1. Each committed
manifest carries a digest and the attempt's measurements from its first
logical step through that checkpoint, inclusive. Life stores population
counts, Gray–Scott stores the two center channels and ordered hypergraphs
store live edge counts. These profiles have bounded horizons of at most
256 grid updates or 128 rewrite batches. The field storage projection
includes room for the growing JSON array. This format is specific to
these short native series.

On recovery the host checks coverage, value types, the sample digest
and the boundary measurement against the decoded state. Completed and
stopped attempts also supply terminal evidence for comparison. A child
copies only the parent measurements strictly before the selected step
into its restore lock. Its worker measures the restored state once and
advances from there. Repeated restores carry the inherited history
forward. Forks start a distinct series at the edit. Older campaigns
without committed samples can still supply a state, with measurement
coverage starting at the new attempt.

Inspect `sample_streams` in `reports/summary.json` for the inclusive
range, inherited count, values and source manifest digest. In the
campaign catalog the high-water mark references the exact checkpoint
and commits with its samples in one SQLite transaction. This query
includes recovery evidence from failed attempts, which remain excluded
from selected scientific results.

```sql
SELECT a.run_id, a.state, a.selected, w.series, w.first, w.last,
       w.inherited, count(*) AS observations
FROM sample_streams w JOIN samples s USING (attempt_id)
JOIN attempts a USING (attempt_id)
GROUP BY w.attempt_id;
```

## Fault coverage and limits

```sh
ctest --preset cpu-dev -R 'atomic_recovery|environment_recovery|checkpoint_grids|checkpoint_e03' --output-on-failure
```

The [native crash matrix](../tests/contract/atomic_recovery.py) interrupts
each engine at six points per file for both payload and manifest. It
covers open, partial write, complete write, synced staging, rename and
directory sync. It also kills the indexer at ten transaction boundaries
per engine. The reopened database must contain either the previous
generation or the complete replacement. Recovery with the catalog and
report removed must reproduce the uninterrupted samples and final bytes.
The [environment fixture](../tests/contract/environment_recovery.py) kills
the project host during checkpoint staging, rename and durable publication
and on both sides of catalog replacement. Resume and reindex must preserve
the original attempt, event history, values and final state. The project
catalog and separate report files are individually replaceable views.
Rebuild them from the journal after an interrupted publication.

The [grid tests](../tests/contract/checkpoint_grids.py) use a test executable
linked to the production writer. They kill the process after data staging,
data publication, manifest staging and manifest publication. They also limit
file size during manifest creation to force a short write and an error.
Each recovered endpoint must match the uninterrupted control byte for byte.
Additional cases cover a foreign manifest, truncated metadata, damaged bytes,
invalid cells with a matching digest, rolling retention and project recovery.
The [graph tests](../tests/contract/e03.py) exercise both sides of manifest
publication. Device suites also exercise fallback after a missing grid manifest.

These checks cover single-writer local filesystems and the state required by
the three deterministic native engines. A protective checkpoint may be
off cadence when marked `protective: true`. It must pass the same identity,
state and digest checks. The separate [full-volume test](../docs/storage.md)
exercises actual HFS+ exhaustion for all three CPU engines. Power loss, storage controller caches, network
filesystems, and general multi-engine transactions across controllers,
RNGs and observers remain outside this qualification.
