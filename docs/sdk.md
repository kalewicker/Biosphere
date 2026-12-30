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
- The 1.0 prefix ends before `save`. Version 1.1 adds an optional pair of checkpoint functions. Version 1.2 adds checked engine leases. The sample observer advertises 1.0. The host also tests an engine advertising only the 1.1 prefix. These are compatibility fixtures built locally.
- Allocate instance storage with the supplied host functions and release it exactly once in `destroy`. Return a status code at the C boundary. Advance to the requested tick within the provided step budget. Respect the read lease until release. A view is a synchronous, row-major 16 × 16 host byte grid with stride 16. The observer receives a temporary copy. The host checks for mutation before discarding it. Plugins must never retain the pointer.
- An engine advertising checkpoint support must round-trip its tick and all 256 cells under the same rule. The host restores a fresh instance at the midpoint and compares every remaining frame and observer value. This fixed state schema excludes hidden mutable engine state.
- A run emits one `sdk-run.v1` JSON document. Each frame has a tick and 256 row-major bits. Native runs include observation values and plugin manifests with binary digests. Compare the frame series across builds, since rebuilding a library can change its binary digest. The benchmark repeats the contract 256 times. Its elapsed time covers checks and instance handling and does not estimate large-world throughput.

## Checked read leases

ABI 1.2 engines provide three additional operations. Discovery advertises
`checked_read` after validating the descriptor size and function pointers.
The sample engine requires a 1.2 host. The current host still accepts
earlier descriptors and uses their original view operations.

1. Call `begin_read(world, &token)`. A successful call returns a nonzero
   `BioLease`. A second borrow, advance, save or restore returns `BIO_BUSY`.
2. Initialize `BioView.size` and pass the live token to
   `read_view(world, token, &view)`. Consume the cells synchronously.
3. Call `end_read(world, token)` exactly once and discard every pointer
   to the borrowed cells. A delayed read or release returns `BIO_STALE`.
   A failed release cannot clear a newer lease.

Serialize operations on each world. Finish every borrow before destroying
its world. Never dereference an expired pointer. A token is valid only in
the issuing module while it stays loaded. Tokens are absent from
checkpoints. The example allocates generations across live instances and
fails on exhaustion. A restored tick cannot revive a released token.
The [standalone C11 consumer](../tests/contract/lease_consumer.c) checks
wrong versions, cross-world token use, restore, delayed release and
balanced host allocations through the installed header.

## Static rule tables

The [static table example](../sdk/templates/static-table.json) encodes
B36/S23 with three rows. Run these commands from the checkout with
the CPU build on PATH.

```sh
biosphere sdk normalize sdk/templates/static-table.json
biosphere sdk rule sdk/templates/static-table.json cpu
```

`static-table.v1` binds names to the Boolean `self.alive` and the integer
`moore8.count` (0–8). Each input can be bound once. A row matches the
conjunction of its `when` fields. Omitted fields are wildcards.
`emit` accepts a Boolean or a reference such as `{"var":"alive"}` to a
bound Boolean. The required Boolean `default` handles unmatched inputs.
The compiler checks up to 64 entries against all 18 input combinations.
Overlapping rows must agree for every shared input. Entry order cannot
resolve a conflict.

`sdk normalize` accepts either table schema and returns an executable
`outer-totalistic.v1` specification, both masks and the SHA-256 of the
canonical specification. Counts sort numerically and cells sort in
row-major order. Grid dimensions, boundary, initial cells and steps
participate in this digest. Static table executions use the same digest.
Historical outer-totalistic executions keep their original source-based
digest. Use normalization on both inputs for comparisons across schemas.
The [compiler tests](../tests/contract/static_tables.py) exercise every
input pair, conflicting wildcards, permutations and unbound variables.
General expressions and runtime rule edits remain separate capabilities.

## Portable expressions

Use the [local Life example](../sdk/templates/local.yaml) and its
[initial world](../sdk/templates/world.yaml) from a new SDK scaffold.
The host compiles the rule separately from the initial state. Keep the
program file and pass the same file to each installed target.

```sh
biosphere sdk new engine local-demo
biosphere sdk compile local-demo/local.yaml > life-v1.json
biosphere sdk execute life-v1.json local-demo/world.yaml cpu > cpu-run.json
biosphere sdk execute life-v1.json local-demo/world.yaml metal > metal-run.json
```

Choose a single required backend from `cpu`, `metal`, `cuda` and `rocm`.
An unavailable worker fails. To try a directional law, add this binding
under `inputs`, increment `version` and replace the expression under
`emit.next.alive` with `{select: [{lt: [{var: n}, 4]}, {var: se}, {not: [{var: alive}]}]}`.
Compile into a fresh file so an invalid edit leaves your last program intact.

```yaml
  se: {read: neighbors.alive, type: bool, index: 7}
```

The experimental `lattice.local.v1` profile has a single exclusive
transition on the whole binary lattice from tick zero. A read sees the
frozen previous grid. Every cell emits one Boolean into the next buffer.
A world has unique zero-based live coordinates, periodic or fixed-zero
boundaries, dimensions 3–256 per axis and 1–256 updates. The complete
trajectory including the initial frame is limited to 1,048,576 cell values.

| Form | Meaning |
|---|---|
| `self.alive` | Boolean at the center |
| `neighbors.alive` | Boolean by Moore index 0–7, row-major from northwest through southeast, skipping the center |
| `count_true` with `moore8` | Unsigned count over eight neighbors |
| `{var: name}` | A declared input binding |
| Boolean, nonnegative integer, `{u32: n}`, `{i32: n}` | Boolean, unsigned 32-bit or explicitly signed 32-bit literal |
| `eq`, `lt`, `all`, `any`, `not`, `select` | Typed predicates and conditional selection. Both branches must be defined |
| `add`, `sub`, `mul` | Checked signed arithmetic |
| `add_mod`, `sub_mod`, `mul_mod` | Explicit unsigned arithmetic modulo 2³² |
| `min`, `max`, `abs`, `div` | Like-typed integers. Division truncates toward zero |

Operators take ordered operand lists. The compiler rejects undeclared
reads and writes, duplicate bindings, invalid types, zero divisors and
signed overflow. It checks all 512 possible neighborhoods with widened
host arithmetic and compares each result with the register interpreter.
This includes inputs absent from the initial world. Floating-point,
stochastic and effectful operators are outside this profile.

The artifact contains the original YAML, revision, source paths and
zero-based byte/line/column locations, register types, resource bounds
and truth vector. Up to 64 instructions each contain four 32-bit words.
The instruction position is the destination register. The semantic
digest covers the typed stream and execution policy. The program digest
also binds source and diagnostics. The worker checks the supplied
instructions against the source before dispatch, then checks every
returned cell against the host reference. The receipt includes the
world digest, device and row-major bit strings for every tick.

The [contract](../tests/contract/expressions.py) exercises Life, a
directional edit, integer arithmetic and a full 64-register program.
Compare the corresponding program, world and output digests in the
[CPU](../benchmarks/receipts/rul02-cpu-arm64.json) and
[Metal](../benchmarks/receipts/rul02-metal-m1-pro.json) receipts.
Run `ctest --preset linux-cuda -R portable_expressions` or the
`linux-rocm` equivalent on a configured device build to check the
remaining providers. Both physical Linux accelerator gates are open.

## Instruction conformance

The [RUL09 matrix](../tests/contract/instructions.py) checks every opcode in
the [shared evaluator](../compute/common/local.h) and every operator in the
[compiler](../sdk/host/expression.cpp). It fails if either inventory grows
without corresponding cases. The 39 fixtures cover all 16 opcodes, the
center, each indexed neighbor, the neighbor count, Boolean and integer
forms, checked arithmetic, unsigned wraparound and both divisor signs.

Each program runs with exactly the required register budget. A separate
Python function supplies the expected bit for each of 512 neighborhoods.
The test places all neighborhoods on a fixed-zero grid and independently
reconstructs both updates, checking all 9,216 writes per run. It rejects
malformed source, a damaged operand and a stream truncated at the selected
register. Lowering the budget to that register's zero-based index must
fail at the same source path during compilation and worker loading.
Each rejection must produce no output. The test then verifies the original
files byte for byte and executes the valid program again.

The [CPU](../benchmarks/receipts/rul09-cpu-arm64.json) and
[M1 Pro Metal](../benchmarks/receipts/rul09-metal-m1-pro.json) receipts
agree on the world, programs, semantic digests, diagnostics and frame
digests. The profile remains experimental pending physical CUDA and HIP
runs. After building each matching preset, run the following on its host.

```sh
ctest --preset linux-cuda -R portable_expressions --output-on-failure
ctest --preset linux-rocm -R portable_expressions --output-on-failure
```

The matrix compares with the checked-in CPU cases before writing
`build/<preset>/rul09-<backend>.json`. Invalid programs are rejected
by the worker's host validator before device dispatch. The matrix applies
to `lattice.local.v1`. Ordered rewrites and regional schedules have their
own execution contracts.

## Ordered hypergraph replacements

The [relational rule profile](rewrites.md) uses the same SDK compile and
execute commands for ordered patterns, guarded replacements and fresh
identities. Its CPU results support checkpoint continuation, snapshot
arbitration and serial rematching.

## Dynamic rule edits

RUL03 records experimenter edits to a binary lattice transition rule. A fork at
tick t inherits the committed grid at t. The new law first writes tick t + 1.
Restoring a version preserves the intervening state changes. To remove their
history, fork from the earlier parent.

```sh
biosphere sdk new engine local-demo
biosphere project laws start local-demo/local.yaml local-demo/world.yaml original.json
cp local-demo/local.yaml freeze.yaml
```

In `freeze.yaml` set `version: 2` and replace the entire `emit` block with
`emit: {next.alive: {var: alive}}`. Keep the inputs, ID and limits unchanged.

```sh
biosphere project laws fork original.json 12 frozen.json --rule freeze.yaml
biosphere project laws fork frozen.json 16 restored.json --restore 1
biosphere project laws replay restored.json --from-tick 12
biosphere project laws replay restored.json --branch 0 --from-tick 12
biosphere project laws replay restored.json --branch 1 --from-tick 12
```

The first replay freezes four updates and resumes version 1 at tick 16.
Branches 0 and 1 reproduce the original and frozen futures independently.
Replay verifies every archived branch before resuming the selected grid
and active program. Only subsequent edits fire. Omit both fork options for
an unchanged continuation checked against its parent. Use `--branch` to
fork from an ancestor and `--expect` to pin the input archive head.
Each command defaults to CPU. Select `--backend metal`, `cuda` or `rocm`
explicitly on supported hosts. Recorded device metadata describes the
original execution.

Each new file embeds the original world, compiled programs with source,
parent and checkpoint digests and all grids, including each parent's future.
Choose a fresh output path. Archives allow 16 branches including the root
and 24 MiB total. The first edit can start at zero. Subsequent edits must
advance and leave at least one update. Patches require a higher version
than any on the lineage and respect the original instruction budget.
These archives are separate from scheduler attempts and cover global
and regional binary lattice laws. See [Studio](studio.md#rule-lab) for interactive editing.

## Regional laws

RUL05 assigns one rule to each destination cell before the update. Every
rule reads the same frozen grid, including neighbors outside its mask.
Run this example from the checkout with an installed CLI.

```sh
biosphere project laws start sdk/templates/local.yaml sdk/templates/world.yaml base.json
biosphere project laws fork base.json 4 patch.json --rule examples/regional-life.yaml
biosphere project laws fork patch.json 9 restored.json --restore 1
biosphere project laws replay restored.json --from-tick 8
```

A [binary schedule](../examples/regional-life.yaml) names up to 16 local
expressions, a default and up to 32 overrides. Its dimensions must match
the world. Each override names a rule, unsigned precedence, absolute
source ticks `[first, until)` and either a rectangle `[x0, y0, x1, y1]`
(exclusive upper bounds) or distinct `cells` pairs. Highest precedence
wins. Equal ranks must be disjoint in space or time. Declaration order
does not break ties. A fork preserves the absolute clock.

The host resolves the mask and sends it with the compiled neighborhood
tables to the selected backend. Each destination frame records `owners`
as row-major hexadecimal indices into `keys`. In a branch starting at
tick t, entry zero records the update from t to t + 1. Replay verifies
both assignments and bits. CPU and Metal have passed the fixture.
CUDA and HIP need physical runs.

The CPU-only [integer fixture](../examples/regional-increments.yaml)
uses checked signed 32-bit addition. Site 2 receives +3 on advances
starting at ticks 4 through 7. Site 5 always receives +1. Overflow
rejects the run. To resume, supply a step count and the previous result
bound to the same compiled law.

```sh
biosphere sdk compile examples/regional-increments.yaml > increments.json
biosphere sdk execute increments.json examples/increment-world.yaml cpu > first.json
echo '{"schema":"increment-world.v1","steps":2}' > more.json
biosphere sdk execute increments.json more.json cpu first.json
```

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
