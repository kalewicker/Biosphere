# E11 · Independent workers and lease recovery

This bounded queue runs the [L1 Life treatments](../examples/distributed-e11.json) on required backends. Each trial uses 48 synchronous steps on the same 11 × 9 glider fixture. The coordinator checks all 49 live counts, 13 binary snapshots, treatment, final result, placement and dispatch evidence against the [frozen reference](../tests/fixtures/expected.json). CPU cannot satisfy a GPU row.

| Profile | Required placements | Accepted trials | Reported attempts | Reported steps |
|---|---|---:|---:|---:|
| [cpu](../benchmarks/receipts/e11-cpu-arm64.json) | CPU | 2/2 | 3 | 144 |
| [apple](../benchmarks/receipts/e11-apple.json) | Metal and CPU | 4/4 | 5 | 240 |
| [mixed](../benchmarks/receipts/e11-mixed-partial.json) | Metal, CUDA and ROCm | 2/6 | 3 | 144 |

The three rows are separate executions. On the M1 Pro multiple worker names use the same host. Each execution killed a client after its first result reached local storage and before transmission. The lease expired and a replacement completed the trial. The first result then arrived twice. Its first delivery recorded the late attempt, and its second recorded a duplicate with no extra charge. Each queue retained 26 distinct frames across all submissions. The mixed queue still needs both boundary treatments on each of two Linux GPU backends. No multi-host result is claimed.

## Local use

Build the CPU preset. From the repository root use a fresh queue and a private spool. Each work call pulls at most one lease. The memory argument declares an available reservation in MiB. Each enrolled name advertises one slot. Use one active worker per physical device.

```sh
python3 -m distributed init campaigns/queue cpu
python3 -m distributed describe cpu > build/cpu-worker.json
python3 -m distributed enroll campaigns/queue local build/cpu-worker.json
python3 -m distributed work campaigns/queue local cpu --spool campaigns/local
python3 -m distributed work campaigns/queue local cpu --spool campaigns/local
python3 -m distributed report campaigns/queue
```

Use `--bin` on describe and work for another preset. Queue creation fixes the backend set, campaign identity and lease duration (default 60 seconds). The worker recomputes the plan, model and reference digest locally and checks the approved executable hash before launch. Only the compiled Life worker for the requested backend may run.

The coordinator opens its local SQLite database per request. An immediate transaction serializes state reconstruction and commit. The event chain covers messages, decisions, worker names, timestamps and configuration. Querying the report checks the log and content digests and evaluates deadlines using coordinator time. Protect this database and use a stable coordinator clock. Integrity checks assume trusted local storage and enrolled workers. The protocol provides no hardware attestation.

## Exchange and failure semantics

- The logical key covers campaign, profile digest, backend and treatment. An attempt also binds its worker descriptor and increasing generation. Only one live lease per worker and trial is allowed. There are up to two attempts per trial. Failure or expiry permits replacement. A completed late attempt never wins, even if the replacement fails.
- Workers send a launch heartbeat and report progress on longer executions. Elapsed milliseconds are worker observations. Steps during incomplete execution are lower bounds from published snapshots. The native process has a 30-second timeout. A lost attempt without a terminal receipt remains in `unreconciled`. Its last heartbeat is the known usage. No estimate fills in missing work.
- Each completed attempt saves a local JSON delivery before contacting the coordinator. The bounded protocol transfers these small artifacts together in a single message (64 KiB limit), with frame storage deduplicated by SHA-256. Keep the spool until confirmation. Use `submit DESTINATION NAME FILE` to resend a saved delivery. Identical resubmission is idempotent for work and cost. Conflicting results and malformed evidence are rejected. The queue records accepted protocol operations. It is not an access log of rejected requests.
- To exercise recovery manually, add `--hold` on the first work call. After expiry have a compatible worker complete the same trial, then submit the held JSON twice under the original worker name. Expect `late` followed by `duplicate`. Complete all remaining tasks. The [contract test](../tests/contract/e11.py) uses an actual SIGKILL, contention, lost heartbeat, exhausted retry budget, changed plans, corrupt results and log truncation.

## Add Linux workers to a mixed queue

A fresh three-backend campaign starts with `python3 -m distributed init campaigns/mixed mixed`. To continue an existing queue, keep the coordinator database and skip initialization. Use the same project revision on every machine. Build the [correct native preset](../docs/devices.md) for each GPU. Check the local hardware contracts first.

1. On each worker generate a descriptor, for example `python3 -m distributed describe cuda --bin build/linux-cuda > build/nvidia.json`. Transfer the descriptor through a trusted channel and check its binary digest against the intended build.
2. On the coordinator run `python3 -m distributed enroll campaigns/mixed nvidia build/nvidia.json`, substituting the actual queue path. Enrollment is local administration. Use a distinct worker name and SSH key per enrolled identity.
3. The remote option uses an existing private SSH service with verified host keys. Configure a dedicated restricted key with a forced command bound to one queue and name, for example `cd /srv/Biosphere && /usr/bin/python3 -m distributed rpc /srv/queues/mixed nvidia`. Use the actual absolute paths. Disable shell access, forwarding and PTY for that key. The command reads a single JSON request on standard input. Reserve stdout for its response. No project network listener is started by the CLI.
4. From the NVIDIA machine, using the corresponding local SSH host alias, run `python3 -m distributed work ssh:lab nvidia cuda --bin build/linux-cuda --spool campaigns/nvidia` once per treatment. Use `rocm` and `build/linux-rocm` for AMD with its own identity, descriptor and alias. Run Metal locally on the coordinator with `metal` and `build/macos-metal`.
5. Inspect the report. The mixed evidence flag requires all six accepted trials, reconciled receipts, a successful replacement followed by the expired result and a repeat delivery. A worker that returns idle may have no eligible work while other placements are still pending.

The optional [SSH loopback test](../tests/contract/e11_ssh.py) runs the OpenSSH client against an ephemeral AsyncSSH server on 127.0.0.1 with temporary keys. Run `uv run --with asyncssh==2.25.0 python tests/contract/e11_ssh.py build/cpu-dev` on a host with OpenSSH at `/usr/bin/ssh`. The normal CLI and CTest suite do not depend on AsyncSSH. The loopback test drops the first finish message before it reaches the coordinator. An SSH disconnect error on that call is expected. After expiry the same enrolled identity receives a fresh generation. The replacement wins and the late delivery brings the trial to 96 reported steps. Repeating delivery leaves both steps and elapsed milliseconds unchanged. The regular contract checks the same accounting across distinct enrolled names using saved receipts, including subtraction of previously reported heartbeat usage. Both tests run locally. Separate GPU hosts, long-running workloads and large resumable uploads remain untested.

## Distributed policy decisions

DIS10 adds an opt-in [two-cohort policy](../distributed/policy.py). Use a
fresh directory after the CPU build. The example runs four jobs locally.
Each invocation starts a fresh worker process. The same queue supports
enrolled remote workers through the existing transport.

```sh
q=campaigns/e11-policy
python3 -m distributed init "$q" cpu --policy
python3 -m distributed describe cpu --bin build/cpu-dev > "$q/host.json"
python3 -m distributed enroll "$q" host "$q/host.json"
for trial in 1 2 3 4; do
  python3 -m distributed work "$q" host cpu --bin build/cpu-dev --spool "$q/spool"
done
python3 -m distributed report "$q"
ctest --preset cpu-dev -R '^(distributed_policy|distributed_e11_cpu)$' --output-on-failure
```

The initial configuration fixes the objective, sorted candidate IDs,
required placements, retry limit and follow-up rule. Each placement must
supply one validated result for each scene. The policy sums terminal
live counts across placements, with ties resolved by ascending scene name.
The periodic glider ends with five live cells and wins over four on the
fixed boundary. The next cohort reflects the winning initial grid along
each axis on every required backend. Each returned snapshot must match
the corresponding reflection of the frozen oracle. The second decision
ranks these checks and stops. Reflections exercise the dispatch protocol
and add no independent scientific replicates.

The coordinator commits the closing event, decision and child proposals
in one SQLite transaction. Each decision ID covers the ordered logical
observations, policy, previous decision, scores and action. Separate
bindings retain the accepted generation, attempt and receipt digest.
These bindings enter the queue hash chain. Execution times, delivery order
and worker names cannot change the logical winner. A child run is keyed
by campaign, decision and child ID. Each retry changes only its attempt
identity. Reopening the queue reconstructs the dispatch list from the
event history and checks the persisted decisions before issuing work.

Late results retain their resource charges. Duplicate receipts increment
the delivery count once per repeat and add no work. A cohort can close
while an expired attempt's cost remains outstanding. Inspect
`unreconciled` and `complete` separately from `decisions`. Exhausting
either candidate's retry allowance causes abstention at the barrier.
A report that first observes the final expiry commits that transition
even if no more workers contact the queue. Repeated reports then leave
the journal unchanged.

The [installed CPU test](../tests/contract/distributed_policy.py) reverses
completion order, races duplicate submissions, replaces an expired attempt
and kills the coordinator immediately before and after commit. It compares
the logical evidence, decision IDs and child sets across those histories.
Policy queues cannot issue the original mixed-hardware qualification flag.

## Campaign budgets and permanent stop

DIS11 applies to new E11 queues, including the CPU queue launched by a
local project. For example, initialize a two-cohort CPU campaign with
room for four full trials, a ten-minute deadline and no extra steps for
retries. Enroll and run workers as above. The final command permanently
closes dispatch, so use it only to stop the campaign.

```sh
python3 -m distributed init campaigns/limited cpu --policy --steps 192 --wall-seconds 600
python3 -m distributed report campaigns/limited
python3 -m distributed stop campaigns/limited
```

The coordinator records `config.budget` at creation. Without overrides,
each resource allows all configured attempts, including both generations
and any policy children. Wall time has no default cutoff. At every pull,
all four available balances must cover the next full lease.

| Limit | Reservation and measurement |
|---|---|
| `--worker-ms` | 30,000 per lease. Sum worker-reported elapsed time across devices and overlapping generations. This includes worker overhead and can exceed the timer. |
| `--steps` | 48 per lease. Heartbeats report a lower bound. |
| `--checkpoint-bytes` | All 13 binary snapshots. Charge validated frames per attempt before cross-attempt deduplication. |
| `--transfer-bytes` | Full-size requests and replies at normal heartbeat cadence. Charge canonical JSON bytes for granted pulls, heartbeats and completions, including repeated deliveries. Excludes idle polling, rejected calls, administrative traffic and SSH framing. |

In `budget.attempts`, each heartbeat moves known consumption from
`held` to `spent`. Expiry fences the worker and retains the balance.
A valid final receipt replaces cumulative usage once, even when late or
failed. Lost workers remain unreconciled. Retransmission costs transfer
bytes again but never duplicates steps, compute or checkpoint charges.
`available` deducts both spent and held amounts. Overruns remain visible
as negative balances. `insufficient` lists constraints on another attempt.
These limits govern admission. They cannot physically disconnect a remote
worker or bound its transport overhead.

An administrator stop or observed wall deadline closes outstanding
leases and prevents further selections and launches. A worker checks
before launch and at heartbeats. A disconnected worker can finish within
its own timeout and submit a late receipt. Frozen decisions survive.
Inspect `budget.stopped` for the reason and coordinator timestamp.
Queues created before DIS11 retain their original replay protocol.

The [installed contract](../tests/contract/campaign_budget.py) exercises
each limit, overlapping leases, stops on both sides of selection and the
launch handshake. See also [local search accounting](../docs/search.md#stopping-and-auditing-search).
