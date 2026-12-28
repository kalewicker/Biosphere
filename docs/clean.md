# Clean build and reproducibility

From a trusted Git checkout on macOS or Linux, install the [build
prerequisites](../README.md#build-and-run). Use Python 3.10 or newer
with assertions enabled. Put Ninja and CMake 3.25+ on PATH. Keep the
system libraries and toolchain required by the chosen preset installed.

```sh
python3 scripts/clean.py
dist/cpu-release/bin/biosphere version
python3 scripts/clean.py --verify
```

The default is `cpu-release`. Use `python3 scripts/clean.py cpu-dev --jobs 3`
for the CPU CI workflow. The job count bounds both compilation and CTest
parallelism and defaults to four. Use a smaller value on constrained hosts.
The accelerator presets run the full hardware tests and require the
[corresponding device](devices.md). Use `macos-metal` on a supported Mac
or supply the target architecture, for example `linux-cuda --arch 80`
or `linux-rocm --arch gfx90a` on the matching Linux host.

## Offline distribution

The [offline kit](offline.md#prepare-the-application-kit) packages an existing build and verifies removal while preserving separate project directories.

## Dependency inputs

The default fetches the two archives pinned in
[Dependencies.cmake](../cmake/Dependencies.cmake). To build without
dependency downloads, put those original archives in one directory
under the names `json-3.12.0.tar.gz` and `yaml-cpp-0.8.0.tar.gz`.

```sh
python3 scripts/clean.py cpu-release --archives /path/to/archives
```

Missing files and hash mismatches fail configuration. This option controls
CMake dependency acquisition. Tests can still use local sockets and
subprocesses. For an incremental build with locally packaged dependencies
use the separate CMake option `-DBIOSPHERE_SYSTEM_DEPS=ON`.

## What the command checks

1. Copy current working files listed by Git to a temporary source tree.
   Edits to tracked paths are included. Stage new source files before
   running. Missing tracked files or symlinks stop the copy. Ignored
   campaigns, private inputs, previous builds and untracked files stay
   outside the snapshot.
2. Configure the selected preset into an empty temporary build directory.
   Build and run all registered tests. Compare the CTest JSON roster with
   JUnit results and reject missing, skipped or failed tests. The contract,
   CPU release and spatial chemistry tests must be present.
3. Run the native Life control and the assembler, autopsy, combination
   and chemistry panels. Install into a new staging directory, relocate
   it to a path containing a space and repeat those checks from a fresh
   home with a minimal PATH. Compare Life state hashes and full panel
   digests with the build tree.
4. Publish under `dist/<preset>` only after verification. An existing
   installation must match its receipt. If the prefix is unmanaged,
   linked or modified, move it aside yourself after inspecting the
   changes. Keep experiments outside the install prefix. A lock prevents
   concurrent publishers. Normal exit removes the temporary source, build
   and staging trees. Existing incremental builds and campaigns remain
   in place.

The generated `biosphere-install.json` records the source fingerprint,
preset, toolchain, pinned archive hashes, test names, evidence and an
inventory of installed paths with file hashes and executable bits.
The receipt itself is excluded from its inventory. Use the same preset
with `--verify` to check the installation and replay its controls without
rebuilding. This checks the original installation independently of later
changes to the checkout. It does not authenticate the receipt. Run only
trusted installations.

Compare the source fingerprint, toolchain and evidence between clean runs.
Debug paths, host libraries, timestamps and toolchain differences can
change binary or archive hashes. This procedure checks reproducible
simulation outputs on the current host. [Release qualification](release.md)
still covers other machines, hardware endurance and deployment.
