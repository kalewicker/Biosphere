# Level 6 external process ports

A local POSIX worker can join a [CPU environment](environments.md). The
[example](../examples/live/hybrid.json) replaces the slow pump with an
external seeded walk. Each time water moves into its tank, the walk takes
one random step. The local reservoir and fast pump compete and exchange
signals on the same schedule as in the all-local example.

From a checkout with the CPU build on your path, use a fresh project directory.

```sh
example=examples/live
biosphere project discover "$example/ports.json" --kind process --capability ports
biosphere project plan "$example/hybrid.json"
biosphere project submit campaigns/hybrid "$example/hybrid.json"
biosphere project run campaigns/hybrid
biosphere project inspect campaigns/hybrid water/loop
biosphere project inspect campaigns/hybrid water/suffix
```

For an installation set `example` to the prefix's
`share/biosphere/examples/live`. The same [executable](../examples/live/stateful.py)
also implements the [standalone adapter](external-state.md). Select
Level 6 through an environment node such as
`{"process":{"id":"water.walk"},"period":3}`. Standalone recipes still
select levels 1–5. A process node supplies its own port adapter.
The [manifest](../examples/live/ports.json) pins the worker by content
during planning and declares state schema, memory reservation, maximum
candidate size and the same typed port declarations used by local couplers.

## Exchange protocol

Use a trusted, self-contained executable of at most 1 MiB. A fresh worker
runs in a private staging directory for validation and for each checkpoint
interval. The arguments are the job file, the output directory and a
connected control socket descriptor. Use stderr for logs. The worker must
keep all effects in candidate snapshots. The host cannot roll back an
external database or other independent side effects.

1. Frame JSON with a four-byte big-endian length and a 4096-byte cap.
   All frames bind protocol 1, level 6, run ID, attempt ID, node, sequence,
   request ID, kind and payload reference. Read `job.json` for the node
   configuration, ports, period, stop, starting tick and restore flag.
   Check the sequence-zero `hello` against this job, including the job
   digest as request ID. Echo it as `ready`. Preflight ends here.
2. Expect `initial` or `restore`, followed by `settle` at every global
   tick and `advance` only when the local clock is due. The frame carries
   tick, integer local clock, increasing sequence, and the digest of
   `input.json`. The request ID hashes the frame before adding that ID.
   Initial input is empty. Other inputs carry the complete state. Settlement
   adds local signals and signed rational stock changes as strings.
3. Write `candidate.json` containing `state` and `ports` within the declared
   bound of at most 65536 bytes. Return the frame as `prepared` with this
   filename and candidate digest. Hash canonical JSON using SHA-256 and
   [the runtime encoding](../runtime/plan.py). Keep files stable until
   the next request. Answer an identical repeated request or status query
   with the cached reply. Reject conflicting reuse. On socket EOF exit
   successfully without sending extra frames.
4. A two-second response deadline applies per frame. The host asks for
   status after a proposal timeout and discards the interval even if the
   proposal then arrives. A malformed reply, lost participant, failed exit,
   inconsistent restore, invalid port or resource imbalance also aborts
   publication. The last common checkpoint is the recovery boundary.
   Use a restore task with `step` set to `latest` after a failed parent.

The environment owns the only durable commit. Its checkpoint includes
all worlds, port balances, local clocks, pending events and the interval's
exchange records. With a checkpoint interval above one, an aborted interval
also discards earlier tentative ticks within it. The
[contract test](../tests/contract/external_ports.py) compares the installed
hybrid and local trajectories and injects a missed second settlement
after a successful first exchange.
