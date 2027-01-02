# E13 release qualification

**Open.** Biosphere 0.1.0-dev has unsigned POSIX development archives and a macOS development bundle. A
successful run checks a particular package, device and time budget. No run
authorizes promotion to 1.0.

For a fresh local installation from source, see the [clean build and replay procedure](clean.md).

## Build and run the macOS application

Use an existing macOS build, Apple command line tools and the libraries
listed below. This local development bundle includes the installed CLI,
workers, Studio code and offline examples. It needs an external Python
environment. Create it once per account with a compatible Python 3.10+
and the pinned Qt wheels. The pip step needs network access unless you
supply a local wheel directory.

```sh
envdir="$HOME/Library/Application Support/Biosphere/studio-env"
python3 -m venv "$envdir"
"$envdir/bin/python3" -m pip install --only-binary=:all: PySide6-Essentials==6.12.1
python3 -B scripts/offline.py pack build/macos-metal build/mac-kit
python3 -B scripts/macos_app.py build/mac-kit build/Biosphere.app
build/Biosphere.app/Contents/MacOS/Biosphere --check
build/Biosphere.app/Contents/Resources/kit/payload/bin/biosphere version
"$envdir/bin/python3" -I -B tests/contract/macos_app.py build/macos-metal
```

Choose fresh output paths. Package only trusted builds. The kit inventory
detects accidental changes and cannot authenticate the publisher.
Double-click the app in Finder to start [Studio](studio.md). The launcher
uses that account's environment even if the shell has another one active.
Use the same environment on PATH for CLI project work. The check imports
Qt and runs the installed Studio help. The contract moves a bundle,
starts Studio offscreen with a temporary library and verifies the kit
again. Finder interaction and Gatekeeper still need clean-machine testing.

Quit Studio and finish detached jobs before moving or removing the app.
Keep projects outside the bundle. Trash the app to uninstall. The separate
environment, library, notes and projects stay in place. This build has no
Developer ID signature or notarization. Distribution still requires the
runtime and Qt licensing review.

## Build Linux CPU and optional desktop packages

On a native Debian-family amd64 or arm64 build host with a completed
CPU Release build, install `dpkg-dev` and `desktop-file-utils`. Use a
fresh kit and output directory. The packager checks the CPU kit and
uses `dpkg-shlibdeps` to determine native dependencies on the build
distribution. Install on a compatible host. These unsigned development
packages exclude accelerator packs.

```sh
python3 -B scripts/offline.py pack build/cpu-release build/linux-kit
python3 -B scripts/linux_deb.py build/linux-kit build/packages
sudo apt-get install ./build/packages/biosphere_*.deb
biosphere version
biosphere run /opt/biosphere/share/biosphere/examples/life.yaml starter
```

The headless CLI and workers live in `/opt/biosphere` with the CLI
linked into `/usr/bin`. To add the application menu entry and launcher,
install the matching desktop package. Set up its private Qt environment
as the desktop user. The [desktop instructions](../apps/linux/README)
also cover offline wheels.

```sh
sudo apt-get install ./build/packages/biosphere-studio_*.deb
envdir="$HOME/.local/share/biosphere/studio-env"
python3 -m venv "$envdir"
"$envdir/bin/python3" -m pip install --only-binary=:all: PySide6-Essentials==6.12.1
biosphere-studio
```

Finish workers before upgrading or removing packages. Use
`sudo apt-get remove biosphere-studio` to keep the CLI and
`sudo apt-get remove biosphere` to remove the core. Apt leaves user
environments, libraries and projects outside the installation intact.
The [Ubuntu CI job](../.github/workflows/offline.yml) exercises a
headless example, launches the optional client on a virtual display
and checks the saved summary after removal. Physical desktop behavior
and other distributions require separate qualification.

## Windows x64 development installer

The per-user Inno Setup package combines the CPU workers and the
[analysis SDK](instruments.md). It needs the Visual C++ x64 runtime.
Build both components from the same trusted checkout and install them
into new `worker-install` and `sdk-install` directories as described
below and in the SDK guide. Use Python 3.10+ and Inno Setup 6.7.1 on
Windows. The packager rejects extra or missing files in either tree.

```powershell
python -B scripts/windows_setup.py worker-install sdk-install installer
./installer/Biosphere-CPU-x64-dev.exe
```

Choose a fresh destination and either the full kit, the minimal Life
example or a custom worker selection. The compiler and diagnostics
are included in all three. Open PowerShell in the installed folder.
Run the second command only if Life is installed.

```powershell
python -I -B bin/biosphere-doctor.py
python -I -B bin/biosphere-doctor.py --life "$HOME/Biosphere example"
```

The [installed guide](../apps/windows/README.txt) lists the supported
components, expected results, sample observer DLL build and uninstall
procedure. The [installer test](../tests/contract/windows_setup.py)
runs custom and full installations on a disposable Windows runner,
checks modified files, executes the Linux transfer fixtures and
verifies that removal preserves unmanaged files and saved results.
This unsigned kit still needs signing, license review, clean-machine
testing and interactive installer qualification before distribution.

## Windows x64 CPU workers

The standalone Workers component includes the recipe compiler, Life,
Gray–Scott, ordered hypergraph, trace, projection, rule and neural
executables. Use Visual Studio with the C++ workload, CMake 3.25+ and
a fresh installation prefix. In PowerShell run

```powershell
cmake -S . -B build/workers -A x64 -DBIOSPHERE_WORKERS_ONLY=ON
cmake --build build/workers --config Release --parallel 4
cmake --install build/workers --config Release --component Workers --prefix worker-install
./worker-install/bin/biosphere-compile.exe ./worker-install/share/biosphere/examples/life.yaml
```

The compiler prints a recipe lock before device selection. An external
host supplies protocol v1 job JSON and a fresh output directory to each
grid or hypergraph worker. Keep these directories outside the prefix.
To uninstall, stop the workers and remove the dedicated prefix.
The [analysis SDK](instruments.md) installs separately.

Windows worker builds include the native campaign CLI by default.
It uses Windows job objects, exclusive file handles and SQLite
3.55.0 linked statically. For offline builds add
`sqlite-autoconf-3550000.tar.gz` from sqlite.org/2026 to the pinned
JSON and YAML archives in `BIOSPHERE_ARCHIVES`. The system dependency
option instead requires SQLite 3.38+ with JSON support. The coordinator selects and probes the installed
CPU worker, saves an execution lock and indexes each attempt. It supports
external adapters at levels 1–5. For live adapters the CLI creates a
loopback connection, checks the peer address and port, then closes the
listener before launch. The last worker argument is an inherited Winsock
socket handle. The same framed protocol carries progress, pause, restore,
inspection and conditional edits on both platforms. For Python workers
set `BIOSPHERE_PYTHON` to an absolute interpreter path. The CLI uses
`-I -B` and binds both executable and script hashes to the campaign.
Use trusted workers and interpreters. The job object limits process
lifetime and provides no filesystem isolation.

The
Python project scheduler, Studio and GPU workers remain open on Windows.
Use fresh directories outside the installation. For example, in PowerShell

```powershell
$cli = "./worker-install/bin/biosphere.exe"
& $cli run worker-install/share/biosphere/examples/life.yaml "life run"
& $cli query "life run" 0 4 --selected
& $cli restore "life run" 12 "life continuation"
& $cli report "life continuation"
$env:BIOSPHERE_PYTHON = python -c "import sys; print(sys.executable)"
$live = "worker-install/share/biosphere/examples/live"
& $cli run "$live/stateful.yaml" "walk" --engine "$live/stateful.py"
& $cli restore "walk" 4 "walk child" --engine "$live/stateful.py"
```

`BIOSPHERE_CAMPAIGN_CLI=ON` also enables this build on POSIX. The [process tests](../tests/contract/check.py) cover a busy lease,
interruption, timeout, invalid outputs and retry. The Windows fixture
simulates a fatal exception exit code to avoid opening a crash dialog.

The [transfer contract](../tests/contract/worker_transfer.py) exports
reference frames from a full CPU build. On the receiving host, it checks
the installed executables against every frame, including zero-step
restoration and continuation from the E02 exchange points. It also tests
truncated inputs, manifests, traced execution and binary pipes. Run the
first command on the sender and copy the resulting folder to the receiver.

```sh
python3 -I -B tests/contract/worker_transfer.py export build/cpu-release worker-frames
```

```powershell
python -I -B tests/contract/worker_transfer.py verify worker-install worker-frames
```

Windows flushes the staged checkpoint file and uses a write-through
move before publishing its manifest. Power-loss behavior, including
directory entry retirement, requires separate filesystem qualification.
These cross-host fixtures cover CPU execution only.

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

Use a fresh output stem per attempt. E13 v2 reserves the JSON receipt,
Markdown summary and JSONL sample log before starting. Keep all three. A failed command or mismatch stops the run and records the stage.
Review failed receipts for local paths before sharing. The test uses temporary
campaigns. A 128-byte process file limit exercises a real short write and a
SQLite write failure without filling the host volume. The test checks the old
catalog before deleting its disposable copy, then rebuilds reports without
the original external worker. It also restores Life at tick 12 and inspects
the migrated history after removing the installed workers.

The historical v1 [CPU pilot](../benchmarks/receipts/e13-cpu-arm64.md) and
[Metal pilot](../benchmarks/receipts/e13-metal-m1-pro.md) record one minute
each of single-process endurance and mixed operation on the M1 Pro.
[CPU JSON](../benchmarks/receipts/e13-cpu-arm64.json) and
[Metal JSON](../benchmarks/receipts/e13-metal-m1-pro.json) include the measured
durations, sample counts, digests and campaign totals.

### Verify an endurance attempt

```sh
python3 -B benchmarks/e13_verify.py build/pilot-metal.json
```

The [v2 Metal pilot](../benchmarks/receipts/e13-v2-metal-m1-pro.json)
and [journal](../benchmarks/receipts/e13-v2-metal-m1-pro.jsonl) exercise the
two one-minute windows. The M1 Pro completed 300,544 measured updates
and 462 mixed campaigns in 77 cycles. The older v1 pilot completed 522
campaigns in 60.135 seconds. The v2 pilot took 60.775 seconds, about
12% fewer campaigns per second. This comparison spans different builds,
instrumentation and concurrent test activity. See the [matched comparison](#mixed-throughput-investigation) below.

The verifier reads the sibling JSONL stream, reconciles the Life steps,
memory samples, cycle counts and replay digests and checks both clocks.
Use `tail -n 1 build/pilot-metal.jsonl` during a run to see its most recent
observation. An unfinished receipt records an incomplete attempt. Check
the process separately before diagnosing an interruption. Preserve the
original files and use a new stem for a separately authorized attempt.
CTest allocates a separate output directory for each smoke test.

The default check covers a short run. The two duration checks below
require a Release accelerator build and a full requested and measured
window. Each checks a single attempt. They cannot establish coverage of
other GPU families, installer quality or the rest of the release matrix.
The package payload digest covers relative file names and content hashes
before any worker removal. Archive hashes may differ across packaging runs.

### Mixed throughput investigation

The historical build comes from c890e63. The current build started at
ed6a041. Both Metal Life workers reproduced their archived pilot hashes
exactly. All three recipes were byte-identical. The second comparison
changed only the CLI binary among the seven measured programs. It uses
process exit notifications for preflight and worker completion. Both
paths still call waitpid to collect status and retain the 5 ms polling
bound for progress and timeout checks. macOS uses kqueue and Linux uses
pidfd when available. The measurement below covers macOS only.

| M1 Pro Release comparison | Historical campaigns/s | Current without journaling | Current with journaling | Paired change with journal |
|---|---:|---:|---:|---:|
| [Before](../benchmarks/receipts/e13-compare-before-m1-pro.json) | 8.76 | 7.76 | 7.84 | −10.64% |
| [After](../benchmarks/receipts/e13-compare-after-m1-pro.json) | 8.92 | 8.43 | 8.51 | −4.59% |

Each column reports a median. The last column uses within-block ratios.
Before the change three of six paired drops exceeded 10%. Afterward none
did, with changes from −7.06% to +0.26%. Median CPU Life launch and run
time with journaling fell from 60.2 to 45.2 ms. The journal write itself
took a median 0.18 ms per full cycle in both comparisons. Retain journaling
and recovery checks. The remaining mixed gap is below the investigation
threshold on this fixture. Individual operations still cost more than
their historical equivalents, especially CPU runs and report rebuilds.
These aggregate measurements cannot isolate the costs of individual
features added since c890e63.

The [diagnostic](../benchmarks/e13_compare.py) runs separate first-use
and warm-up cycles, then all six permutations of the three conditions.
Each timed condition runs three complete cycles, 18 campaigns and 18
reindexes. The same host runs CPU then Metal serially. Each campaign
must match the first frame hash maps and reindex its reports byte for
byte. The first-use observations can share caches. Each comparison
used AC power with no recorded thermal warning. No other Biosphere
tests ran during timing. Background OS activity was uncontrolled.
The two comparisons were sequential. They do not measure endurance.

To repeat on the original host and toolchain, use a fresh baseline
directory, a built current macOS Metal preset and a new output path.
The script requires the archived worker hashes. The offline test
recomputes the summaries and checks the frames against the v2 pilot.

```sh
mkdir -p build/sys27-history
git archive c890e630dfc47cede3431038e02920a3dfe7789f | tar -xf - -C build/sys27-history
cmake -S build/sys27-history -B build/sys27-base -G Ninja -DCMAKE_BUILD_TYPE=Release -DBIOSPHERE_PROBE=metal -DBUILD_TESTING=OFF
cmake --build build/sys27-base --parallel 5
python3 -B benchmarks/e13_compare.py build/sys27-base build/macos-metal build/compare.json
ctest --preset cpu-dev -R '^e13_comparison$' --no-tests=error --output-on-failure
```

## One-host cost suite

Build a Release preset with tests enabled and SDL2 development files
available at configure time. Run from a fresh output path. The first
command runs B01–B08 serially. The second rechecks the raw files without
executing the workloads. On a compatible GPU build, add `--accelerator`
with `metal`, `cuda` or `rocm` to both commands. B05 and B08 use CPU.

```sh
python3 -B benchmarks/sys27.py build/cost --run build/cpu-release --display physical
python3 -B benchmarks/sys27.py build/cost --display physical
```

The runner stops on failure. Preserve the partial directory before a
new attempt. A complete `cost.json` binds seven raw reports by SHA-256.
Verification checks the workload matrices, timing summaries, crossovers,
growth predictions, recovery digests, queue order, checkpoint cadence,
transport ledger and uneven population statistics. It also checks host
and compiler metadata and repeated worker hashes. A first collection
has no matched performance baseline. Use the individual comparisons below
for subsequent runs on the same hardware.

The [Linux workflow](../.github/workflows/cost.yml) runs on demand and
when its definition, suite runner or overhead benchmark changes on main. Its viewer uses Xvfb
and software OpenGL. Virtual presentation measures that environment only.
Shared runner load and unknown power state limit timing comparisons.
The separate E13 pilot exercises CPU recovery and short endurance.
Neither exercise supplies a physical GPU receipt.

### Linux x86_64 CPU evidence

[Run 53029181739](https://github.com/kalewicker/Biosphere/actions/runs/53029181739)
built commit `2feda3f` with GNU 13.3.0 on an AMD EPYC 9V45 runner.
The [cost index](../benchmarks/receipts/linux-x86_64/cost.json) covers
145.71 seconds across B01–B08. The relocated [E13 pilot](../benchmarks/receipts/linux-x86_64/pilot.json)
restored 20 frames and reconciled four attempts. Its two 60-second
windows recorded 4,841,728 Life steps and 582 mixed cycles (1,746 campaigns).
Peak sampled RSS rose by 139,264 bytes. The contract checks that the installed
Life worker matches the executable measured in B05 and B06 and rejects
the pilot for both release durations.

```sh
python3 -B benchmarks/sys27.py benchmarks/receipts/linux-x86_64 --display virtual
python3 -B benchmarks/e13_verify.py benchmarks/receipts/linux-x86_64/pilot.json
```

## Campaign overhead

The original §17.4 target is under 5% median runtime overhead on long
runs with instrumentation disabled. **Open.** All four bounded comparisons
exceeded 5% on the M1 Pro. The original 256-step comparison keeps even the slowest
median below one second. These measurements include startup and cannot
predict steady-state overhead for long runs.

| Workload | Minimal ms | Campaign ms | Paired overhead median (range) | Against step loop only |
|---|---:|---:|---:|---:|
| Life CPU | 614.15 | 670.01 | 8.93% (8.11–11.54%) | 10.00% |
| Life Metal | 304.79 | 440.18 | 48.09% (36.50–94.24%) | 96.77% |
| Gray–Scott CPU | 107.04 | 174.79 | 63.41% (59.66–66.28%) | 77.14% |
| Gray–Scott Metal | 154.92 | 276.15 | 79.28% (72.56–88.04%) | 243.04% |

[Raw pairs and recipes](../benchmarks/receipts/overhead-m1-pro.json)
cover two serial 496² Life grids (periodic and fixed zero) and one
352² periodic FP32 field. Both processes use the same backend factories.
The minimal process initializes the grids, advances them and hashes final
snapshots. Its inner timer covers synchronous steps and final access.
The campaign includes planning, worker launch, mandatory counts or field
checks and sampling, initial and final persistence, and reporting. Preview,
causal tracing and intermediate snapshots and checkpoints are off.

Each point records the first pair separately, warms up once, then alternates
order over six timed pairs. First launch does not imply cold OS caches.
Each percentage uses the median of individual campaign / baseline ratios
minus one. The first two columns give independent process medians.
All 48 treatment endpoints including warm-ups and first launches matched
the corresponding minimal snapshot byte hashes on the same device.
Life also matched across devices. No cross-device FP32 equality is required.

Build Release with testing enabled. Omit the accelerator for CPU only.
The output must be new. Linux CI archives the CPU comparison separately as
`linux-cpu-overhead`. The contract runs small CPU campaigns and checks
the archived ratios, pair order, treatment sets and endpoint agreement.

```sh
python3 -B benchmarks/overhead.py build/macos-metal build/overhead.json --accelerator metal
python3 -B benchmarks/overhead.py --verify benchmarks/receipts/overhead-m1-pro.json
ctest --preset macos-metal -R '^campaign_overhead$' --output-on-failure
```

[Linux CPU measurements](../benchmarks/receipts/overhead-linux-epyc7763.json)
from [run 53101786977](https://github.com/kalewicker/Biosphere/actions/runs/53101786977)
at `3fc39ff` show 10.02% median paired overhead for Life and 22.87% for
Gray–Scott at 256 steps. This EPYC 7763 runner differs from the EPYC 9V45
host above. These field timings predate the validation optimization.

### Long Life campaigns

The [extended Life profile](../protocols/life-v1.md) allows 4,096 ticks
with sparse snapshots. The [M1 Pro measurement](../benchmarks/receipts/long-life-m1-pro.json)
kept the original grids, initial cells, boundary treatments, backend
factories, per-tick counts and endpoint-only persistence schedule. Each
pair now covers 2,015,363,072 cell updates per process. All 32 campaign
endpoints matched their minimal processes, including first use and warm-up.
CPU and Metal also agreed across devices.

| Backend | Minimal s | Campaign s | Paired overhead median (range) | Against step loop only |
|---|---:|---:|---:|---:|
| CPU | 10.075 | 10.270 | 3.72% (−5.44% to 30.53%) | 3.80% |
| Metal | 3.436 | 3.733 | 3.87% (−4.51% to 24.42%) | 5.76% |

Both process medians for paired overhead fall below 5%. The Metal
comparison against the inner loop exceeds 5%. Concurrent local work
and the wide spread limit interpretation. Longer runs are consistent
with amortizing fixed costs, but these measurements do not isolate
startup. Repeat on a dedicated host and cover other engines before
closing the product target.

```sh
python3 -B benchmarks/overhead.py build/macos-metal build/long-life.json --long-life --accelerator metal
python3 -B benchmarks/overhead.py --verify benchmarks/receipts/long-life-m1-pro.json
ctest --preset macos-metal -R '^(campaign_overhead|checkpoint_grids)$' --output-on-failure
```

### Long Gray–Scott campaigns

The [4,096-step measurement](../benchmarks/receipts/long-field-m1-pro.json)
uses a 352² periodic field with the same central perturbation, rates,
endpoint persistence and timing protocol as the 256-step comparison.
The first attempt failed because the launcher applied a 64 KiB evidence
limit to a full field trace. After increasing the [native field evidence
budget](../protocols/gray-scott-v1.md), a new run completed all pairs.
All 16 campaign endpoints, including first launch and warm-up, matched
the minimal loop on their respective devices. This checks same-backend
agreement. It does not establish FP32 accuracy over the full trajectory.

| Backend | Minimal s | Campaign s | Paired overhead median (range) | Against step loop only |
|---|---:|---:|---:|---:|
| CPU | 1.584 | 1.855 | 17.22% (16.35% to 17.39%) | 17.87% |
| Metal | 1.268 | 1.507 | 18.17% (−7.72% to 34.19%) | 24.88% |

Both medians exceed 5%. The longer horizon alone leaves substantial
overhead. The timings include mandatory finite checks, center sampling,
storage pressure checks and reporting. They cannot attribute costs to
individual operations. Metal timing varied widely.

```sh
python3 -B benchmarks/overhead.py build/macos-metal build/long-field.json --long-field --accelerator metal
python3 -B benchmarks/overhead.py --verify benchmarks/receipts/long-field-m1-pro.json
ctest --preset macos-metal -R '^(campaign_overhead|checkpoint_grids|long_field_metal|hardware_receipts)$' --output-on-failure
```

### Field timing and report reconstruction

The [instrumented diagnostic](../benchmarks/receipts/field-timing-m1-pro.json)
used the same 352², 4,096-step workload before the reporting changes.
Setting `BIOSPHERE_FIELD_TIMING=1` adds worker timings to stderr. The
benchmark reads that log and the writer meter. Each row below gives
independent medians in milliseconds across six timed campaigns.

| Backend | Advance | Finite checks | Sampling | Storage checks | Persistence | Other metered time | Outside meter |
|---|---:|---:|---:|---:|---:|---:|---:|
| CPU | 1571.84 | 60.91 | 0.74 | 12.54 | 13.74 | 1.03 | 185.04 |
| Metal | 1038.96 | 77.87 | 0.85 | 15.85 | 14.60 | 51.27 | 255.34 |

Advance includes synchronous device completion. Persistence covers the
worker's snapshot and checkpoint branches. Other metered time includes
backend initialization and timing overhead. Time outside the meter includes
launch, final evidence publication, reconciliation, indexing and reports.
The raw phase values are nanoseconds. The summary converts them to
milliseconds. Instrumented trials receive no product pass/fail score.

The catalog now discovers sparse checkpoint manifests in one bounded
directory scan with a fallback to direct generation checks. It validates
each candidate in generation order. Segment publication reuses 64 row
objects and avoids repeated column lookups. Both formats are still
published and read back.

The [reconstruction comparison](../benchmarks/receipts/reindex-field-m1-pro.json)
ran the CLI from `ed5de83` and the updated CLI on fresh copies of the same
recorded study and runs. Only the reindex command was timed. All 28
rebuilds reproduced all reports and 260 segment files byte for byte.
After first use and warm-up, 12 alternating pairs gave median times of
181.58 ms and 128.38 ms. The paired median reduction was 28.99% (range
25.79–34.51%). The comparison ran on the same Mac, though the CPU model
query returned unknown in this receipt.

The [uninstrumented rerun](../benchmarks/receipts/long-field-segments-m1-pro.json)
measured 13.72% CPU overhead (10.90–14.47%) and 20.15% Metal overhead
(−11.94–40.94%). Endpoints matched the earlier run. Both remain above
the 5% target. These separate runs cannot establish a change in Metal
throughput. The paired reconstruction result applies only to reindexing.

```sh
python3 -B benchmarks/overhead.py build/macos-metal build/field-timing.json --accelerator metal --field-timing
python3 -B benchmarks/reindex_compare.py build/baseline build/macos-metal build/reindex.json
python3 -B benchmarks/overhead.py build/macos-metal build/field-rerun.json --accelerator metal --long-field
```

### Field reconstruction and timing correction

A second comparison used `acfb195` as the baseline. Grid indexing now
reuses the traces verified during summarization, checks their run IDs
and compares checkpoint lists and sample commitments against those traces.
The sample boundary check already decodes the full checkpoint, so only
legacy formats without a validating decoder need a separate pass. SQLite
receives stream headers separately from the full-precision sample rows.
For long fields, at most one helper writes the second channel while the
first is published. Descriptors retain U then V order. Both channels
require readback before indexing.

The [first comparison](../benchmarks/receipts/reindex-poll-m1-pro.json)
returned a paired median change of +0.71%. The timed Python wait with
stdout discarded polled for exit with delays up to 50 ms. Both arms
clustered near 129 ms. This limits the precision of that run and of the
earlier 28.99% reconstruction estimate. The v2 harness drains a pipe
through EOF before waiting for exit. The timeout, alternating order,
first pair and warm-up exclusions are unchanged. Each comparison starts
from its own recorded campaign.

With the same two CLI binaries, the [v2 comparison](../benchmarks/receipts/reindex-pipe-m1-pro.json)
measured 117.38 ms baseline and 81.16 ms updated medians across 12 pairs
on the M1 Pro. The paired median reduction was **30.24%** (25.78–39.90%).
All 28 reconstructions matched the recorded reports and 260 segment files
byte for byte. Each also matched the SQLite schema and ordered table
contents and passed foreign key checks. Validation ran outside the timed
interval. The digest excludes physical SQLite page and WAL layout.

The separate [4,096-step campaign rerun](../benchmarks/receipts/long-field-rebuild-m1-pro.json)
matched the original endpoints. Paired overhead medians were **11.52%**
on CPU (10.72–15.65%) and **11.20%** on Metal (−14.86–50.66%).
Both exceed the 5% target. These measurements compare each campaign
with its adjacent minimal loop. They cannot attribute a change in
end-to-end performance to a particular revision.

```sh
python3 -B benchmarks/reindex_compare.py build/baseline build/macos-metal build/reindex-v2.json
python3 -B benchmarks/overhead.py --verify benchmarks/receipts/long-field-rebuild-m1-pro.json
ctest --preset macos-metal -R '^(indexed_segments|campaign_overhead|checkpoint_grids|long_field_metal)$' --output-on-failure
```

### Overlapping field segment publication and indexing

For fields with a horizon of at least 1,024 steps, SQLite can prepare the
catalog while the two channel writers publish and read back immutable pages.
The writers read sealed observations and return their descriptors in channel
order. The transaction waits for both writers before inserting descriptors
and committing. If the last page is corrupt, the previous SQLite catalog
and reports survive. The indexed segment test checks rollback with a marker
index, removes the damaged page and verifies successful reconstruction.

Two local comparisons used the same baseline CLI from `2d359b1` on the
M1 Pro. Each used a separate recorded 4,096-step field campaign and the v2
alternating reconstruction protocol. All 28 builds in each comparison
matched the reports, 260 segment files and logical SQLite contents.

| Candidate | Baseline median | Candidate median | Paired change, median (range) |
|---|---:|---:|---:|
| [Four page writers](../benchmarks/receipts/reindex-split-m1-pro.json) | 84.24 ms | 80.19 ms | −4.49% (−14.87 to +0.22%) |
| [Two writers with concurrent indexing](../benchmarks/receipts/reindex-overlap-m1-pro.json) | 83.52 ms | 77.98 ms | −6.75% (−11.86 to −0.16%) |

The four-writer prototype split each channel at the midpoint in whole pages.
Only the concurrent indexing version shipped. It used fewer writers and
reduced reconstruction time in all 12 timed pairs.

The [separate full campaign comparison](../benchmarks/receipts/long-field-overlap-m1-pro.json)
matched the original final snapshots. Median process overhead measured
11.07% on CPU (5.30–14.32%) and 18.90% on Metal (−15.67–49.54%).
Both exceed the 5% target. The wide spread on Metal limits comparisons
between revisions.

### Gray–Scott validation cost

The M1 Pro [worker comparison](../benchmarks/receipts/field-compare-m1-pro.json)
holds the CLI, minimal loop, recipe and device fixed. It swaps the field
worker from `3fc39ff` with the updated worker. Both validate every FP32
channel at initialization and after every step. The new worker reduces
the largest unsigned magnitude encoding across both channels. A nonfinite
result triggers a row-major scan to locate the first failure before
committing the step. No floating-point optimizations that assume finite
inputs are needed.

| Backend | Paired campaign time change, median (range) | Baseline overhead | Updated overhead |
|---|---:|---:|---:|
| CPU | −7.58% (−11.44% to −0.63%) | 65.47% | 51.05% |
| Metal | −7.29% (−28.28% to −1.10%) | 90.33% | 70.61% |

Each backend ran a first pair, a warm-up pair and 12 measured pairs
at 352² for 256 steps. Worker order alternated each pair and the order
of campaign versus minimal loop reversed every two pairs. All 56 campaign
endpoints agreed with their corresponding minimal loops. The change column
compares campaign times directly. The overhead columns use each campaign's
adjacent minimal process as denominator. Individual ratios varied widely.
Both medians remain above the product target. This comparison measures
the worker change on this host only.

Build both revisions with the same Release preset and testing enabled.
Use the current script with the older build first.

```sh
python3 -B benchmarks/field_compare.py build/field-3fc39ff build/macos-metal build/field-comparison.json --accelerator metal
ctest --preset macos-metal -R '^(field_finite|field_cpu|field_metal|campaign_overhead)$' --output-on-failure
```

### Contiguous field validation

The host now scans adjacent FP32 words directly. Both channels use the
same unsigned magnitude test. Reading through a byte span with fixed-size
copies avoids aliasing and lets the compiler load vectors without first
separating U and V. The scalar failure path still reports the first bad
cell in row order, with U checked before V. A failed step publishes no
new snapshot.

The [M1 Pro validation comparison](../benchmarks/receipts/field-validation-m1-pro.json)
used workers from `32a4d79` and the updated build under the same CLI and
minimal loop. Each backend ran a cold pair, a warm-up pair and 12 measured
pairs with alternating worker order. Each campaign checked initialization
and 4,096 steps on a 352² grid. Every final snapshot matched the minimal
loop on its device.

| Host validation time | Baseline median | Updated median | Paired change, median (range) |
|---|---:|---:|---:|
| CPU worker | 60.68 ms | 48.75 ms | −19.74% (−24.38 to −18.71%) |
| Metal worker | 79.57 ms | 80.81 ms | +1.12% (−14.88 to +23.56%) |

The CPU reduction held across all measured pairs. The Metal timings
show no consistent gain. Worker timers were enabled for this comparison,
so it does not score the product overhead target.

In the [separate uninstrumented run](../benchmarks/receipts/long-field-words-m1-pro.json),
median paired campaign overhead was 10.49% on CPU (9.70–11.12%) and
21.09% on Metal (16.97–27.08%). Both remain above 5%. These measurements
compare each campaign to its adjacent minimal loop and cannot isolate
the effect of the scan on overall runtime.

```sh
python3 -B benchmarks/field_compare.py build/field-32a4d79 build/macos-metal build/validation.json --accelerator metal --validation-timing
python3 -B benchmarks/overhead.py build/macos-metal build/field-words.json --accelerator metal --long-field
ctest --preset macos-metal -R '^(field_finite|checkpoint_grids|long_field_metal|campaign_overhead)$' --output-on-failure
```

### Metal field validation and campaign startup

The [Metal worker comparison](../benchmarks/receipts/metal-checked-m1-pro.json)
used the same CLI with the field worker from `fe765ec` and the updated
worker. Both ran 352² for 4,096 steps on the M1 Pro. The [checked kernel](../protocols/gray-scott-v1.md)
records the earliest invalid FP32 word in the update dispatch. The timing
therefore includes both advance and validation. Comparing only the host
check would omit the GPU work.

After a cold pair and a warm-up pair, the 12 alternating pairs had
median combined times of 1,147.31 ms and 1,046.13 ms. The median paired
reduction was **8.97%** (3.05–13.53%). Each final grid matched its
minimal loop. The [uninstrumented campaign comparison](../benchmarks/receipts/long-field-checked-m1-pro.json)
measured 9.68% CPU overhead (8.56–10.63%) and 14.55% Metal overhead
(10.22–18.49%). Both exceed 5%.

POSIX preflight hashes the binary while its worker initializes.
Campaign creation independently rechecks the selected binary. Probes
and workers use `posix_spawn`. Workers inherit the campaign lease, have
their own process group and keep separate output logs. Live adapters
inherit only the worker end of their control socket.

The [startup comparison](../benchmarks/receipts/startup-m1-pro.json)
changed only the CLI and used identical workers from `fe765ec` in both
arms. Each pair timed a fresh plan and then a separate eight-step 16²
campaign, including its own preflight and reports. Every pair matched
placement and endpoint hashes. These are elapsed process times, so
the short campaign includes work beyond startup.

| Backend | Plan median, old → new | Paired change | Short campaign median, old → new | Paired change |
|---|---:|---:|---:|---:|
| CPU | 9.10 → 8.22 ms | −8.90% | 24.72 → 23.37 ms | −4.92% |
| Metal | 57.28 → 56.31 ms | −1.81% | 125.64 → 123.69 ms | −1.87% |

The order alternated across 12 measured pairs after two excluded pairs.
Some individual launches were slower. These results apply to this host.

```sh
python3 -B benchmarks/startup.py build/fe765ec build/macos-metal build/startup.json --accelerator metal
python3 -B benchmarks/field_compare.py build/fe765ec build/macos-metal build/checked.json --accelerator metal --device-validation
python3 -B benchmarks/overhead.py build/macos-metal build/long-checked.json --long-field --accelerator metal
ctest --preset macos-metal -R '^(metal_field_validation|long_field_metal|placement_metal|campaign_overhead)$' --output-on-failure
```

### Reusing Metal preflight and verified observations

The [M1 Pro startup comparison](../benchmarks/receipts/prepared-startup-m1-pro.json)
ran the CLI from `19917f0` and the updated CLI with identical updated workers.
Each arm timed a standalone plan and a separate eight-step 16² Gray–Scott
campaign. Only the updated CLI used the [Metal handoff](devices.md#metal-preflight-reuse).
All placement and final snapshot hashes agreed across arms on each backend.
The first two pairs were excluded, followed by 12 alternating measured pairs.

| Backend | Plan median, old → new | Full short campaign median, old → new | Paired campaign time change (range) |
|---|---:|---:|---:|
| Metal | 67.34 → 67.61 ms | 147.64 → 87.66 ms | −41.73% (−45.45 to −30.18%) |
| CPU | 8.71 → 8.79 ms | 24.51 → 24.92 ms | +1.55% (−6.77 to +9.51%) |

The Metal campaign improved in every measured pair. CPU showed no consistent
gain. This comparison measures the complete short command, including reporting.

For completed traces, reconstruction now reuses the full sample sequence after
checking every committed prefix, exact terminal coverage and the manifest file
digest. Interrupted attempts still decode the last valid manifest. The
[reconstruction comparison](../benchmarks/receipts/reindex-prepared-m1-pro.json)
gave 84.88 ms and 81.33 ms medians. The paired change was −4.03% (−17.70 to
+2.26%). All 28 reconstructions matched reports, segments and logical SQLite
contents.

The [separate 4,096-step campaign run](../benchmarks/receipts/long-field-prepared-m1-pro.json)
measured median overhead of 10.49% on CPU (7.43–17.24%) and 13.68% on Metal
(4.28–18.72%). Both remain above 5%. These figures compare campaigns with
their adjacent minimal loops. They do not isolate the handoff effect.

```sh
python3 -B benchmarks/startup.py build/19917f0 build/macos-metal build/prepared.json --accelerator metal --prepared
python3 -B benchmarks/reindex_compare.py build/19917f0 build/macos-metal build/prepared-index.json
python3 -B benchmarks/overhead.py build/macos-metal build/prepared-long.json --long-field --accelerator metal
ctest --preset macos-metal -R '^(prepared_metal|placement_metal|long_field_metal|campaign_overhead)$' --output-on-failure
```

## SYS27 grid benchmarks

The [B01 and B02 receipt](../benchmarks/receipts/grids-m1-pro.json)
records the first M1 Pro baseline. It took 20.13 seconds on AC power.
macOS reported no recorded thermal warning. Dynamic clock frequencies
were unavailable. All 12 points passed. There is no prior matched
baseline for a regression decision.

| Workload | CPU M updates/s | Metal M updates/s | Metal / CPU | CPU / Metal preview overhead |
|---|---:|---:|---:|---:|
| Life 127 × 131 | 211.07 | 70.44 | 0.33× | +0.78% / +1.59% |
| Life 1024² | 197.69 | 1345.63 | 6.81× | +1.58% / −1.93% |
| Life 4096² | 201.58 | 3653.41 | 18.12× | +1.18% / +19.30% |
| Gray–Scott 512² | 278.61 | 617.28 | 2.22× | — |
| Gray–Scott 2048² | 320.59 | 2701.48 | 8.43× | — |
| Gray–Scott 4096² | 319.06 | 2940.91 | 9.22× | — |

The headless Life lead switched between 127 × 131 and 1024².
Metal led at every measured field size. These observations apply to
this scalar CPU implementation and this GPU. Timing noise can produce
negative paired overhead. The data do not establish a preview speedup.

Run the [driver](../benchmarks/grids.py) with fresh Release Ninja
binaries and a new output path. Omit the accelerator for CPU alone.
Use the same physical machine and power conditions for comparisons.

```sh
cmake --preset macos-metal
cmake --build --preset macos-metal
python3 benchmarks/grids.py build/macos-metal build/grids-repeat.json --accelerator metal \
  --baseline benchmarks/receipts/grids-m1-pro.json
```

A median throughput drop over 10% in headless or preview mode produces a
nonzero exit after saving the report. Repeat under controlled conditions
and investigate any reproducible loss before release. Record the cause
and any accepted tradeoff. An interrupted or failed matrix cannot serve
as a complete baseline.

The [worker harness](../apps/cli/grid_benchmark.hpp) exercises fixed
native backend sizes without campaign I/O. Normal campaign limits still
apply, including the 1024² field limit. Each process records first setup
and one cold step separately, warms each mode, then runs six repetitions
of eight synchronous steps from fresh identical state. The receipt
includes process wall time, all repetitions, medians and extrema.
Setup and validation fall outside the step timings. Square grids repeat
a 32² periodic tile. The odd grid uses its entire torus.

- **B01** records launch through completion for every dispatch, including
  device waits. Median headless CPU / Metal times were 78.8 / 233.0,
  5279.4 / 772.6 and 83180.5 / 3618.4 microseconds in ascending size.
  Preview copies the entire grid into alternating host pages every step.
  The order of headless and preview runs reverses each pair. This measures
  frame capture only. Enqueue-only latency and interactive rendering
  remain unmeasured. The worker checks every final byte, the live count
  and both retained preview frames against an independent Life update.
- **B02** compares both float32 channels at every final site with a
  float64 stencil. The largest absolute error was 1.008 × 10⁻⁷ and
  the largest fraction of the bound was 1.21% using 2 × 10⁻⁶ plus
  2 × 10⁻⁵ times the reference magnitude. Effective traffic counts
  one read and one write per site, 16 bytes total. Metal reached
  9.88, 43.22 and 47.05 GB/s by this convention. This is a logical
  rate, independent of cache behavior. Peak backend grid storage is
  calculated from the two resident buffers, 4, 64 and 256 MiB on
  CPU and Metal. CUDA and ROCm additionally stage one full grid and
  include readback per step. These figures exclude input fixtures,
  reference data, allocator and driver overhead.

SYS27 remains open for additional physical hosts, regression
review and candidate endurance.

## SYS27 ordered rewrites

The [B03 receipt](../benchmarks/receipts/rewrites-m1-pro.json)
records 12 points on the M1 Pro in 12.27 seconds on AC power.
All decisions and resulting edges matched the expected values.
The table gives median rates in millions per second. Each pair of
numbers shows CPU first and Metal second.

| Join pattern | Edges | Candidates/s (M) | Committed/s (M) | Metal / CPU |
|---|---:|---:|---:|---:|
| Regular | 10,000 | 5.616 / 2.562 | 2.808 / 1.281 | 0.46× |
| Regular | 100,000 | 4.031 / 3.562 | 2.015 / 1.781 | 0.88× |
| Regular | 1,000,000 | 3.009 / 2.956 | 1.504 / 1.478 | 0.98× |
| Skewed | 10,000 | 6.163 / 2.877 | 1.183 / 0.552 | 0.47× |
| Skewed | 100,000 | 4.254 / 3.549 | 0.817 / 0.681 | 0.83× |
| Skewed | 1,000,000 | 3.156 / 2.919 | 0.606 / 0.560 | 0.93× |

There was no measured crossover. The CPU led on median throughput
at all six sizes and patterns. The small gap at one million regular
edges is within the trial spread. This is the first matched baseline.
Use a fresh output path to compare a later build on the same host.

```sh
python3 benchmarks/grids.py build/macos-metal build/rewrites-repeat.json \
  --accelerator metal --rewrites --baseline benchmarks/receipts/rewrites-m1-pro.json
```

A [repeat on the same M1 Pro](../benchmarks/receipts/rewrites-regression-m1-pro.json)
raised no 10% regression alerts across the 12 scalar and Metal points.
Separate [one-thread](../benchmarks/receipts/rewrites-serial-m1-pro.json)
and [four-thread](../benchmarks/receipts/rewrites-four-m1-pro.json) CPU runs
used the same executable. Median committed rewrites per second increased
by the following factors.

| Join pattern | 10,000 edges | 100,000 edges | 1,000,000 edges |
|---|---:|---:|---:|
| Regular | 3.21× | 2.89× | 3.06× |
| Skewed | 2.44× | 2.78× | 3.03× |

The single-thread sweep ran first. These ratios cover sparse batches only.
They exclude team creation and do not estimate dense campaign or H2 growth
speedups. Baseline checks require matching thread settings.

```sh
python3 benchmarks/grids.py build/macos-metal build/one.json --rewrites --cpu-threads 1
python3 benchmarks/grids.py build/macos-metal build/four.json --rewrites --cpu-threads 4
```

Each [fixture](../apps/cli/rewrite_benchmark.hpp) uses independent
100-edge blocks. Regular blocks have 25 groups of two incoming
and two outgoing edges. Skewed blocks have one 1-by-63 hub and
nine 2-by-2 groups. Every join satisfies the predicate. Only the
diagonal pairs win in each group. Regular blocks commit 50 of 100
matches (50% conflict), skewed blocks 19 of 99 (80.81% conflict).
These workloads exercise two parallel claim rounds. Longer dependency
chains and concentrated hubs have separate correctness tests.

A point consists of a cold batch, one warm-up and six timed batches.
Every timed batch includes construction of the host join, matching,
arbitration and applying the swaps. Metal also includes packing,
upload, all dispatch waits and readback. Backend setup and full result
checks are separate. The paired rate comparison and 10% regression
gate use committed rewrites per second.

Peak scratch excludes caller input and returned edges, pairs and
marks. It counts the sort index on CPU (4 bytes per edge) and both
host and device work buffers on Metal (about 120 bytes per regular
edge or 119.6 per skewed edge). With results included, the regular
million-edge batch requires 29,000,000 CPU or 148,000,008 Metal
payload bytes. These sizes follow from simultaneously live array
lengths and exclude allocator, stack and driver overhead.

The [sparse path](../protocols/hypergraph-v1.md#sparse-ordered-rewrites)
is currently available through the backend API and benchmark worker.
Campaign limits remain unchanged. Device-side join construction,
tiled execution, planner cost estimates and CUDA/ROCm measurements
remain open.

## SYS27 bounded growth

The [B04 receipt](../benchmarks/receipts/growth-m1-pro.json) covers
H2 doubling on CPU and Metal and [SUB10](recursive.md) recursive
growth on CPU. The M1 Pro was on AC power and reported no recorded
thermal warning. Clock frequencies were unavailable. The matrix took
20.31 seconds. Each point includes a cold run, a separate warm-up and
six timed repetitions in fresh processes. All 72 forecasts matched
generation, stop reason, live count, payload and checkpoint size.
Every child matched a fresh uninterrupted reference. H2 matched
across backends, including the ordered event-derived birth IDs.

| Growth | Backend | Cap | Live count | Peak live bytes | Plan ms | Grow ms | Recover ms |
|---|---|---:|---:|---:|---:|---:|---:|
| H2 | CPU | 20 | 16 | 768 | 13.57 | 39.34 | 43.47 |
| H2 | Metal | 20 | 16 | 768 | 65.40 | 145.42 | 141.14 |
| H2 | CPU | 300 | 256 | 12,288 | 12.91 | 52.20 | 70.53 |
| H2 | Metal | 300 | 256 | 12,288 | 69.01 | 166.52 | 177.18 |
| H2 | CPU | 2,048 | 2,048 | 98,304 | 13.42 | 158.63 | 315.84 |
| H2 | Metal | 2,048 | 2,048 | 98,304 | 71.58 | 271.95 | 438.94 |
| Recursive | CPU | 20 | 17 | 544 | 4.45 | 5.67 | 6.24 |
| Recursive | CPU | 300 | 257 | 8,224 | 4.03 | 5.78 | 5.90 |
| Recursive | CPU | 2,048 | 1,025 | 32,800 | 4.10 | 5.33 | 5.81 |

Times are medians. The receipt preserves every process duration and
the minimum and maximum. Plan runs the CLI forecast. Grow stops before
an unaffordable generation. Recover starts a new process, verifies and
restores the saved state, advances exactly one generation under a larger
cap and publishes the child. H2 includes campaign accounting and worker
placement. Recursive runs use a standalone CPU executable command.
Compare backends within the same workload. H2 showed no crossover.
These timings include process and filesystem overhead.

Peak live bytes count committed state at the largest complete generation
before the stop. H2 counts a 16-byte triple record with ID plus the 32
ASCII bytes of its birth ID. Its checkpoint byte count covers the binary
file alone. Recursive growth counts 32-byte arena rows. The metric
excludes scratch, checkpoints, allocator overhead, device copies and
process RSS. The receipt also records the recursive workspace forecasts.

Run the [driver](../benchmarks/growth.py) in an otherwise idle Release
build. This is a first baseline. A later matched run flags a median
latency increase over 10% for investigation.

```sh
python3 -B benchmarks/growth.py build/macos-metal build/growth-repeat.json \
  --accelerator metal --baseline benchmarks/receipts/growth-m1-pro.json
```

## SYS27 short trial queues

[B05](../benchmarks/batch.py) compares a Level 1
[external executable](../benchmarks/batch_life.cpp) and the native CPU
Life worker. Both call the same scalar backend. Each campaign runs 500
seed pairs, alternating periodic and fixed-zero boundaries on an 11 × 9
grid for 12 updates. Seeds identify repetitions of deterministic work.
An independent Python oracle checks all 13 count observations and the
final endpoint for each trial. The periodic glider retains five cells.
The fixed-zero count drops to four, then three, then stabilizes at four.

The [M1 Pro receipt](../benchmarks/receipts/batch-m1-pro.json) preserves
a first campaign, a warm-up and six timed repetitions per profile.
Campaign order alternates each round. Timings cover fresh processes.
Validation and deletion of the disposable campaigns are outside the
individual campaign timers. The overall matrix clock includes both.

All 16,000 trials completed without retries. The table gives
medians across six measured campaigns on the M1 Pro, on AC power.
The full matrix took 171.70 seconds. macOS reported no recorded
thermal warning. Clock frequencies were unavailable.

| Path | Trials/min (range) | Scheduling per trial | Wall time | Retained bytes | Files |
|---|---:|---:|---:|---:|---:|
| External | 7,441 (7,424–7,501) | 0.815 ms | 8.063 s | 7,921,995 | 9,008 |
| Native | 5,497 (5,321–5,679) | 1.239 ms | 10.916 s | 23,681,448 | 14,010 |

Both paths completed 500 trials per arm in every campaign. The largest
dispatch count difference at any point was one. Native runs retained
about three times as many bytes. The single 1,000-job size does not
establish a crossover.

Each queue uses one worker slot and a fresh process per trial. In
`rows` each triple contains a signed seed (positive for periodic and
negative for fixed-zero), dispatch offset and service duration, both
in nanoseconds. Dispatch offsets begin at the serial queue loop.
Service covers the launch call including process setup, worker I/O,
coordinator polling, wait and result collection. Scheduling time sums
the interval before the first launch and the gaps between service
intervals. This includes attempt preparation, journal writes and
verification between jobs. The remaining wall time includes CLI startup,
planning, the last attempt's bookkeeping, cataloging and reports.

Output volume sums retained file lengths after each run. It excludes
temporary reservations, filesystem allocation overhead and deleted
writes. Native runs publish checkpoints, measurement segments and
paired comparisons in addition to the counts. The differences describe
these complete execution paths. They do not isolate process launch cost.

The [queue order](recipes.md#interleave-treatments-by-seed) bounds
the difference in cumulative dispatches by one for these two arms.
The receipt also reports the distribution of launch gaps within pairs.
Periodic always goes first. Equal dispatch counts do not establish equal
CPU time or fairness under retries, competing campaigns or parallel
workers.

Use a Release Ninja build with testing enabled. A matched repeat flags
a median throughput loss above 10% for investigation. The first baseline
has no prior comparison.

```sh
cmake --build --preset macos-metal --target biosphere batch-life
python3 -B benchmarks/batch.py build/macos-metal build/batch-repeat.json \
  --baseline benchmarks/receipts/batch-m1-pro.json
```

## SYS27 checkpoint cadence

[B06](../benchmarks/cadence.py) runs 4,096 synchronous Life steps on a
127 × 131 periodic grid with a glider and a beacon. The benchmark worker
retains every scheduled checkpoint. Ordinary campaign admission and the
256-step recovery scan are unchanged. Each mode has a first process,
a warm-up and six measured processes in all six orders. The first two
rows per mode are excluded from these medians. Every process initializes
its own backend. Filesystem and device caches may persist.

| M1 Pro | Every (ticks) | Ticks/s | Paired loss | Bytes retained | Pause (ms) | Restore (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| CPU | Off | 12,506 | — | 0 | — | — |
| CPU | 128 | 11,703 | 6.2% | 749,945 | 0.643 | 0.312 |
| CPU | 8 | 6,703 | 46.3% | 11,906,935 | 0.531 | 0.296 |
| Metal | Off | 4,380 | — | 0 | — | — |
| Metal | 128 | 4,876 | −10.2% | 749,945 | 0.720 | 61.958 |
| Metal | 8 | 3,938 | 9.8% | 11,906,935 | 0.510 | 48.255 |

The [raw receipt](../benchmarks/receipts/cadence-m1-pro.json) records
per-run rates through elapsed times, individual pauses and ranges.
Throughput covers stepping, counting every tick and scheduled publication.
Loss compares rates within each repetition before taking the median.
Metal periodic runs exceeded the off rate in all six pairs despite positive
pause durations. Repeat with device clock and scheduling telemetry before
attributing a speedup to checkpointing. CPU periodic losses ranged from
−8.4% to 7.6%. Frequent writes reduced throughput in every pair on both
backends. The longest CPU pause was 16.8 ms.

Pause includes readback, encoding, validation, the full measurement prefix
and synchronous publication of both files. Bytes sum file lengths for
32 or 512 generations, excluding allocation overhead. Restore times cover
loading and checking tick 2,048 in a fresh process, decoding, rebuilding
the backend and reading its population. Process launch and subsequent
replay are timed separately from restore. A sparse Python oracle checks
every retained frame and population prefix, plus final state and complete
population history on both uninterrupted and resumed paths.

Repeat on the same host and storage with a Release Ninja build. The first
receipt establishes a baseline. A matched comparison flags median throughput
declines or pause or restore increases above 10% for investigation.

```sh
python3 -B benchmarks/cadence.py build/macos-metal build/cadence-repeat.json \
  --accelerator metal --baseline benchmarks/receipts/cadence-m1-pro.json
```

## SYS27 field and particle transport

[B07](../benchmarks/coupled.py) runs 180 exchanges of a closed
128 × 128 FP32 resource field and 256 [FP64 particles](particles.md).
The field uses the periodic Gray–Scott stencil in its diffusion-only
limit with zero V, feed and kill. Each exchange advances the particles
twice and the field once. Each particle deposits its previous load at
its new position. Particles occupying the same unit square then split
available U equally up to 0.75 units each. Settlement orders requests
by stable ID and publishes a single replacement world. A failed proposal
leaves the host state intact. The next attempt reloads the field from it.

The [M1 Pro receipt](../benchmarks/receipts/coupled-m1-pro.json) contains
one first run, one warm-up and six timed runs per mode and field backend,
alternating which mode goes first. Every run starts a fresh process.
Particles and settlement use CPU in both cases. SDL2 reported Metal for
both live windows. Each viewer measurement covers 1,080 timed frames.

| Field backend | Headless ms/exchange | Viewed ms/exchange | Frame median ms | Frame p95 ms | Frame p99 ms | Max absolute stock drift |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| CPU | 0.839 | 16.597 | 14.570 | 15.774 | 21.700 | 5.50e-5 |
| Metal | 1.113 | 16.388 | 14.066 | 15.484 | 16.176 | 5.40e-5 |

Exchange time includes trajectory hashing and diagnostics. Raw compute
times isolate motion, field input, synchronized update, readback and
settlement. Each exchange copies 131,072 bytes into the field backend
and the same amount back. Metal uses shared buffers, so those logical
copies do not establish bus traffic. The live path additionally uploads
a 65,536-byte texture and draws 256 markers. Frame latency measures the
interval from committed state through the return of SDL_RenderPresent,
including event handling and vsync waits. Physical scanout is unmeasured.
The viewer blocks each step by design. This explains why these timings
cannot predict asynchronous preview overhead.

Of 8,192 starting units, the maximum absolute transfer residual was
3.73e-8. There were 256 positive withdrawals at the first exchange,
then 256 deposits and 256 withdrawals per exchange. The first exchange
had 97 cells with competing requests exceeding supply. Total drift
includes FP32 diffusion and settlement rounding. Runs fail above 0.01
total drift or 0.0001 local settlement error.

All runs within a backend matched at every exchange by state digest
and ledger. The receipt retains one common ledger per backend and raw
timings for every repetition. CPU and Metal digests differed. The
[FP64 check](../tests/contract/transport_reference.cpp) recomputes
diffusion and clearing along the measured particle path, checking every
cell and load at every exchange against a 1e-5 absolute bound. Maximum
errors were below 1.78e-7 for the field and 3.21e-8 for cargo. These
reference checks ran separately after the baseline timing interval.

Build with testing enabled and SDL2 discoverable by CMake. The live
benchmark requires an accelerated renderer with vsync. The [viewer
guide](viewer.md#live-transport-window) includes single-run commands.
A matched repeat flags increases above 10% in median exchange time,
median compute time or p95 frame latency. Use the same display settings
and host for comparisons.

```sh
cmake --preset macos-metal
cmake --build --preset macos-metal --parallel 4
python3 -B benchmarks/coupled.py build/macos-metal build/b07-repeat.json \
  --accelerator metal --baseline benchmarks/receipts/coupled-m1-pro.json
```

## SYS27 uneven workloads

[B08](../benchmarks/uneven.py) compares a single CPU worker with four
workers assigned contiguous blocks or round-robin stripes. The first
256 of 1,025 instances have heavier work. Every instance emits the same
256-symbol sequence across schedules. The [native workload](../benchmarks/uneven.cpp)
includes thread creation, execution, output collection and joining.
Setup, correctness checks and process wall time are recorded separately.

- Each [VM](substrates.md#sub08-copy-and-commit) receives a bit, applies
  124 or two XOR instructions and emits a message. A jump begins the
  next iteration. The 128-instruction quantum includes the jump. Event
  identity and message handling are included in elapsed time.
- Each [frozen neural model](substrates.md#sub09-sparse-recurrence) has
  64 or one source feeding a linear readout with delay two. One step
  sets source activity. Three additional steps drain the final cues.
  Each update visits every incoming edge once.

A Python oracle constructs the expected 262,400 output bytes per run.
All 96 processes across the [baseline](../benchmarks/receipts/uneven-m1-pro.json)
and [repeat](../benchmarks/receipts/uneven-repeat-m1-pro.json) matched
the sequence digest and every symbol. This tests execution accuracy on
a fixed echo task. It gives no evidence of learned recall.

Each receipt separates the first process and a warm-up from six timed
repetitions covering every order of the three schedules. The table
reports repeat medians on an Apple M1 Pro. Imbalance divides the largest
per-worker value by its mean. Work counts instructions or incoming edge
visits. Worker time measures the execution loop on each thread.

| Model | Assignment | Million work units/s | Paired speedup | Work imbalance | Time imbalance |
| --- | --- | ---: | ---: | ---: | ---: |
| VM | Serial | 28.70 | 1.00 | 1.00 | 1.00 |
| VM | Blocks | 66.18 | 2.31 | 3.58 | 1.08 |
| VM | Stripes | 67.12 | 2.37 | 1.00 | 1.01 |
| Neural | Serial | 103.36 | 1.00 | 1.00 | 1.00 |
| Neural | Blocks | 126.81 | 1.23 | 3.82 | 3.20 |
| Neural | Stripes | 374.35 | 3.68 | 1.00 | 1.02 |

Striping reduced neural worker imbalance substantially. VM instruction
counts were a weak predictor of worker time on this message-heavy
profile. The two model populations occupied approximately 347,268 and
3,273,128 bytes respectively, counting object sizes, vector capacities
and VM identity lengths. Neural history used 436,272 bytes. Allocator
overhead and transient buffers are outside these estimates. Raw process
peak RSS includes the executable and is sampled after joining.

The baseline CPU label was collected separately on the same host after
the sandbox denied the hardware query. The repeat captured it directly.
Median throughput changes ranged from −4.89% to +0.94%. None crossed
the 10% investigation threshold. Run on an otherwise idle Release build
with testing enabled and a readable CPU model for baseline comparisons.

```sh
cmake --build --preset macos-metal --target biosphere-uneven
python3 -B benchmarks/uneven.py build/macos-metal build/uneven-new.json \
  --baseline benchmarks/receipts/uneven-repeat-m1-pro.json
```

## Installed walkthroughs

The [SYS28 guide](walkthroughs.md) ships in archives and offline kits.
The [automated rehearsal](../tests/contract/walkthroughs.py) packs the
current build, installs it under a fresh home with spaces in its path,
executes the six shell blocks from the installed copy and checks the
resulting files. It verifies the SDK header and CLI paths, then removes
the package and checks that exported data survives.

```sh
ctest --preset cpu-dev -R '^installed_walkthroughs$' --no-tests=error --output-on-failure
python3 -I -B tests/contract/walkthroughs.py build/macos-metal
```

The [macOS arm64 Release rehearsal](../benchmarks/receipts/walkthroughs-macos-arm64.json)
used the CPU operations in a Metal-enabled package. Its package digest
identifies the offline file manifest. The offline transfer workflow also
runs the installed blocks on the receiving host without checking out the
repository.

The [installed recorder](walkthroughs.md#record-a-review-locally) checks
a session against the original package and saved task files. The
[recorder rehearsal](../benchmarks/receipts/first-use-macos-arm64.json)
uses synthetic worksheet responses and actual outputs from the installed
guide. It checked all four tasks, including both SDK test reports and the
20 pairs of Life frames. Negative cases covered changed evidence, missing
tasks, invalid queue timing, inconsistent assistance and archive drift.

**Human gate open.** Give first-time users the installed guide and use
its worksheet. Retain anonymous outcomes for all four tasks, including
where people needed help or stopped. Separately test the original
product targets with unfamiliar tasks. These include under 15 minutes
to queue a new two-treatment study, under 30 minutes for a count observer
and fixture, and under one working day for an unfamiliar Level 1 CLI.
The supplied solutions and automated run times cannot establish those
targets.

## Remaining gates

For a future candidate, build each preset on its actual host following the
[device instructions](devices.md). Reserve the host and monitor available
storage and power. These commands are long-running operator checks.

```sh
python3 benchmarks/e13.py build/macos-metal metal build/metal-day --seconds 86400
python3 benchmarks/e13.py build/linux-cuda cuda build/cuda-day --seconds 86400
python3 benchmarks/e13.py build/linux-rocm rocm build/rocm-day --seconds 86400
python3 benchmarks/e13.py build/macos-metal metal build/mixed-72h --mixed-seconds 259200
python3 -B benchmarks/e13_verify.py build/metal-day.json --require day
python3 -B benchmarks/e13_verify.py build/cuda-day.json --require day
python3 -B benchmarks/e13_verify.py build/rocm-day.json --require day
python3 -B benchmarks/e13_verify.py build/mixed-72h.json --require mixed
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

## REN09 native preview and feedback

The [M1 Pro receipt](../benchmarks/receipts/preview-m1-pro.json) records
four separate release processes. Each advances the CPU Gray–Scott solver
1,536 steps on a periodic 1024 × 1024 field while another independent
CPU field of the same size runs continuously. The final foreground
field digest agrees across all four processes. The two display conditions
use an SDL2 Metal renderer with vsync, a 1024² streaming texture and
a requested preview every 25 ms. Three buffers hold the producer,
newest pending frame and consumer. An unread pending frame may be
replaced. Committed solver updates never wait for display acknowledgment.

| Condition | Million site updates/s | Presented or written | Replaced | Preview fps | p95 input ms | Peak RSS bytes | Sampled Metal peak bytes |
|---|---:|---:|---:|---:|---:|---:|---:|
| No subscriber | 311.02 | 0 | 0 | — | — | 62,308,352 | — |
| Local viewer | 297.57 | 215 | 1 | 39.71 | 26.21 | 140,328,960 | 21,970,944 |
| Viewer with 100 ms delay | 304.60 | 53 | 159 | 9.72 | 97.77 | 139,575,296 | 17,776,640 |
| File exporter | 305.30 | 212 | 0 | — | — | 62,488,576 | — |

The local viewer met the 30 fps and sub-100 ms p95 targets on this
run. Its p95 frame interval was 27.21 ms. A preliminary test injected
input every 50 ms in the display loop and measured 4.91 ms p95.
That interval aligned with every second preview. The retained run uses
a separate thread posting timestamped marker events every 47 ms.
Latency ends when SDL returns from presenting the marker. This measures
software feedback, excluding physical input hardware and panel scanout.
One of 116 local probes arrived after the last presentation. It counts
as infinite latency in the nearest-rank percentile. The p95 delay until
the next solver commit was 5.31 ms for acknowledged probes. The marker
does not command a solver update.

Rows record monotonic nanoseconds relative to the start of each run.
`frames` contains tick, consumer start and consumer finish. `input_ns`
contains the zero-based index into `issued_ns` and presentation finish.
Throughput uses time through the last commit. Presentation rate uses
elapsed wall time including drain. Bytes transferred count four bytes
per pixel uploaded or written. Metal allocation samples follow each
presentation and can miss transient peaks. Unified memory counters
must not be summed. The exporter writes raw preview frames to a temporary
file and flushes the stream. This measures buffered output, separate
from durable Studio PNG capture and Qt playback. Results describe this
workload and do not establish interactive performance for other clients
or hardware.

With SDL2 available to CMake, reproduce on a Mac with a display using
a fresh output path. The smoke mode uses a hidden software renderer
and cannot qualify the hardware gate.

```sh
cmake --build --preset macos-metal --target biosphere-preview
python3 -B benchmarks/preview.py build/macos-metal/biosphere-preview --output build/preview-repeat.json
python3 -B benchmarks/preview.py build/macos-metal/biosphere-preview --smoke
```
