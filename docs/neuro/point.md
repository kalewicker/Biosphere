# Point circuit v1

The [257-cell fixture](../../examples/neuro-lif.json) uses the installed substrate CLI. Run from the repository root after building the macos-metal preset. The example selects the CPU FP64 reference. The [Metal membrane reference](#metal-membrane-reference) uses explicit FP32 placement.

```sh
bin=build/macos-metal
"$bin/biosphere" substrate examples/neuro-lif.json > "$bin/lif-full.json"
python3 -I -B tests/contract/neuro_circuit.py "$bin/biosphere"
```

The [contract](../../tests/contract/neuro_circuit.py) installs a temporary copy, compares the analytic trajectory, checks eight restart boundaries and exercises invalid inputs. An optional second argument writes a [compact observation record](../../benchmarks/receipts/neuro-circuit-cpu-v1.json) to a new file.

## Branch while a signal is in flight

Save the following as a Python script or run it from the repository root. Each invocation launches a new process. The prior result stays unchanged.

```python
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

cli = Path("build/macos-metal/biosphere").resolve()
doc = json.loads(Path("examples/neuro-lif.json").read_bytes())

with TemporaryDirectory() as folder:
    request = Path(folder) / "request.json"
    prior = Path(folder) / "prior.json"
    request.write_text(json.dumps(dict(doc, until_us=28000)))
    prior.write_bytes(subprocess.check_output([cli, "substrate", request]))
    event, = json.loads(prior.read_bytes())["checkpoint"]["body"]["pending"]
    for arm in ("unchanged", "sham", "suppress_delivery"):
        branch = doc.copy()
        if arm != "unchanged":
            branch["branch"] = dict(event, boundary_us=28000, action=arm)
        request.write_text(json.dumps(branch))
        result = json.loads(subprocess.check_output([cli, "substrate", request, prior]))
        print(arm, result["arrivals"], result["dropped"], result["frames"][-1]["voltage_mV"])
```

Cell 0 reaches threshold near 27.725887 ms. Its emission at 27.750 ms schedules contact 10 for 28.750 ms. At 28 ms the checkpoint contains the event and the refractory hold. The sham records a command and preserves the control trace. Suppression masks just that event at arrival, including across another save. At 40 ms the receiver reaches about −64.229 mV under control and sham, and stays at −65 mV under suppression. This is a deterministic software fixture.

## Versioned conventions

- Use `kind` equal to `neuro.circuit.v1`. One homogeneous population has a positive 32-bit ID and generation. A reference is `[population_id, generation, zero_based_cell]`. The fixed soma, leak, current input and spike output inherit the cell identity. Replacing any cell requires a new population generation. Pulses, contacts and the observer have separate ID namespaces. Contacts and pulses execute in ascending ID order. No structural mutation is supported.
- Quantities use `[number, unit]`. Voltage is absolute inside minus outside in mV, with V accepted. Capacitance uses pF or nF, conductance nS or uS (also µS), current pA or nA. Positive injection is inward. Negative leak and nonpositive capacitance fail. The result's plan contains canonical units. The older `kind: neural` remains dimensionless and has its own checkpoint format.
- Integer microseconds define the quantum, interval, horizon and absolute stop boundary `until_us`. Horizon and stop align to the interval. Pulse endpoints align to the quantum. Pulses use half-open intervals and split only the affected cell's solve. Delays and refractory durations are positive whole intervals. The checkpoint at t precedes arrivals for t. Frames give post-commit voltage and injected charge over the preceding interval in observer order. A command targeting a pending event requires its exact arrival, ID, generation and resume boundary. One command is allowed per lineage.
- `passive.rc.v1` omits threshold, reset, spike bin and refractory fields and requires an empty contact list. The RC step uses the exact constant-drive exponential or a ramp at zero leak. `lif.linear.v1` records continuous crossing time separately from the ceiling emission bin. Reset holds through the remainder of the interval and the declared refractory period starting at emission. The minimum one-interval hold rules out a second spike within the same bin.
- `exp.current.v1` adds the signed amplitude at delivery. Its current decays exponentially. Each segment uses the exact integrated contact charge divided by duration as constant input. This approximates the membrane response to a time-varying drive. It preserves the injected charge, including during reset.
- Reuse the original request with a new stop and supply the prior result as the second file. The checkpoint binds dynamics and ordered state to a digest. Changing recorded cells is permitted. A digest detects corruption and does not authenticate an author. Invalid inputs, nonfinite state and capacity errors return failure without publishing a partial result.
- The reference implementation limits population size to 65,536, each mechanism list to 4,096, the conservative work estimate to 16 million visits, and the trace estimate to 200,000 values of interval count times one plus observed count. Emissions and combined queued and delivered events each have a 32,768 limit per invocation. This profile has no GPU fallback.

## Metal membrane reference

The Metal preset builds the point worker when the offline Metal compiler is available. Install the optional Xcode Metal Toolchain component if needed. If `xcrun -sdk macosx metal --version` fails to locate an installed component, pass `-DBIOSPHERE_METAL_BIN=/path/to/Metal.xctoolchain/usr/bin` to CMake. Use a fresh build directory when changing toolchains. The CPU example and existing runtime-compiled workers remain available without this component.

```sh
cmake --preset macos-metal
cmake --build --preset macos-metal
bin=build/macos-metal
"$bin/biosphere-point-metal" --probe
sed 's/"fp64"/"fp32"/' examples/neuro-lif.json > "$bin/point-fp32.json"
"$bin/biosphere" substrate "$bin/point-fp32.json" --backend metal > "$bin/point-trace.json"
ctest --test-dir "$bin" -R '^point_metal$' --no-tests=error --output-on-failure
```

The [worker](../../compute/metal/point.mm) resolves the library beside the executable, checks field layout with a GPU echo, then submits one [membrane kernel](../../compute/metal/point.metal) per interval. Each cell processes its own pulse segments. The host schedules arrivals, calculates exponential contact currents and refractory holds, and reads back every voltage and spike offset before advancing the queue. A missing library, incompatible precision or empty solve fails without CPU substitution. The API reports layout dispatches separately from solver dispatches. The timing covers membrane submissions and readback, excluding library setup, layout checks, host scheduling and report serialization.

To change devices across a checkpoint, keep the physical request and change both the precision and CLI placement. The checkpoint fingerprints the canonical FP64 model. A Metal step rounds membrane inputs to FP32. The [installed contract](../../tests/contract/point_metal.py) compares every recorded frame, all final cell voltages, spike bins, arrival records and pending state. Only guarded short traces are qualified by these comparisons.

The [M1 Pro observation](../../benchmarks/receipts/neuro-point-metal-m1-pro.json) reports 1,600 solver dispatches with a partial ninth group. Maximum voltage error was 0.00007555 mV and crossing error was 0.0283 µs within the preselected 0.005 mV and 5 µs bounds. Control, sham and suppression were exercised after all four ordered CPU and Metal restores at 28 ms. Seven population sizes from 1 through 4,099 also exercised a pulse on the final lane. The independent layout probe checks raw parameter and segment words with 256-byte offsets and guard regions. It skips empty dispatches and rejects a capacity overrun. These measurements do not establish an acceleration or GPU-resident synapse processing.
