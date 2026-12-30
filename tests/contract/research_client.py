"""DIS08 installed agent transport and scheduler isolation."""

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def owner(*args):
    p = subprocess.run([cli, "project", *args], capture_output=True, check=False, timeout=60)
    assert not p.returncode, p.stderr
    return json.loads(p.stdout)


def denied(function, *args, **kwargs):
    try:
        function(*args, **kwargs)
    except (ClientError, ValueError) as exc:
        assert "Traceback" not in str(exc)
        return str(exc)
    raise AssertionError("accepted unauthorized request")


def issue(root, **fields):
    path = examples / "authorization.json"
    path.write_text(json.dumps(dict(policy, **fields)))
    receipt = owner("grant", root, path)
    return receipt, client.research(root, receipt["token"])


with TemporaryDirectory() as temp:
    folder = Path(temp)
    # The in-process interruption probe and the CLI must use the same implementation.
    (folder / "python3").symlink_to(sys.executable)
    os.environ["PATH"] = str(folder) + os.pathsep + os.environ["PATH"]
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", folder],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = folder / "bin/biosphere"
    examples = folder / "share/biosphere/examples"
    sys.path.insert(0, str(folder / "share/biosphere/project-runtime"))
    from biosphere import Client, ClientError
    from runtime import research
    from runtime.plan import digest
    from runtime.studio import snapshot

    client = Client()
    policy = json.loads((examples / "research-grant.json").read_text())
    root = folder / "project"
    project = client.project(root)
    identity = project.create()
    receipt, agent = issue(root)
    token = receipt["token"]
    grant = receipt["grant"]
    assert grant["project"] == identity["id"]
    assert token not in json.dumps(project.journal())
    assert token not in json.dumps(project.status())
    listing = agent.request("list")
    keys = [t["key"] for t in listing["tasks"]]
    assert listing["grant"] == grant and len(keys) == 5
    assert agent.request("branch", key="worlds/edit")["parameters"]["operation"] == "set_cell"
    assert agent.request("continue", key="worlds/child")["parameters"] == {"step": 12}
    for op in ("grant", "install", "publish", "delete", "shell", "unpin", "revoke", "archive"):
        assert "denied" in denied(agent.request, op)
    denied(agent.request, "propose", tasks=keys, recipe="/tmp/not-an-input")
    denied(agent.request, "export", destination="elsewhere")
    denied(agent.propose, ["worlds/edit"])
    denied(agent.propose, [keys[0], keys[0]])
    denied(agent.propose, ["foreign/task"])
    denied(client.research(root, "0" * 43).request, "list")
    with patch("runtime.research.time.time_ns", return_value=grant["expires_ns"]):
        assert "expired" in denied(research.request, project, {"operation": "list", "token": token})
    copy = folder / "copy"
    project.duplicate(copy)
    assert "different project" in denied(client.research(copy, token).request, "list")
    project.archive(True)
    denied(agent.request, "list")
    project.archive(False)

    draft = agent.propose(keys[::-1])
    assert draft == agent.request("estimate", tasks=keys) == agent.validate(draft)
    assert draft["estimated_trials"] == 11 and draft["reserved_mib"] == 80
    assert draft["interest"]["count"] == 3 and draft["unknown"] and draft["archive"]
    assert draft["interest"]["comparison"] == "wall"
    denied(agent.submit, dict(draft, reserved_mib=1))
    denied(agent.request, "submit", tasks=keys, id="different")
    assert not project.status()["tasks"]
    manual = json.loads((examples / "research-project.json").read_text())
    manual.update(name="owner", tasks=manual["tasks"][:1])
    (examples / "owner.json").write_text(json.dumps(manual))
    project.submit(examples / "owner.json")
    assert agent.submit(draft) == agent.submit(draft) == draft
    assert len(snapshot(root)["jobs"]) == 6
    assert "consumed" in denied(agent.submit, agent.propose(keys[:1]))
    denied(agent.inspect, "owner/baseline")
    denied(agent.request, "export")
    assert agent.request("pause")["paused"]
    assert agent.execute()["paused"] and not project.status()["paused"]
    assert not agent.request("resume")["paused"]
    project.control("pause")
    assert agent.execute()["paused"]
    project.control("resume")
    result = agent.execute()
    assert set(result["tasks"]) == set(keys) and set(result["tasks"].values()) == {"completed"}
    assert project.status()["tasks"]["owner/baseline"]["state"] == "queued"
    assert agent.execute() == result
    inspected = agent.inspect(keys[0])
    assert len(inspected["attempts"]) == 1 and len(inspected["attempts"][0]["runs"]) == 2
    report = agent.request("export")
    assert not report["qualified"] and len(report["evidence"]) == 5
    assert report["sha256"] == digest({k: v for k, v in report.items() if k != "sha256"})
    assert "owner/baseline" not in json.dumps(report)
    summary = root / "attempts" / inspected["attempts"][0]["id"] / "result/reports/summary.json"
    with summary.open("a") as stream:
        stream.write(" ")
    assert "changed report" in denied(agent.request, "export")

    limited = folder / "limited"
    other = client.project(limited)
    other.create()
    _, restricted = issue(
        limited, operations=["propose", "list", "validate", "submit"], max_trials=2
    )
    denied(restricted.request, "branch", key=keys[-1])
    assert "child operation" in denied(restricted.propose, keys)
    denied(restricted.propose, keys[:2])
    denied(restricted.execute)
    _, tiny = issue(limited, max_disk_mib=15)
    denied(tiny.propose, keys[:1])
    grant2, selected = issue(limited, interest=dict(policy["interest"], minimum_gain=1))
    chosen = selected.propose(keys[:1])
    selected.submit(chosen)
    assert other.run()["tasks"][keys[0]]["state"] == "queued"
    assert selected.execute()["tasks"][keys[0]] == "completed"
    assert selected.request("export")["qualified"] == [{"key": keys[0], "minimum_gain": 1}]
    denied(restricted.inspect, keys[0])
    owner("revoke", limited, grant2["grant"]["id"])
    denied(selected.request, "list")

    last = folder / "revocation"
    client.project(last).create()
    grant3, queued = issue(last)
    queued.submit(queued.propose(keys[:1]))
    owner("revoke", last, grant3["grant"]["id"])
    denied(queued.execute)
    assert client.project(last).status()["tasks"][keys[0]]["state"] == "cancelled"

    # A blocked fork remains visible, even when no study qualifies.
    blocked = folder / "blocked"
    owner_project = client.project(blocked)
    owner_project.create()
    _, scope = issue(blocked)
    scope.submit(scope.propose([keys[0], keys[-1]]))
    owner_project.control("cancel", keys[0])
    assert scope.execute()["tasks"][keys[-1]] == "blocked"
    empty = scope.request("export")
    assert empty["qualified"] == [] and len(empty["evidence"]) == 2
    assert empty["evidence"][-1]["blocked_arms"] == ["control", "sham", "intervention"]

    # Simulate process loss between native publication and the project finish event.
    from runtime import adapters

    recovering = folder / "recovery"
    service = client.project(recovering)
    service.create()
    grant4, restarted = issue(recovering)
    restarted.submit(restarted.propose(keys[:1]))

    def interrupt(*args):
        adapters.execute(*args)
        raise adapters.PublicationDeferred("test interruption")

    with patch("runtime.project.execute", interrupt):
        assert "test interruption" in denied(
            research.request, service, {"operation": "execute", "token": grant4["token"]}
        )
    attempt = service.status()["tasks"][keys[0]]["attempts"][0]["id"]
    assert restarted.execute()["tasks"][keys[0]] == "completed"
    (record,) = service.status()["tasks"][keys[0]]["attempts"]
    assert record["id"] == attempt and record["recoveries"] == 1
