# E12 · Developer SDK and compatibility

For campaign scheduling and recovery, see [native extension discovery](extensions.md) for C engines and observers, or the [Python project engine SDK](project-engines.md) and its installed sandpile example. Planning and submission execute trusted code.

The first native SDK profile supports a synchronous binary grid engine, a scalar observer, a bounded portable rule and a Life history migration. The [C header](../sdk/include/biosphere.h) is the only Biosphere header a plugin needs. A C11 compiler and CMake 3.25+ suffice to build the examples against an installed SDK on macOS or Linux. The host uses POSIX dynamic loading. Run only trusted plugins. Loading native code grants it the host process's permissions, including during contract checks.

## Install and develop outside the checkout

After the [CPU build](../README.md#build-and-run), install to a fresh prefix. A Metal build can be installed instead by using its build directory.

```sh
prefix="$PWD/build/installed"
cmake --install build/cpu-dev --prefix "$prefix"
export PATH="$prefix/bin:$PATH"
mkdir -p "$HOME/BiosphereExamples"
cd "$HOME/BiosphereExamples"
biosphere sdk new engine torus
biosphere sdk new observer perimeter
for project in torus perimeter
do
    cmake -S "$project" -B "$project/build" -DCMAKE_PREFIX_PATH="$prefix"
    cmake --build "$project/build"
    ctest --test-dir "$project/build" --output-on-failure
    biosphere sdk bench "$project/build"
done
biosphere sdk run torus/build perimeter/build torus/rule.json cpu > observed.json
biosphere sdk rule torus/rule.json cpu > portable.json
```

Use a fresh plugin directory for each scaffold. Edit the engine's `step.h` for a new implementation, or the observer's `observe` function to compute a different integer statistic. Give each plugin a new ID in both `plugin.c` and `manifest.json`, and update the operation and version where appropriate. Rebuild the plugin and rerun `biosphere sdk check DIR` on its build directory. No Biosphere rebuild or global plugin registry is involved. The single-configuration CMake template puts the manifest beside `plugin.so` on both platforms.

## Contract

- The host reads a versioned manifest and calls the exported `bio_plugin_query` through a size-tagged C interface. The host checks descriptor size, major and minor versions, ID, role, required functions and state schema. The manifest defines the operation. Native engines in this profile implement `outer-totalistic.v1`. Observers consume `torus-u8.v1` and declare their own metric. The example measures the number of live/dead orthogonal edges.
- The 1.0 prefix ends before `save`. Version 1.1 adds an optional pair of checkpoint functions. The sample observer advertises the smaller prefix and the engine exercises the extension. These are compatibility fixtures from the first release of this SDK. No earlier released native SDK binary was available.
- Allocate instance storage with the supplied host functions and release it exactly once in `destroy`. Return a status code at the C boundary. Advance to the requested tick within the provided step budget. Respect the read lease until release. A view is a synchronous, row-major 16 × 16 host byte grid with stride 16. The observer receives a temporary copy. The host checks for mutation before discarding it. Plugins must never retain the pointer.
- An engine advertising checkpoint support must round-trip its tick and all 256 cells under the same rule. The host restores a fresh instance at the midpoint and compares every remaining frame and observer value. This fixed state schema excludes hidden mutable engine state.
- A run emits one `sdk-run.v1` JSON document. Each frame has a tick and 256 row-major bits. Native runs include observation values and plugin manifests with binary digests. Compare the frame series across builds, since rebuilding a library can change its binary digest. The benchmark repeats the contract 256 times. Its elapsed time covers checks and instance handling and does not estimate large-world throughput.

## Rule placement

The [rule example](../sdk/templates/rule.json) uses B36/S23. Birth and survival lists compile to two nine-bit tables indexed by live Moore-neighbor count. Coordinate pairs are zero-based. The validator requires a 16 × 16 periodic grid, unique sites, neighbor counts in 0–8 and 1–24 updates. The maximum work is 6,144 cell updates per invocation. The file supplies data only.

```sh
biosphere sdk rule torus/rule.json metal
```

Choose exactly one of `cpu`, `metal`, `cuda` or `rocm`. The matching Life worker must be installed and able to execute. The returned receipt identifies the backend, device, kernel, masks, step count and rule digest. Missing targets fail without fallback. The native plugin command is CPU-only and rejects GPU placement before opening either library. Device execution applies to the portable table. There is no arbitrary code translation.

The [contract](../tests/contract/e12.py) installs a temporary prefix, scaffolds separate Git repositories outside the checkout and compiles C modules with the installed header. It then replaces the engine's neighborhood lookup with a separately written implementation that accumulates contributions from live cells. These are locally authored external-consumer fixtures. The test checks a wrapped oscillator, a budget failure, lease exclusion, ABI rejection, repeatable exports, observer values, midpoint continuation and two distinct runtime rules. Both [CPU](../benchmarks/receipts/e12-cpu-arm64.json) and [Metal](../benchmarks/receipts/e12-metal-m1-pro.json) matched the independent Python reference on all 17 frames per rule. CUDA and ROCm execution requires the corresponding Linux hardware.

## Migrate the published BS-009 campaign

```sh
biosphere sdk migrate campaigns/life campaigns/life-history
biosphere sdk inspect campaigns/life-history
```

Run these from the repository root with the installed CLI on PATH. The input must be the completed original CPU [Life study](../examples/life.yaml) with both boundary treatments, first attempts, 48 ticks and four-tick snapshots. The migration supports the historical and current placement variants of that specific compiled study. It rejects other studies and restored or branched campaigns.

The destination must be new and outside the source. Validation checks recipe and attempt identities, evidence and result digests, the report, 98 live counts and 26 binary snapshots against CPU replay. The old project remains untouched. The output contains the following files.

- `original/` holds the 39 original input and evidence files plus ten verified checkpoint manifests for new studies. Historical studies retain their 39 files. Derived indexes, log files and executables stay in the old project.
- `history.json` contains the stable `life-history.v1` scientific export. Read it directly with any JSON reader, without the original plugin or runtime.
- `migration.json` records source digests, the campaign identity, historical placement when available and the export digest. An absent historical placement is null. Run `sdk inspect` to repeat verification against the copied evidence.

The original pre-placement campaign and a new matched run yielded the same export SHA-256, `c1fe60a17be202c06f3144dab6708102c17452808a341c4e91d07637290b4a85`. CI reconstructs the older layout from a fresh run and compares to that digest. This check covers scientific output equivalence and leaves release packaging, arbitrary project conversion and other state schemas open.
