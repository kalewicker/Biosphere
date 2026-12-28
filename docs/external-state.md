# External checkpoints, inspection and commands

Set `model.adapter_level` on an external study. The worker must implement
the selected level. Run `biosphere progress CAMPAIGN` to see the capability
flags. Project users can run `biosphere project progress DIR TASK`.

| Level | Additional operations |
|---|---|
| 1 | Batch execution only. Progress, pause, restore, inspection and patch flags are false. |
| 2 | [Live previews](external-progress.md) |
| 3 | Checkpoint at a safe point, pause and continue in a child |
| 4 | Inspect a typed view at a recorded tick |
| 5 | Apply a checked integer edit at a child’s initial tick |

## Try the seeded walk

The [worker](../examples/live/stateful.py) saves its position, seed, logical
tick, horizon, random generator state and applied requests. The example
uses seed 17. Its position at tick 4 is 4. The following commands create
two independent children from that tick. The unchanged child should
reproduce the parent's remaining trajectory. The edited child should keep
the same draws and finish seven units higher.

```sh
worker=examples/live/stateful.py
biosphere run examples/live/stateful.yaml campaigns/walk --engine "$worker"
biosphere inspect campaigns/walk 4
biosphere restore campaigns/walk 4 campaigns/control --engine "$worker"
biosphere restore campaigns/walk 4 campaigns/edit --engine "$worker" \
  --patch '{"field":"position","expected":4,"delta":7}'
biosphere inspect campaigns/edit latest
```

For an installed copy use the files in `share/biosphere/examples/live`.
To request an early stop, run `biosphere pause CAMPAIGN` from a second
terminal during execution. This targets the active engine attempt. It does
not pause the entire project queue. The acknowledgment from the CLI means
the request was recorded. Check the terminal report for `paused`. A request
can arrive too late for a nonterminal safe point. A paused run exits with
campaign status 1 and a missing endpoint. Continue with `restore` using
`latest` and a fresh directory. Ordinary `resume` reconciles the journal.

Restoration requires the same worker digest. The parent is leased during
validation and copying. A specified tick must exist for every run. The
latest option selects the greatest common tick. Each child pins the chosen
bytes with parent campaign, attempt, tick and digest. The source can then
be moved offline. For multi-run studies the same patch must satisfy every
run's precondition before child creation.

A project manifest can use the same worker and a restore task.

```json
[
  {"id":"walk","kind":"study","recipe":"live/stateful.yaml","engine":"live/stateful.py"},
  {"id":"edit","kind":"restore","source":"walk","step":4,
   "patch":{"field":"position","expected":4,"delta":7}}
]
```

Use these entries in the `tasks` array with paths relative to the manifest.
The coordinator budgets additional storage for the checkpoint files and
journals. The project report links to the command record and progress
journal. Standalone reports also link to each checkpoint.

## Worker protocol

Levels 3–5 extend the [Level 2 envelope and framing](external-progress.md).
The host sends the requested level, the cumulative `capabilities` flags and
`restore_sha256` (null on initial runs). The worker checks these values.
For a continuation it verifies and loads `restore.bin` from the run
directory before returning the matching `ready` envelope.

* Wait for the initial `advance` at sequence zero. A Level 5 patch may
  precede it. The first restored observation must use the pinned tick and
  horizon. Unchanged restores must match the source digest and view.
* At each safe point, finish writing the complete state in
  `output/state.bin` and send a progress frame with `payload_ref` set to
  `state.bin` and the SHA-256 hex digest in `sha256`. Use 1–65536 bytes
  per checkpoint, at most 256 observations and nonnegative ticks through
  2147483647. The host checks and copies the bytes before publishing the
  observation. Wait for `advance` with that sequence before reusing the
  file, including at the final tick. On `pause`, echo `paused` and exit
  successfully without an endpoint.
* Levels 4 and 5 include a `view` such as
  `{"type":"int64","fields":{"position":4}}`. Supply one to sixteen
  fields. Names use up to 32 ASCII letters, digits or underscores.
  Inspection reads these verified views without executing the worker.
* Level 5 accepts a single patch per child run at the restore tick.
  Validate the expected field value and signed 64-bit addition before
  mutation. Store the request ID and patch together with the effect.
  Reject conflicting reuse. A repeated identical request returns the
  stored acknowledgment. The first child view must match the expected
  post-edit view, including unchanged fields.
* Echo the patch envelope with kind `applied`. After 250 ms without an
  acknowledgment the host asks for `status` using the same ID and payload.
  Answer `applied` or `unknown`. Only an explicit `unknown` permits one
  retry with the original ID. An unanswered status query fails the attempt.
  The host records `unconfirmed` before dispatch and `applied` on acknowledgment.
  It never restarts an interrupted patch in a fresh worker.

The command record is stored in `command.json` and indexed in SQLite
as `external_commands`. Reindexing checks recorded receipts, journal
identity and state digests. [Fault tests](../tests/contract/external_state.py)
exercise lost requests, lost replies, stale status, silence, process death
and damaged state. Correct deduplication and complete checkpoint contents
depend on the worker implementation. These checks cover the example
adapter on a local POSIX host. They do not certify arbitrary external
simulators or recovery from power loss.
