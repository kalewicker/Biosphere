# Scoped research client (DIS08)

A project owner approves a menu of native studies and optional children.
A research client can choose a dependency-complete subset, review its
cost, submit it once and inspect the evidence. Studio and this API use
the same project journal, admission checks and workers.

## Try the installed client

With the [Python client](python-client.md) available, run the following
from the checkout. The operator creates a fresh project, reads the
[grant policy](../examples/research-grant.json) and authorizes the
[work menu](../examples/research-project.json). The example keeps the
bearer token in memory.

```python
import json
import subprocess
from biosphere import Client

owner = Client("build/cpu-dev/biosphere")
root = "campaigns/worlds"
owner.project(root).create()
receipt = json.loads(subprocess.check_output([
    owner.executable, "project", "grant", root, "examples/research-grant.json"
]))
agent = owner.research(root, receipt["token"])
print(receipt["grant"]["id"])
```

For the question “find three interesting worlds”, this example defines
interest as a gain of at least two surviving cells with periodic boundaries
compared with fixed-zero boundaries on every matched seed. It tests a
boundary effect. It makes no claim about novelty or fitness. Review the
definition, comparison, output format, retention policy, estimates and
unknowns before committing the draft.

```python
menu = agent.request("list")
keys = [task["key"] for task in menu["tasks"]]
print(agent.request("continue", key="worlds/child"))
print(agent.request("branch", key="worlds/edit"))
draft = agent.propose(keys)
print(agent.validate(draft))
```

The full selection costs 11 logical trials and reserves 80 MiB. Three
studies contribute six runs, a restore repeats two and a matched fork
adds three arms. Only the original studies enter selection.

```python
agent.submit(draft)
print(agent.execute())
print(agent.inspect("worlds/baseline"))
report = agent.request("export")
print(report["qualified"])
```

The example returns an empty list. All five task records remain available.
An incomplete cohort cannot produce a ranked report. Failed, cancelled,
stopped and blocked tasks are retained and cannot qualify. The ranking
uses decreasing minimum paired gain and then ascending task key. A grant
with `interest` set to `null` exports evidence without ranking.

## Operations and authority

The owner issues a grant using `biosphere project grant PROJECT POLICY`
on a project created or opened with the project CLI. The policy names a
trusted manifest relative to the policy file. The service captures its
compiled inputs. The menu supports up to 128 native CPU tasks, including
Life, Gray–Scott and ordered hypergraphs. Paired selection requires Life
and exactly two treatments with matching seeds. Project attempts are
limited to one per task. Native retry and resource limits remain those
of the frozen recipes.

The grant fixes the project identity, allowed operations, maximum logical
trials, disk allocation and lifetime of 1–86,400 seconds. The first grant
on an empty project sets its resource limits. Use a distinct batch name
for each submission. A project copy has a new identity. The original
token is unusable there. Archiving suspends access. Use
`biosphere project revoke PROJECT GRANT_ID` to revoke access permanently
and cancel outstanding queued or held work. The grant ID is visible in
project status. The bearer token is returned only at issuance.

| Permission | Request fields and effect |
|---|---|
| list | Return this menu, its bounds and the accepted draft, if any. |
| propose, estimate | Supply `tasks`, a list of distinct approved keys including all dependencies. Return a deterministic draft. |
| branch, continue | Supply `key` to review a fork or restore. Selecting that kind of child also requires the corresponding permission. |
| validate, submit | Supply `tasks` and draft `id`. Recompute the draft and check worker identities and current project capacity. Identical submissions reuse the receipt. |
| execute | Run or recover this grant's submission. Recheck permission between tasks. Other grants and operator tasks stay untouched. |
| pause, resume | Suspend or enable new launches on this grant. Call execute again to drain remaining work. |
| inspect | Supply `key` for a submitted task. Verify retained evidence and return attempt, run and checkpoint records. |
| export | Return the scoped JSON report and digest to the caller. The server accepts no output path. |

Pause, expiration and revocation do not kill an active native attempt.
Ordinary project scheduling skips queued research work. The owner can
recover an interrupted running attempt. Keep the Python interpreter and
build unchanged across recovery.

## Transport boundary

The service reads one JSON object of up to 64 KiB from standard input
to `biosphere project research PROJECT`. Send `token`, `operation` and
only the fields above. A successful response is JSON on standard output.
The [installed contract](../tests/contract/research_client.py) exercises
the CLI through the Python client, including refused operations, project
copies, changed reports and an interrupted native publication.

The local example runs both roles as the project owner. For a separate
agent, expose only a host-controlled transport pinned to that command
and project. Construct `biosphere.ResearchClient(token, send)` where
`send` accepts the request object and returns the decoded response.
Keep the owner's shell, project filesystem and full client outside that
boundary. The API provides no installation, publication, shell, deletion
or owner administration operations. It does not sandbox processes that
already have direct access to the host.
