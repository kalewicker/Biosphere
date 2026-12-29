# Starter gallery

From Studio Home choose **Starter gallery**, pick a question and select
**Create project**. Choose a fresh directory. Under **Project actions**
choose **Run queued tasks**, then **Check starter results** after the
scheduler finishes. Opening a card or creating its private copy leaves
execution queued. Each illustration is a schematic.

The same installed examples work without Qt or network access.

```sh
biosphere gallery list
biosphere gallery create retry campaigns/retry
biosphere project run campaigns/retry
biosphere gallery verify campaigns/retry
```

Read `reports/summary.md` in the project for individual runs and failures.
Verification returns expected and observed values in JSON. Run
`biosphere project reindex campaigns/retry` and verify again to check
reconstruction from the journal. Changing a private recipe leaves the
submitted task intact. Verification requires the original private card,
recipe and matching bundled revision. Submit edits as a new study.

| Slug | Question | Evidence checked |
|---|---|---|
| boundary | Does wrapping the grid affect a glider? | All 49 counts and 13 frames per boundary. Counts first differ at tick 25, saved frames at 28. At 48 the torus has five live cells and the wall has four. |
| pulse | Can we reproduce the early two-channel field? | All 252 scalar values at steps 1 and 16 within the F1 absolute and relative tolerances. |
| degree | What does a loop contribute to B? | Three incoming and two outgoing links, counting each parallel edge separately. |
| competition | Which overlapping rewrites win? | Pairs (10,20) and (40,50) accepted and one match rejected. |
| retry | What survives a worker crash? | Seed 2 fails once. Four attempts yield three results totaling 14. |
| missing | Is a zero exit status enough? | The worker omits seed 2's output. Three attempts leave values 1, missing and 9. |
| capacity | Can growth continue after a limit? | The parent stops at 16 edges. A separate child restores batch 4 with capacity 40 and finishes with 32 edges. |

**Two projects deliberately return exit code 1 from `project run`.** Run
verification separately for `missing` and `capacity`. A passing check means
the expected failure or stop is preserved. The parent keeps its stopped
status even after the child completes. The checks cover the original
submission with a single project attempt per task. The worker retry in
`retry` happens inside that attempt.

## Directed multigraph

The degree card runs a bundled Level 1 CPU adapter and produces a scalar
report. The [graph state](../engines/graph/state.hpp) stores typed links
with payloads and optional weights in compressed rows. Stable vertex and
link identifiers are independent of array positions. Each step folds
incoming messages in source then link ID order, starting at the supplied
identity for every vertex. Insertions and removals affect the next
generation. Removed IDs stay reserved.

[Graph tests](../tests/contract/graph_view.cpp) compare mapped neighborhoods,
multiplicity and degrees under relabeling and reversed storage. Relabeling
can change the order of a noncommutative reduction. The test checks that
order explicitly. This CPU reference has no accelerator reduction or
interactive directed-graph editor.
