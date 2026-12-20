# Initial v1 contracts

## Study

The embedded [study schema](study-v1.schema.json) accepts one YAML document up to 1 MiB. Use JSON-compatible values, unique string keys, plain lowercase booleans and decimal numbers. Quote strings that resemble numbers. Avoid tags and YAML-specific coercions. Expansion has depth, scalar byte, node and job limits. The compiler implements the schema vocabulary used by these three profiles plus semantic checks for references, sampling and duplicates.

The [ordered hypergraph profile](hypergraph-v1.md) supports deterministic competing rewrites and bounded growth.

The [Gray–Scott profile](gray-scott-v1.md) accepts a deterministic periodic field and returns a fractional endpoint. The Life profile accepts a boundary override at `/model/parameters/boundary`. The external profile accepts one treatment, unique nonnegative 31-bit seeds, plugin-defined JSON parameters, one CPU process at a time, a per-attempt wall timeout in seconds and a maximum of 1–8 attempts. Only the explicit CLI argument chooses the executable.

For protocol 1 the study digest covers compact sorted-key JSON of the parsed recipe, profile, version, resolved models and ordered jobs before assigning IDs. Run IDs hash the study digest and each job. They are scoped by campaign. Comments and file locations leave the logical study unchanged. Each campaign adds a fresh ID, original byte digest and executable digest to its execution lock. Each attempt ID hashes the campaign ID, run ID and decimal ordinal. Digests use SHA-256. This initial format has no previous version to migrate.

## Level 1 batch process

The runner directly invokes `EXECUTABLE INPUT_JSON OUTPUT_DIRECTORY` with two absolute paths. The executable must exit after finishing all writes. No shell, streaming protocol or child checkpoint is involved. Each attempt gets fresh paths. Standard output and error go to separate logs.

Read the input object with `protocol` (1), `run_id`, `attempt_id`, `ordinal` (one-based), `seed`, `binary_sha256` and `parameters`. Write a regular file named `result.json` in the supplied output directory, at most 64 KiB. Return exactly the four fields below, copying both IDs verbatim and supplying one signed 64-bit integer for the study endpoint.

```json
{"protocol":1,"run_id":"<from input>","attempt_id":"<from input>","value":4}
```

Success requires exit zero and a valid result. A signal or an interrupted coordinator can consume another attempt within the declared maximum. Timeouts, malformed or missing results and nonzero exit codes terminate that run. The coordinator kills the worker process group on timeout. The timeout is enforced while the coordinator is alive. Engines must stay in the foreground and release all inherited descriptors on exit.

## Evidence and recovery

The append-only journal consists of one start and one terminal file per attempt, under `runs/<run_id>/attempts/<ordinal>/`. Each file is published by same-directory rename. The start is `execution.json`. The commit point is `outcome.json`. A result file alone cannot establish success. On resume a started attempt without a commit becomes an interrupted failure, even if it wrote output. The lease prevents a second local writer. A surviving child can keep the lease until it exits.

The SQLite index and both summaries are derived at reconciliation time. A partial report leaves an uncommitted attempt pending. Selected results must match recorded hashes and identities. The index has a unique constraint on selected results per run. This covers process interruption after the study lock has been published. Power failure, deleted evidence, network filesystems, unbounded simulator logs, hostile engines and remote workers are outside the current recovery contract.

## Optional batch evidence

A successful engine may also write `output/evidence.json`, a regular JSON file of at most 64 KiB with unique keys. The runner checks the file, records its byte digest in the terminal outcome, verifies it on subsequent reconciliation and links it from the attempt table. The engine owns the scientific interpretation. Existing outcomes without an evidence digest retain their original behavior and need no migration.
