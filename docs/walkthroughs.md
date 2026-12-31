# Four first runs with an installed Biosphere

Use a trusted macOS or Linux installation, a POSIX shell and Python 3.10+
available as `python3`. Only part 4 needs a C11 compiler, CMake 3.25+
and a build tool such as Make. No checkout, GPU or network is needed.
Executable adapters and plugins run with your account's permissions.

Start in the directory **containing** your installation. The commands assume
it is called `application`. Substitute your directory name on the first line
if necessary. Use an empty working directory for each new walkthrough
session. Run the blocks **in order in one shell**. Stop on an error.
If participating in a first-use review, read the worksheet at the end first.

## 1. Queue two treatments and export the results

Does a moving pattern survive crossing a grid boundary? Keep the model
fixed and compare a periodic grid with a fixed-zero boundary. The two
treatments are in the supplied recipe. The project below gives them a
shared seed, one CPU slot and a local storage allowance.

```sh
prefix="$(cd application && pwd)"
export PATH="$prefix/bin:$PATH"
examples="$prefix/share/biosphere/examples"
work=$(mktemp -d "$PWD/first-run.XXXXXXXX")
cd "$work"
pwd
biosphere version
python3 - "$prefix" <<'PYTHON'
from pathlib import Path
import hashlib, sys
root = Path(sys.argv[1])
for file in ("biosphere-package.json", "share/biosphere/walkthroughs.md", "bin/biosphere"):
    path = root / file
    if path.is_file():
        print(file, hashlib.sha256(path.read_bytes()).hexdigest())
PYTHON
cp "$examples/life.yaml" .
cat > project.json <<'JSON'
{
  "version": 1,
  "name": "first",
  "limits": {"slots": 1, "host_mib": 768, "device_mib": 0, "disk_mib": 512},
  "tasks": [{"id": "boundary", "kind": "study", "recipe": "life.yaml"}]
}
JSON
biosphere project plan project.json > plan.json
biosphere project submit lab project.json
biosphere project inspect lab first/boundary > queued.json
```

Check that `queued.json` lists no attempts yet. Submission records work
for the local scheduler. The next command actually runs it. Save a
read-only history and check it against the digest returned by export.

```sh
biosphere project run lab
biosphere project export lab archive --pin life.yaml > export.json
digest=$(python3 -c 'import json; print(json.load(open("export.json"))["migration_sha256"])')
biosphere project history archive first/boundary --expect "$digest" > history.json
python3 -c 'import json; print([(r["treatment"],r["value"]) for r in json.load(open("history.json"))["attempts"][0]["report"]["runs"]])'
```

Expect 5 live cells on the torus and 4 against the wall. Keep the digest
separate when transferring the archive. If verification fails, check the
original export and copy again. Do not edit the archive to force a match.

## 2. Connect a command-line calculator

The calculator takes one integer and prints its square. The adapter
translates a Level 1 job file into that command and returns a numeric
result tied to the original run and attempt. Keep the two scripts
together. Archive both when sharing the study, since the adapter hash
alone cannot identify the programs it calls.

```sh
cat > square.py <<'PY'
import sys
print(int(sys.argv[1]) ** 2)
PY
python3 square.py 3
cat > adapter <<'PY'
#!/usr/bin/env python3
import json, subprocess, sys
from pathlib import Path
job = json.loads(Path(sys.argv[1]).read_bytes())
program = Path(__file__).resolve().with_name("square.py")
number = subprocess.check_output([sys.executable, program, str(job["seed"])], timeout=3)
result = {"protocol": 1, "run_id": job["run_id"], "attempt_id": job["attempt_id"],
          "value": int(number)}
(Path(sys.argv[2]) / "result.json").write_text(json.dumps(result))
PY
chmod +x adapter
biosphere run "$examples/study.yaml" squares --engine "$PWD/adapter" --set '/model/parameters/fault="none"'
cat squares/reports/summary.md
```

Expect 9 from the standalone calculator and values 1, 4 and 9 from
three successful attempts. If a worker fails, find its attempt in
`squares/reports/summary.json` and inspect `logs/stderr.log` under the
reported attempt path. Check executable permissions and the interpreter.

## 3. Recover a report and restart from a checkpoint

The packaged test worker deliberately kills its own first attempt at
seed 2. The recipe allows one retry. Move the disposable index and reports
aside to simulate missing files. Keep the attempt records in place.

```sh
biosphere run "$examples/study.yaml" crash --engine "$prefix/libexec/biosphere/seed-square"
mv crash/catalog.sqlite original.sqlite
mv crash/reports original-reports
biosphere reindex crash
cmp original-reports/summary.json crash/reports/summary.json
cmp original-reports/summary.md crash/reports/summary.md
grep worker_signal crash/reports/summary.md
```

Both comparisons should be silent. Look for one signal failure among four
attempts and exactly three accepted results. Reindex reconstructs reports
from evidence. It cannot regenerate missing attempt files.

To continue simulated time, run Life in a standalone campaign and
restore tick 12 into a new directory. Compare its remaining grid hashes
with those of the uninterrupted run.

```sh
biosphere run life.yaml parent
biosphere restore parent 12 child
python3 - <<'PY'
import json
from pathlib import Path
def report(folder):
    return json.loads((Path(folder) / "reports/summary.json").read_bytes())
a, b = report("parent"), report("child")
assert b["restore"]["parent"] == a["campaign_id"]
assert len(a["life"]) == len(b["life"]) == 2
for before, after in zip(a["life"], b["life"], strict=True):
    assert after["sha256"] == {str(i): before["sha256"][str(i)] for i in range(12, 49, 4)}
print("20 saved grids agree")
PY
```

If a destination already contains a campaign, use a fresh name and
update subsequent paths. Keep the parent until verification succeeds.

## 4. Build and test a count observer

Generate two out-of-tree C plugins. Change the sample perimeter observer
to sum live cells, give it a distinct ID and update its declared operation.
The script below edits only the newly generated observer.

```sh
biosphere sdk new engine torus
biosphere sdk new observer count
python3 - <<'PY'
from pathlib import Path
source = Path("count/plugin.c")
text = source.read_text().replace("example.perimeter", "local.population")
start = text.index("    for (unsigned i")
end = text.index("    *value", start)
text = text[:start] + "    for (unsigned i = 0; i < 256; ++i) count += v->cells[i];\n" + text[end:]
source.write_text(text.replace("Count orthogonal live/dead interfaces once on a periodic grid.", "Count live cells."))
manifest = Path("count/manifest.json")
manifest.write_text(manifest.read_text().replace("example.perimeter", "local.population").replace("perimeter.v1", "population.v1"))
PY
for plugin in torus count
do
    cmake -S "$plugin" -B "$plugin/build" -DCMAKE_PREFIX_PATH="$prefix"
    cmake --build "$plugin/build"
    ctest --test-dir "$plugin/build" --no-tests=error --output-on-failure
done
biosphere sdk run torus/build count/build torus/rule.json cpu > counts.json
python3 - <<'PY'
import json
data = json.load(open("counts.json"))
assert data["observer"]["id"] == "local.population"
assert len(data["frames"]) == 17 and data["frames"][0]["value"] == 9
for frame in data["frames"]:
    assert frame["value"] == frame["bits"].count("1")
print("17 population counts agree")
PY
```

The final check compares each measurement with its actual grid, including
the nine starting cells. If CMake cannot find the header or CLI, check
that the prefix contains `include/biosphere.h` and `bin/biosphere`.
Use a fresh build directory after moving the installation.

## First-use worksheet

For a review, give a new participant a compatible installed package and
this guide. Record the printed package and guide digests, platform and an
anonymous session code. For a tar installation without a package manifest,
record the archive digest and printed CLI digest. Do not collect home
paths or identifying logs.
Record prior experience and whether the facilitator supplied any commands.
Time each task from reading the prompt. For the starter, also record time
to the first valid queued plan. For the SDK, stop after the independent
count check. Keep failed and unstarted tasks and describe the first
confusing step. Record assisted completions separately.

| Task | Evidence to inspect | Seconds | Unaided, assisted, failed or unstarted | Notes |
|---|---|---|---|---|
| Starter | Queued task, verified archive and populations 5 and 4 | | | |
| Adapter | Three independent squares with no retries | | | |
| Recovery | Retained failure, identical rebuilt reports and 20 hashes | | | |
| SDK | Two passing plugin contracts and 17 counts | | | |

A scripted rehearsal checks the instructions. It cannot establish how
quickly a newcomer can design a new study, wrap an unfamiliar simulator
or implement a metric independently.
