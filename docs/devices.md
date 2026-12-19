# Development device inventory

| Backend | Runner | Evidence |
|---|---|---|
| CPU | macOS arm64, Apple Clang 17 | CLI and external batch tests |
| Metal | Apple M1 Pro, macOS 15.8.3 | [Readback passed](../benchmarks/receipts/metal-m1-pro.json) |
| CUDA | NVIDIA Linux host needed | Source present, compile and execution untested |
| ROCm | AMD Linux host needed | Native HIP source present, compile and execution untested |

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
