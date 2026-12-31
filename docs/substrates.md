# Bounded VM and sparse neural models

See [agent phases](agents.md) for the SUB06 CPU agent model and delayed delivery.

Use `biosphere substrate REQUEST.json [PREVIOUS.json]` for a bounded
step or interval. Each invocation writes one JSON result to stdout.
Supply `initial` on the first request only. To continue, pass the last
result as the second file. The CLI checks the checkpoint's version,
canonical contents and SHA-256 before restoring it. These checks detect
accidental damage. They provide no authentication. Keep the input and
output paths separate.

## SUB08 copy and commit

```sh
bin=build/cpu-dev/biosphere
"$bin" substrate examples/vm-copy.json > build/pending.json
"$bin" substrate examples/vm-commit.json build/pending.json > build/birth.json
"$bin" substrate examples/vm-commit.json build/birth.json
```

The [first request](../examples/vm-copy.json) spends four instructions
copying the four tape symbols into a private draft. The first response
has status `quota`. The [next request](../examples/vm-commit.json) spends
one instruction committing the draft. It returns the stepped parent and
a `child` object, which can itself be saved as a previous result. The
child starts at instruction zero with a fresh budget, the inherited
read-only program and the copied tape. Its ID is derived from the parent
ID, instruction count and committing program counter. Use distinct
founder IDs for distinct lineages. The final command halts the parent
without another birth.

The [interpreter](../engines/vm/machine.cpp) holds 1–256 two-byte
instructions, a separate 1–256 byte tape, an accumulator, a program
counter, a draft no larger than the tape, a 64-byte FIFO inbox and
one pending output slot. Instructions cannot call native code, access
files or edit the program. Each instruction has an unsigned opcode and
an unsigned operand, both one byte. Addresses and targets start at zero.

| Op | Effect |
| ---: | --- |
| 0 | Halt, operand zero |
| 1 / 2 | Load from or store to the tape address |
| 3 / 4 | Set the accumulator to a literal or XOR it with the literal |
| 5 / 6 | Jump unconditionally or when the accumulator is zero |
| 7 | Append the addressed tape byte to the draft |
| 8 | Commit a full draft, operand zero |
| 9 | Receive into the accumulator, operand zero |
| 10 | Send the accumulator on the operand channel |

The last instruction must halt or jump unconditionally. The host supplies
a quantum of 1–65,536 and an initial lifetime budget of 1–4,294,967,295.
An empty receive waits without consuming budget. A step stops on quota,
exhaustion, waiting, output, halt or a modeled tape or copy fault. Faults
consume the offending instruction and stop that instance. The CLI accepts
one output before saving the continuation. A message result includes its
event ID, channel and byte. The host chooses subsequent inbox deliveries.
There is no automatic population expansion or message routing.

## SUB08 batched execution

```sh
bin=build/macos-metal/biosphere
"$bin" substrate examples/vm-copy.json --backend metal > build/vm-pending.json
"$bin" substrate examples/vm-commit.json build/vm-pending.json
"$bin" project families --run SUB08 --backend metal
ctest --preset macos-metal -R '^vm_metal$' --output-on-failure
```

Select an installed `metal`, `cuda` or `rocm` worker explicitly. Omitting
the flag runs the CPU interpreter. Studio and the family command verify
both the copy and commit on the selected worker against CPU results.
The outer placement report is independent of the checkpoint.

To dispatch 1–256 VMs together, wrap ordinary VM requests in an
`instances` object keyed by machine ID. For example, this batch has
one loop and one machine waiting for input.

```json
{
  "kind": "vm-batch",
  "instances": {
    "a": {"kind":"vm","inbox":[],"quantum":4,
          "initial":{"id":"a","tape":[0],"budget":20,"code":[{"op":5,"operand":0}]}},
    "b": {"kind":"vm","inbox":[],"quantum":4,
          "initial":{"id":"b","tape":[1],"budget":20,"code":[{"op":9,"operand":0},{"op":0,"operand":0}]}}
  }
}
```

Pass the batch result as the previous file with the same IDs and
omit each `initial` for continuation. The host validates every request
before dispatch. Malformed input rejects the batch. A modeled fault
stops only its own VM. Each GPU thread executes one private instruction
quantum. Host and device each use 3,368 packed bytes per instance,
excluding JSON, interpreter objects and driver overhead. The host
validates returned machine state before consuming pending outputs.
Messages and children appear in the individual results and require
explicit delivery or activation in a later request.

The [M1 Pro Metal receipt](../benchmarks/receipts/vm-metal-m1-pro.json)
records [exact CPU comparisons](../tests/contract/vm.py) for the
single-machine copy boundary and a 256-instance batch with faults,
messages, quota yields and births. Physical CUDA and HIP tests remain open.

## SUB09 sparse recurrence

```sh
build/cpu-dev/biosphere substrate examples/sparse-neural.json
```

The [two-unit fixture](../examples/sparse-neural.json) starts at (1, 0).
The first activity is (0, 0.5). The forward weight becomes 0.55 and
the reverse stays −1. The second activity is (−0.5, 0). Remove
`modulation` from the steps for the frozen control. The first two
activities agree while the forward weight stays at 0.5.

The [network](../engines/neural/sparse.cpp) uses FP64 arithmetic.
Inputs, outputs and modulation follow ascending unit ID. The incoming
index orders edges by target and then edge ID. A step sums bias, input
and old weighted signals, applies gain and a linear (0) or tanh (1)
activation, then interpolates from old activity with alpha in [0, 1].
Delay zero reads the previous committed activity. Earlier history is
zero. For a plastic edge, the trace is the delayed source activity times
the newly computed target activity. The update adds eta times target
modulation times this trace, clamps to the rule bounds and counts
saturations. Omitting modulation freezes both weights and traces.
The separate [E09 study](neural-e09.md) retains its original integer rule.

A request accepts 1–256 steps. Limits are 4,096 units, 65,536 edges,
4,096 incoming edges per unit and delay 0–63. A checkpoint includes the
delay ring, edge eligibility times, weights, traces, tick, saturation
and edge-visit counts, and ID bounds.

### SUB09 device recurrence

```sh
bin=build/macos-metal/biosphere
"$bin" substrate examples/sparse-neural.json --backend metal
"$bin" project families --run SUB09 --backend metal
ctest --preset macos-metal -R '^neural_metal$' --output-on-failure
```

CPU remains the FP64 default. Select an installed Metal, CUDA or ROCm
worker with `--backend metal`, `--backend cuda` or `--backend rocm`.
The backend-specific `neural.sparse32` profile is part of the checkpoint
digest. Resume on the same backend. The CLI rejects CPU/device profile
changes. Exact split replay was tested on one M1 Pro.

The first dispatch assigns one thread to each target unit. It reads
eligible history slots in edge-ID order, compensates summation roundoff,
then computes gain, activation and interpolation. When modulation and
edges are present, a second dispatch computes traces and weight deltas
from the completed activations. Both passes use FP32. Input conversion
accepts zero and finite values within the normal FP32 range. Hardware may
flush underflow to zero. The host keeps the canonical ring, resolves
edge eligibility and structural edits, adds deltas to FP64 weights and
applies the original clamp bounds. Frozen weights and traces are copied
unchanged. Output validation precedes the step commit.

For N units, M edges and ring depth D, host and device each use a packed
buffer of 4 × (11N + 6M + 1 + ND) bytes. Placement reports maximum
fan-in and the packed delay portion separately. These counts exclude
driver overhead and the host's canonical model.

The [M1 Pro receipt](../benchmarks/receipts/neural-metal-m1-pro.json)
records ten [CPU comparisons](../tests/contract/neural.py). The largest
absolute error was 5.83 × 10⁻⁸ or less across activities, history, weights
and traces, within the 10⁻⁵ fixture tolerance. The tests include a
4,096-edge target, a depth-64 ring, interrupted plasticity, delayed
delivery cancellation and exact continuation after a split. These
bounds apply to the tested trajectories only. Physical CUDA and HIP
validation remains open.

## EVO06 structural boundary

A continuation can include one explicit `edit` before its first step.
Use `remove_units` and `remove_edges` for arrays of IDs to retire. Supply
`units` and `edges` for new records in the initial schema. New IDs must
exceed all previously used IDs in their respective namespaces. Remove
incident edges explicitly when retiring a unit. Invalid proposals leave
the previous network intact.

Deleting an edge cancels its outstanding deliveries, including queued
zeros. The response reports their count in `cancelled`. A surviving
edge retains its history through index and ring rebuilds. A new edge
cannot read activity from before its creation. This is explicit topology
control. The CLI does not infer an autonomous growth policy.

The [native tests](../tests/contract/substrates.cpp) compare canonical VM
traces across worker counts and storage permutations and check delayed
neural replay across edits. The [installed test](../tests/contract/substrate_cli.py)
resumes both models across processes. [B08](release.md#sys27-uneven-workloads)
measures the two CPU paths. Campaign scheduling
and arbitrary cross-host numerical replay remain separate work.
