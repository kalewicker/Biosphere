# Using Biosphere from Python

The standard library client requires Python 3.10 or newer on macOS or Linux.
It calls the native executable for standalone campaigns. Projects use the
same Python scheduler and journal implementation as `biosphere project`.
Use the same interpreter and build for both clients. Projects record the
Python version and implementation digests at submission.

For bounded access through an operator-approved menu, see the [scoped research client](research-client.md).

## Run a recipe

From a checkout with the CPU build, start `python3 -B` in the repository
root and pass the executable path explicitly.

```python
from biosphere import Client

client = Client("build/cpu-dev/biosphere")
recipe = "examples/life.yaml"
edits = {"/replication/seeds": [17, 19, 23], "/model/parameters/width": 13}
client.validate(recipe, overrides=edits)
plan = client.plan(recipe, overrides=edits)
assert len(plan["jobs"]) == 6
report = client.run(recipe, "campaigns/python-life", overrides=edits)
print(report["completed"], report["failed"], report["pending"])
print(client.query("campaigns/python-life", 0, 4, series="live_cells", selected=True))
```

To use a relocated installation from outside the checkout, point Python at
the bundled modules. Set `prefix` to the installation directory. The
installed module finds its paired executable without a PATH lookup.
Use `-B` to keep bytecode caches out of the verified installation.

```sh
prefix=/path/to/installation
PYTHONPATH="$prefix/share/biosphere/project-runtime" python3 -B
```

```python
from biosphere import Client

client = Client()
examples = client.executable.parent.parent / "share/biosphere/examples"
print(client.plan(examples / "life.yaml")["jobs"])
```

Use a fresh destination for each run. Pass a mapping of JSON Pointers to
JSON values for [overrides](recipes.md). The corresponding CLI spelling is
`--set '/replication/seeds=[17,19,23]' --set '/model/parameters/width=13'`.
The same native compiler validates and expands both requests. Neither
client edits the recipe.

A completed launch returns the campaign summary, including when a failed
attempt, pending run or resource stop results in CLI exit code 1. Check
the reported counts before using endpoints. A rejected native request
raises `biosphere.ClientError` with the native diagnostic and `returncode`.
Invalid Python arguments and project validation can raise `ValueError`.

| Operation | Python call |
|---|---|
| Rebuild derived files | `client.reindex(campaign)` |
| Resume eligible work | `client.resume(campaign, engine=worker)` |
| Read [native observations and work](instruments.md) | `client.observe(campaign)` |
| Verify Parquet replay | `client.observe(campaign, replay=True)` |
| Query a time range | `client.query(campaign, 4, 8, run=run_id, series="center_v")` |
| Fork and replay Life | `client.fork(parent, plan_file, child)`, `client.replay(child, replay_dir)` |
| Restore a checkpoint | `client.restore(parent, "latest", child)` |
| Monitor or pause an external attempt | `client.progress(campaign)`, `client.pause(campaign)` |
| Inspect a typed view | `client.inspect(campaign, 4)` |
| Edit a restored external state | `client.restore(parent, 4, child, engine=worker, patch=edit)` |

The optional `engine` argument selects an external executable. See
[external state](external-state.md) for capability levels and patch fields.

## Compare attempts

```sh
biosphere journal campaigns/python-life
biosphere journal campaigns/python-life --logical
```

The matching calls are `client.journal(path)` and
`client.journal(path, logical=True)`. Both require an idle campaign and
read the locked recipe and attempt records in job and ordinal order.
They use recovery validation without launching workers, rebuilding
reports or marking an interrupted attempt failed. A missing terminal
record appears as a null outcome in the full view.

The full view includes the original execution and outcome documents and
the selection decision. Separate launches have different campaign and
attempt identities, clock readings and file digests. For a deterministic
study on the same build, compare the logical view. It includes the
study digest, override map, expanded jobs, worker digest, seed, attempt
ordinal, wall budget, outcome state, reason, code, selection, value and
any diagnostic detail or observation gap. This comparison checks run
accounting. Use full records and checkpoint hashes to verify intervention
history and trajectory equivalence.

## Open a shared project

```python
lab = client.project("campaigns/lab")
preview = lab.preview("examples/project.json")
submitted = lab.submit("examples/project.json")
snapshot = lab.run()
history = lab.journal()
assert history["head"] == snapshot["head"]
```

`preview` gives the same public plan as `biosphere project plan`. A repeated
identical submission from either client keeps the original journal head.
`biosphere project journal campaigns/lab` and `lab.journal()` read a
transactional snapshot after validating the checksum chain and head.
Each event contains its sequence, checksum and the exact serialized
`data` string. Decode that string with `json.loads` to inspect the event.
**Keep journal exports private.** Submission events include captured
recipe bytes and can include local executable paths.

See the [project guide](project.md) for scheduling and recovery and the
[parity contract](../tests/contract/python_client.py) for independent
launches, cross-client handoffs and damaged journal tests.
