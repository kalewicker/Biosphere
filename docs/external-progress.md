# Live external progress

Set `model.adapter_level` to `2` on a `biosphere.external.batch` recipe.
The [walk example](../examples/live/walk.yaml) uses a seeded integer walk.
Run it in one terminal and inspect it from another while it runs.

```sh
biosphere run examples/live/walk.yaml campaigns/walk --engine examples/live/walk.py
```

```sh
biosphere progress campaigns/walk
biosphere project progress campaigns/lab my_campaign/my_task
```

The second command illustrates the equivalent query for a submitted external
study. In an installation, find both example files in
`share/biosphere/examples/live`. Workers run with the caller's permissions.
Only launch trusted programs.

The command reads a snapshot without taking the worker lease. Repeat to
refresh. Each attempt shows its ID, ordinal and latest observation with the
number of distinct points received. Progress is null until the first point.
A sealed attempt has a terminal outcome, which may be a failure. Consult
`reports/summary.md` for selected results and links to the complete progress
journals. Closing a monitor has no effect on the worker.

Omitting the level or setting it to 1 preserves the original batch invocation
and returns `available=false`. A Level 2 study requires a successful handshake.
No fallback occurs if the worker is incompatible.

## Level 2 wire protocol

The POSIX host passes three arguments after the executable name. The first
two are the existing input JSON path and output directory. The third is the
decimal descriptor of a connected Unix stream socket inherited across exec.
The input also carries `adapter_level=2`. Standard output and standard error
are logs. Only the socket carries messages.

1. The host sends a four-byte big-endian unsigned length followed by that
   many bytes of UTF-8 JSON. All messages use this framing. Read exactly the
   declared byte count, even when several frames arrive in one read. Each
   JSON body must be 1–4096 bytes. Object keys must be unique.
2. The host's first frame contains `protocol=1`, `level=2`, `kind="hello"`,
   `seq=0`, the input `run_id` and `attempt_id`, `request_id` equal to the
   attempt ID, and `payload_ref=null`. Verify this identity. Echo the whole
   envelope with `kind="ready"`. The single request covers the entire stream.
3. Send the same envelope with `kind="progress"`, consecutive integer
   `seq` starting at 1, and three additional integer fields. The logical
   `tick` increases strictly from a nonnegative first observation through
   a fixed positive `total`. Both must fit in a signed 64-bit integer.
   The signed 64-bit `value` is a scalar preview at that tick. For long
   simulations, sample at most 256 points including the last tick.
4. The host ignores identical repeats of any accepted sequence number.
   Conflicts, gaps, identity changes, unsupported messages, malformed
   frames and more than 1024 worker frames including repeats fail the
   attempt. Additional fields and bulk payloads are unsupported.
5. Close the socket, write the usual [batch result](recipes.md#rebuild-an-external-batch-run)
   and exit. A zero exit requires a complete progress stream and a valid
   endpoint. A preview can differ from the endpoint. Only the verified
   result contributes to endpoint analysis. Worker timeouts keep their
   original wall budget and are terminal. A retry after a crash receives a
   new attempt ID and starts a fresh stream.

The host atomically replaces a bounded `progress.json` in the attempt
directory. Each point records its sequence, logical tick, total and value.
On completion the outcome binds the journal digest, count and last point.
Reindexing validates the entire sequence and receipt without a worker.
Unsealed observations remain provisional. Projects reserve 64 KiB per
possible engine attempt plus one replacement file, rounded up to MiB.

See the [example worker](../examples/live/walk.py) and
[contract tests](../tests/contract/external_progress.py). Level 2 supports
monitoring only. See [Levels 3–5](external-state.md) for safe points, inspection and edits.
