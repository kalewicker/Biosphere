# Development device inventory

| Backend | Runner | Evidence |
|---|---|---|
| CPU | macOS arm64, Apple Clang 17 | CPU Life, Gray–Scott, hypergraph, recovery and external batch tests |
| Metal | Apple M1 Pro, macOS 15.8.3 | [Probe](../benchmarks/receipts/metal-m1-pro.json), [Life parity](../benchmarks/receipts/life-metal-m1-pro.json), [Gray–Scott](../benchmarks/receipts/field-metal-m1-pro.json) and [hypergraph](../benchmarks/receipts/hypergraph-metal-m1-pro.json) passed |
| CUDA | NVIDIA Linux host needed | [NVIDIA 12.8.93 build passed](https://github.com/kalewicker/Biosphere/actions/runs/50554533976/job/155990846917) for SM 80. Execution untested |
| ROCm | AMD Linux host needed | [HIP Clang 19 build passed](https://github.com/kalewicker/Biosphere/actions/runs/50554533976/job/155990846676) for gfx90a. Execution untested |

The three optional probes have the same v1 contract. Dispatch five groups of 64 lanes, update the first 257 unsigned words in place from index i to 3i + 7, and leave 63 padded sentinel words untouched. The host checks every word after synchronization. Standard output carries a JSON receipt with the backend, operation, shape, status, detected device details and successful output or an error. Missing hardware and failures return nonzero. The check covers this operation only. No backend has release qualification.

```sh
cmake --preset macos-metal
cmake --build --preset macos-metal --target biosphere-probe-metal
build/macos-metal/biosphere-probe-metal
```

The development probe compiles Metal source through the device runtime. Offline shader packaging remains open. For Linux, supply the runner's actual architecture when configuring the corresponding native toolchain.

```sh
cmake --preset linux-cuda -DCMAKE_CUDA_ARCHITECTURES="$NVIDIA_ARCH"
cmake --build --preset linux-cuda --target biosphere-probe-cuda
build/linux-cuda/biosphere-probe-cuda

cmake --preset linux-rocm -DCMAKE_HIP_ARCHITECTURES="$AMD_ARCH"
cmake --build --preset linux-rocm --target biosphere-probe-rocm
build/linux-rocm/biosphere-probe-rocm
```

Each preset includes a CTest test labeled `hardware`. CPU CI runs without these tests. The lint check only verifies the contents of the stored receipt.

## BS-010 · Native Life

Use one of the configure commands above, then build the entire preset. The following example targets Metal. On Linux substitute `linux-cuda` or `linux-rocm` and set the recipe backend accordingly. The test suite requires Python 3.10+ and real hardware. Confirm the probe and the Life, field and hypergraph tests run.

```sh
cmake --build --preset macos-metal
ctest --preset macos-metal -L hardware --output-on-failure
sed 's/backend: cpu/backend: metal/' examples/life.yaml > build/life-metal.yaml
build/macos-metal/biosphere run build/life-metal.yaml campaigns/life-metal
build/macos-metal/biosphere restore campaigns/life-metal 12 campaigns/life-metal-from-12
```

The Life test writes `build/<preset>/life-<backend>.json` on success. It runs periodic and fixed-zero grids at the normal and dense recording intervals. It compares each sampled grid against the frozen oracle, compares the uninterrupted CPU and GPU snapshot digests, and checks every saved grid from the restored suffix against the original run. It also tests empty, oscillator and corner-block inputs, including the last byte of the partial workgroup. The dense tests cover 98 uninterrupted and 74 restored grids across both boundaries. The normal cadence checks overlapping states and does not add independent trials.

The Metal development worker uses runtime-compiled MSL, shared buffers and the pipeline's execution width. CMake generates separate CUDA and HIP translation units from the [common kernel source](../compute/common/life_gpu.cpp.in). These select device zero, use a non-default stream and synchronize each count. HIP requires the AMD toolchain. The [Linux workflow](../.github/workflows/accelerators.yml) checks compilation only. Use an architecture matching the actual GPU for execution.

## Gray–Scott F1/F2

The same presets build the field worker. The hardware test writes `build/<preset>/field-<backend>.json`. See the [field guide](../protocols/gray-scott-v1.md) for the per-value bounds, replay scope and CPU comparison. The Linux compile jobs cannot qualify either GPU.

## Ordered hypergraph

The [Linux compile checks](https://github.com/kalewicker/Biosphere/actions/runs/50558520081) build the CUDA and HIP workers. The hardware suite exercises the [shared integer kernel](../compute/common/ordered.h) through each native worker. It writes `build/<preset>/hypergraph-<backend>.json` after checking matches, multi-round claims, canonical checkpoints, growth and recovery. The [protocol](../protocols/hypergraph-v1.md) describes the fixtures and limits.

## Checkpoint interoperability

The [E02 harness](../protocols/e02.md) runs as part of the hardware suite for each configured backend. The M1 Pro passed all 12 CPU and Metal combinations. Each Linux GPU still needs its native worker runs and artifact exchanges with the other hosts.

## Native placement receipts

Life, Gray–Scott and ordered hypergraph recipes can set the following
fields under `execution` alongside their existing budgets and stop rules.

```yaml
  backend: metal
  placement: auto
  alternatives: [cpu]
  required_operations: [readback]
```

* `require` checks only the requested backend and rejects alternatives.
* `prefer` tries the backend then each explicit alternative in order.
* `auto` probes the same pool and picks the lowest elapsed probe time.
  Ties follow declaration order. Without alternatives the pool has one entry.

All three require the engine's operations when the optional
`required_operations` list is omitted. Life checks step, count and
readback. Gray–Scott checks a step and readback. Ordered hypergraphs
require the chosen rewrite and readback. Unsupported requirements,
insufficient device buffer budget, a missing executable or a failed
probe disqualify a candidate. Host scheduling, control, file I/O and
offline analysis cannot satisfy a device operation.

The calibration is one elapsed sample inside each worker, including setup,
data movement and result checks. Life and Gray–Scott use the requested
grid size. The graph probe runs competition and growth on three edges.
This is a selection heuristic. It cannot predict full campaign throughput
or establish physical device qualification. Separate dry runs may rank
providers differently. Hybrid multi-process placement remains open.

Inspect `placement` in the plan, `study.lock.json` or `reports/summary.json`
for the pool results, reason, device name, worker digest and operation list.
A standalone run plans afresh unless passed `--placement-lock` with the
plan's placement object as one JSON argument. Project submission saves
the decision for resource admission and passes it to execution. Each
attempt binds the receipt digest. Resume and fork recheck the pinned
provider, binary and device name without ranking again. Restore does the
same for auto and prefer. A new strict restore campaign requalifies its
requested backend and checks the original device name. Its restore
record includes the parent binary digest so a changed build is visible. A device
name cannot distinguish two identical cards. A failed attempt never
switches backend. Reindex checks the recorded decision offline. Older
strict locks retain their original backend and input format.
