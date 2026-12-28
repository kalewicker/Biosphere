# Indexed evidence

Every new standalone or project-managed native campaign and external batch
campaign records `segment_protocol: 1` in its lock. Use the campaign directory
containing `catalog.sqlite`. For example, run a fresh Gray–Scott study and
request the center concentration of V at steps four through eight inclusive.

```sh
biosphere run examples/gray-scott.yaml campaigns/field
biosphere query campaigns/field 4 8 --series center_v --selected
biosphere reindex campaigns/field
```

The JSON result lists the requested bounds, the number of Parquet files
read and rows ordered by run ID, attempt ordinal, series and step.
Use `--run ID` to filter by exact run ID. Without `--selected`, the query
includes all terminal attempts, including failed retries. Open attempts
and unstarted runs have no sealed series. An empty range returns zero rows.

| Profile | Series | Step |
|---|---|---|
| Life | `live_cells` | Tick |
| Gray–Scott | `center_u`, `center_v` | Integration step |
| Ordered hypergraph | `live_edges` | Batch |
| External batch | Recipe primary endpoint | Zero denotes the single endpoint |

## Reading missing observations

Each row carries the run and attempt IDs, series, step, selected flag,
inherited flag, validity flag, value and missing reason. Flags are 0 or 1.
An observed zero is valid. A missing observation has a null value in JSON
and Parquet, an empty CSV cell and a reason from the attempt.

* A capacity stop retains its observed prefix, even though the attempt
  is unselected. Unobserved steps through the planned horizon are missing.
  A selected quiescent run can also end before the horizon.
* A failed native attempt has a gap from its start through the horizon.
  Diagnostic checkpoint samples remain available separately for recovery.
* A restored stream marks inherited observations before the restore point.
  The child owns the observation at the restore point.

## Storage and recovery

The `segments` array in `reports/summary.json` and the SQLite table describe
the same chunks. Each covers up to 64 consecutive observations per attempt
and series. The index rejects overlapping logical or sequence ranges. The
zero-based sequence starts at the first recorded step, which can be nonzero.
The observation schema uses signed 64-bit integers for counts and batch
endpoints and 64-bit floating point for field values.

Files live under `segments/<sha256>.parquet` and
`segments/<csv_sha256>.csv`. Queries use the local SQLite range index and
verify only matching Parquet files. The built-in reader accepts the
Biosphere observations.v1 layout. A local WAL database may need to recreate
its sidecar files. Keep the catalog directory writable.

Reindexing reads the locked campaign and attempt evidence without running
a simulator. It recreates missing files, checks existing bytes and rebuilds
the index transactionally. A mismatched file stops publication. Preserve
the damaged copy separately before restoring it from backup or rebuilding
from intact evidence. Older campaigns retain their original report format
and have no segment history.

The [contract test](../tests/contract/segments.py) checks recovery, range
selection and missing values. CI reads both numeric types with PyArrow
using the installed CLI.
