# E13 release qualification

**Open.** Biosphere 0.1.0-dev has unsigned POSIX development archives. A
successful run checks a particular package, device and time budget. No run
authorizes promotion to 1.0.

For a fresh local installation from source, see the [clean build and replay procedure](clean.md).

## Install and remove a development archive

Follow the [build prerequisites](../README.md#build-and-run). Use the matching
architecture and OS. SQLite 3.38+ with JSON, the C++ runtime and the linked
OpenSSL libcrypto must be available on the target. On the M1 Pro the executable
uses Homebrew OpenSSL 3 under /opt/homebrew. Accelerator workers need the
corresponding driver and runtime. Check with `otool -L` on macOS or `ldd` on
Linux for a trusted local build.

```sh
cmake --preset cpu-release
cmake --build --preset cpu-release --target package
prefix=$(mktemp -d)
tar -xzf build/cpu-release/Biosphere-*-cpu.tar.gz -C "$prefix" --strip-components=1
"$prefix/bin/biosphere" version
"$prefix/bin/biosphere" run "$prefix/share/biosphere/examples/life.yaml" "$prefix-study"
"$prefix/bin/biosphere" report "$prefix-study"
```

Expect two completed runs and final counts 5 and 4. The CLI, workers, examples,
E01 fixture and SDK travel together. The Python project runtime and its workflow modules ship with the CLI.
The viewer and standalone benchmark scripts still use the checkout. To uninstall, remove only the extracted prefix.
Retain the separate study directory and any original worker binaries needed
for exact continuation. The CLI uses local files without sign-in.

## Reproduce the checks

The [protocol](../examples/acceptance/E13/README.md) fixes the workload,
memory allowance and stop conditions. CTest runs a short version. Each
invocation builds a new TGZ from a configured and built tree, extracts it
into a fresh directory, moves it, and runs from a fresh home with a minimal
PATH. It keeps the host system libraries. Archive hashes identify the exact
test input and may vary across packaging runs.

```sh
ctest --preset cpu-release -R release_e13 --no-tests=error --output-on-failure
python3 benchmarks/e13.py build/cpu-release cpu build/pilot-cpu --seconds 60 --mixed-seconds 60
python3 benchmarks/e13.py build/macos-metal metal build/pilot-metal --seconds 60 --mixed-seconds 60
```

Use a fresh output stem per attempt. JSON and Markdown appear next to each
other. A failed command or mismatch stops the run and records the stage.
Review failed receipts for local paths before sharing. The test uses temporary
campaigns. A 128-byte process file limit exercises a real short write and a
SQLite write failure without filling the host volume. The test checks the old
catalog before deleting its disposable copy, then rebuilds reports without
the original external worker. It also restores Life at tick 12 and inspects
the migrated history after removing the installed workers.

The [CPU pilot](../benchmarks/receipts/e13-cpu-arm64.md) and
[Metal pilot](../benchmarks/receipts/e13-metal-m1-pro.md) record one minute
each of single-process endurance and mixed operation on the M1 Pro.
[CPU JSON](../benchmarks/receipts/e13-cpu-arm64.json) and
[Metal JSON](../benchmarks/receipts/e13-metal-m1-pro.json) include the measured
durations, sample counts, digests and campaign totals.

## Remaining gates

For a future candidate, build each preset on its actual host following the
[device instructions](devices.md). Reserve the host and monitor available
storage and power. These commands are long-running operator checks.

```sh
python3 benchmarks/e13.py build/macos-metal metal build/metal-day --seconds 86400
python3 benchmarks/e13.py build/linux-cuda cuda build/cuda-day --seconds 86400
python3 benchmarks/e13.py build/linux-rocm rocm build/rocm-day --seconds 86400
python3 benchmarks/e13.py build/macos-metal metal build/mixed-72h --mixed-seconds 259200
```

- Require 24 hours per GPU family and 72 hours of mixed operation. The mixed
  loop tests serial CPU and accelerator jobs on one host. Multi-host recovery
  is tracked separately in [E11](../protocols/distributed-e11.md).
- Qualify native installers on fresh machines, including Windows once supported.
  Verify uninstall, upgrades and access to earlier projects. Run a human
  walkthrough of the documentation and record known limitations in release notes.
- Extend the [isolated HFS+ exhaustion and recovery tests](storage.md) beyond macOS CPU workers to other target filesystems and accelerators.
  File-size limits do not establish ENOSPC or power-loss durability. Publication
  now uses private temporary files and removes failed writes before returning
  an error. A forced kill can still leave an uncommitted temporary file.
- Complete the [backend and exchange matrix](status.md), including real CUDA
  and ROCm receipts. Review model coverage, precision, budgets, visible failures,
  export provenance, source links and migration compatibility before promotion.
