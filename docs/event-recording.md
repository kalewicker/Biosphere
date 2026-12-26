# Durable CPU event recording and rewrite competition

Use `biosphere project record` to save a window of a verified CPU replay.
The recorder is opt-in. It adds an archive under the selected attempt's
`events/` directory and leaves the native outputs, original reports and
[provenance v1](provenance.md) event list intact.

## Which rewrite prevented another?

With the [CPU build](../README.md#build-and-run) on PATH, run the ordered
conflict fixture in a new directory. The example captures the recording
path and head digest so that later reads can check the same result.

```sh
biosphere run examples/hypergraph.yaml campaigns/conflict
biosphere project record campaigns/conflict --suppress 1 10 20 > build/conflict.json
archive=$(python3 -c 'import json; print(json.load(open("build/conflict.json"))["path"])')
head_id=$(python3 -c 'import json; print(json.load(open("build/conflict.json"))["head"])')
biosphere project events "$archive" --expect "$head_id" --at 1 --pair 10 30
```

The three numbers after `--suppress` identify the one-based attempted
batch and the left and right edge handles. The pair must have won in
the source within the requested window. Omitting suppression records
the original run alone. Omit `--pair` to inspect every decision at the
specified clock, or omit both selectors for a verified segment index.

| Ordered pair | Original | After suppressing (10, 20) | Explanation |
|---|---|---|---|
| (10, 20) | Accepted | Suppressed | The intervention removes its claim before arbitration. |
| (10, 30) | Blocked on the left | Accepted | Edge 10 becomes available. Its value at the start of the batch is unchanged. |
| (40, 50) | Accepted | Accepted | Neither input nor claim changes. Its event ID is identical. |

In both arms two pairs win. The set of edges they change differs. The
`blocked_by` and `blocks` lists resolve the winners and shared edge
handles in each arm. Deleting a winner tests its effect in this particular
ordering and starting state. A recorded conflict alone cannot establish
that removing one winner would release the rival if both inputs are held.

## What is checked

1. [Native replay](../runtime/provenance.py) checks the selected job,
   parent links and reproduced scientific artifacts. Writer telemetry
   is excluded. The existing bounded trace limits still apply.
2. The [diagnostic CPU kernel](../compute/cpu/hypergraph.cpp) can
   recognize the same pair in a sham and skip it in the intervention.
   Sham files must match the source byte for byte. Both additional
   runs use temporary output directories. The ordinary worker has
   no suppression switch.
3. [Independent arbitration](../runtime/competition.py) recomputes
   adjacency, match predicates, priority, claims, accepted writes and
   terminal behavior. It checks the ordered native decisions and
   resulting edge values. All matches read the pre-batch state.
   Each successful rewrite increments the versions of its two edges.
4. A candidate is addressed by batch and ordered pair. Its digest also
   binds the rule, versioned reads, outcome and rivals. A changed
   candidate must have a direct suppression, a changed read (including
   producer or version), or different rival claims. Unexplained changes
   fail recording. These are computational explanations. A version
   difference can persist even when the input values agree.

The `incidence` rows include empty outgoing lists. Candidates include
misses, winners and blocked matches. The recorder reports both logical
claims when both edges are occupied, even though the native code can
short-circuit after the first. A final quiescence test has
`committed=false` and creates no new state checkpoint. If the treatment
stops earlier, later control batches show `terminated` for the treatment.
The comparison ends at the requested control horizon.

## Windows, lifetimes and draws

```sh
biosphere run examples/life.yaml campaigns/cells
biosphere project record campaigns/cells --run torus --start 12 --through 18
biosphere project record campaigns/cells --run wall --level births
biosphere run examples/gray-scott.yaml campaigns/field
biosphere project record campaigns/field --start 4 --through 8
```

The start must be a retained checkpoint. The default is the attempt's
starting clock. A nonzero boundary stores the state before any fork edits
at that clock. Later updates run through the inclusive endpoint. For
restores and E05 forks, repeat `--parent PATH` nearest ancestor first.
The recorder replays the bounded history to resolve earlier versions.
Only the selected window is retained. A later starting clock reduces
archive size but does not remove the source replay cost.

* The default `window` level records logical inputs, producer IDs,
  before and after values, births and deaths. This includes unchanged
  grid writes and fixed-zero boundary reads. Gray–Scott concentrations
  use binary32 bit patterns. Fork commands remain explicit events.
* `--level births` saves only lifetime transitions in Life and H2.
  H2 requires [complete v2 lineage](../protocols/hypergraph-v1.md#h2-checkpoint-manifest-v2).
  Its split events carry persistent birth IDs and replay lifetime IDs.
* `--keep K` adds the [H2 priority experiment](../protocols/rng-v2.md)
  to a growth window. The export includes the paired decisions and
  journal. The draw scope is `priority_experiment`. The plan supplies
  the seed and each draw gives domain, birth key, index and word.
  Native deterministic updates consume no random numbers.

Run [complexity measurements](complexity.md) on a complete window to recover a longest dependency path, compare H1 suppression outcomes and measure structural persistence for Life or H2.

## Recovery and storage

Each attempt can have several `events/<plan digest>.sqlite` archives.
The plan binds the source attempts, model, diagnostic binary, retained
checkpoint hashes, window and intervention. A file contains one
`recording` header and a `segments` table indexed by clock and checkpoint
digest. Each canonical JSON segment includes the previous digest, starting
with the plan digest. SQLite commits the complete clock and its new head
together under full synchronization. Writers take an exclusive directory
lock. The archive remains readable independently of the campaign catalog.

The default budget is 32 MiB of serialized segment payload. Set
`--budget-bytes` from 1 through 134217728. SQLite pages, indexes,
journals, metadata and temporary replay space cost extra. These optional
diagnostics run outside campaign admission. The recorder stops before
an oversized segment and reports `truncated`. It never drops selected
events to squeeze a tick into the remaining space.

Rerun the same command after interruption or increase only the budget
after truncation. It verifies the digest chain and compares the saved
prefix against fresh replay before appending. A smaller budget never
removes committed evidence. Check for `status=complete` before treating
a window as complete. A damaged prefix raises an error. Offline reads
check integrity against the stored head or a separately retained
`--expect` digest. Fresh replay also catches altered and resealed records.

The [regression](../tests/contract/event_recording.py) kills the recorder
between inserting a segment and updating its head, then compares resumed
and uninterrupted digests. It also checks restored arbitration, multiple
blockers, refusal of invalid targets, changed values, early termination,
budget recovery, and corruption. The durability evidence covers process
death on local storage. Power loss and concurrent filesystem failure
remain untested. Device kernels, coupled transfers, neural updates and
third-party event producers remain outside this recorder.
