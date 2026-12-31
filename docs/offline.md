# Move a study and install Biosphere offline

A history directory is a read-only record of the entire project at one
journal head. It includes failed attempts, original reports, retained
checkpoints and any additional files you pin. It can travel separately
from the application. Use [project duplication](project.md#offline-project-lifecycle)
for an editable local copy.

## Export

Use an idle project and a new destination outside it. Recover interrupted
work first. The following example uses the project in the
[quick start](../README.md) and adds a copy of the fork plan.

```sh
biosphere project export campaigns/lab archives/lab --pin examples/life-fork.json
biosphere project history archives/lab
biosphere project history archives/lab mixed/life
```

The first command prints a migration digest. Keep it separately from
the directory. Copy the directory to the receiving machine and use
`--expect` with that digest to verify the transfer.

```sh
biosphere project history archives/lab mixed/life --expect "$MIGRATION_SHA256"
```

Python users can call `project.export(destination, pins=[path])` and
`Project.history(destination, task="mixed/life", expected=checksum)`.
The reader checks the complete inventory, event chain, committed evidence
and report digests. It opens the copied journal with immutable SQLite
access and never starts a simulator. A task view includes the original
report for each attempt with published evidence.

* `original/` preserves the journal database, attempt directories and
  project reports byte for byte. Relative evidence links stay intact.
  The replaceable top-level catalog and scheduler lock are omitted.
* `pins/` contains additional ordinary files specified with repeated
  `--pin` options. Use different basenames. Retained study checkpoints
  are already included through the attempt directories.
* `history.json` is the versioned task index derived from the journal.
  It includes planned runs, outcomes and relative report locations. For
  journals predating project identity, the project field is null. Migration
  adds no identity or events to the original. Read this JSON and the
  referenced reports with ordinary tools even after uninstalling Biosphere.
* `migration.json` records the format, journal head, pin digests and
  SHA-256 of every other file. The returned migration digest covers this
  file. These checks detect changed data. Authenticity depends on a
  trusted copy of the digest.

Use trusted projects. Inspect inputs, logs, absolute paths, journal data
and pins for private material before sharing. The archive does not
automatically include external dependencies. It supports historical
inspection only. Keep the runtime and original project for continuation.
Export rejects symbolic links, special files and an active journal WAL.
The existing [Life migration](sdk.md) covers standalone historical Life
campaigns outside the project journal.

## Prepare the application kit

On a build machine, follow the [build instructions](../README.md) for
the target platform. From the checkout, package a completed build into
a fresh directory and keep executable permissions during transport.

```sh
python3 scripts/offline.py pack build/cpu-release build/offline-kit
tar -czf build/offline-kit.tar.gz -C build offline-kit
```

Transfer only trusted kits. A kit includes an installer, the CMake
installation tree and a receipt with build metadata, platform, file
hashes and executable bits. The receipt checks integrity and is unsigned.
This kit requires a compatible macOS or Linux system with Python 3.10+
on PATH as `python3`, the build's runtime libraries and any selected
device drivers. CMake, a compiler, a checkout, a network connection
and a Biosphere account are unnecessary for the CPU starter.

## Install, run and remove

To try the [four walkthroughs](walkthroughs.md), pause after installation
and open `application/share/biosphere/walkthroughs.md`. Run the guide in
a separate shell so the removal command below still runs from the kit's
parent directory.

On the receiving host, unpack in an empty work directory. Use separate
locations for the kit, the application and all research data.

```sh
tar -xzf offline-kit.tar.gz
python3 offline-kit/setup.py install application
application/bin/biosphere run application/share/biosphere/examples/life.yaml starter
cat starter/reports/summary.md
python3 offline-kit/setup.py remove application
cat starter/reports/summary.md
```

The Life starter should complete two runs with final counts 5 and 4.
Installation checks the platform, verifies the kit and stages a fresh
copy before publishing it. Stop active work before removal. Keep the
matching kit for removal. The uninstaller rejects a modified prefix,
including extra files, and removes only inventoried entries. If it refuses
removal, inspect the changes and move any research to a separate location.

The [installation test](../tests/contract/offline_history.py) uses two
clean homes, a removed plugin, a legacy journal and pinned checkpoints.
The [transfer workflow](../.github/workflows/offline.yml) sends a synthetic
archive and kit to a separate Ubuntu job without a checkout. Neither
test qualifies signed native installers or the full device matrix.
