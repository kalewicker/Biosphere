# Gray–Scott FP32 field

The [example](../examples/gray-scott.yaml) follows a small perturbation on a periodic 9 × 7 grid. Each site stores two dimensionless concentrations, u and v. The endpoint is v at the center on the last step. The sample serves as a short numerical regression. It cannot establish long-term stability or pattern formation.

## Run and inspect

From the repository root, after the [CPU build](../README.md#build-and-run), use fresh campaign directories.

```sh
build/cpu-dev/biosphere validate examples/gray-scott.yaml
build/cpu-dev/biosphere plan examples/gray-scott.yaml --dry-run
build/cpu-dev/biosphere run examples/gray-scott.yaml campaigns/field
build/cpu-dev/biosphere restore campaigns/field 4 campaigns/field-from-4
cat campaigns/field-from-4/reports/summary.md
```

The JSON report gives each center pair in `field[0].centers`, indexed from `field[0].start`. The Markdown report links the checkpoints, worker evidence and logs. The SQLite index accepts the native fractional endpoint through numeric affinity. Reindexing rebuilds this derived table. External batch executables still return signed integers.

For a GPU run, [configure the device preset](../docs/devices.md) and build all targets. Select `metal`, `cuda` or `rocm` in the recipe and run the CLI from that preset. For instance, on macOS with Metal access:

```sh
sed 's/backend: cpu/backend: metal/' examples/gray-scott.yaml > build/gray-metal.yaml
build/macos-metal/biosphere run build/gray-metal.yaml campaigns/gray-scott-metal
build/macos-metal/biosphere restore campaigns/gray-scott-metal 4 campaigns/gray-scott-metal-from-4
```

The selected worker must pass a device allocation and update check before launch. CPU fallback is disabled. All four targets use the same [stencil](../compute/common/gray_scott.h). GPU workers retain two grid buffers. CPU, CUDA and HIP campaigns check every channel on the host. Metal campaigns check the initial or restored grid on the host and every update in the stencil kernel. The host still samples the center and publishes snapshots.

The Metal worker records `metal.first_invalid_word.v1` in placement and evidence. Each step starts with a shared unsigned word set to UINT32_MAX. A nonfinite result takes the atomic minimum of its row-major channel index (2 × cell index for U, plus one for V). After command completion the worker reads the word. On failure it checks the first site independently against the shared grid before reporting the step, coordinates and channel. A disagreement is a backend error. A failed step cannot advance the committed meter or publish a sample or checkpoint. The standalone throughput and minimal-loop kernels omit the validation word.

## Update and inputs

Grid spacing and step size are both 1. Each Laplacian sums the left, right, upper and lower neighbors and subtracts four times the center. Both new values use the previous grid.

```text
r = u * v * v
u' = u + diffusion_u * lap(u) - r + feed * (1 - u)
v' = v + diffusion_v * lap(v) + r - (feed + kill) * v
```

- Set each diffusion coefficient within [0, 0.25], and feed and kill within [0, 1]. These input limits do not guarantee numerical stability.
- Unlisted cells start at (1, 0). Give unique zero-based coordinates, with x increasing rightward and y downward. Initial concentrations may range from 0 to 1e20 to allow deliberate stress cases. The center is (floor(width/2), floor(height/2)).
- There is one treatment and one seed label. The dynamics use no random draws. Native campaigns support up to 4,096 steps and 1,048,576 sites. Runs of 1–256 steps retain the 33,554,432 site-state budget including initialization. Runs of 257–4,096 steps allow 536,870,912 site states, up to 257 scheduled frames and 33,554,432 sites across those frames. The write limit counts the union of snapshots and checkpoints, including initialization and the final checkpoint. Every step still validates both channels and records both center values.
- Field evidence has a 256 KiB limit for center pairs, snapshot hashes and placement metadata. Result envelopes and external simulator evidence retain their 64 KiB limits. A checkpoint reserves 1,024 bytes plus 56 per center pair with a minimum reservation of 4,096 bytes. Each axis ranges from 3 to 4096. Preflight budgets eight grid equivalents in host memory and two for GPU buffers, plus four bytes for the Metal campaign validation word. Runtime overhead is excluded.
- Finite negative values are preserved without clipping. NaN or infinity ends the attempt with `numerical_failure`. The log records the first offending step, site and channel. The failed grid is never published and the endpoint stays missing.

## State format

Every saved `.field` file uses little-endian values and no padding.

| Offset | Bytes | Meaning |
|---:|---:|---|
| 0 | 8 | ASCII `BSGRAY01` for this periodic, unit-step rule |
| 8 | 12 | Width, height and completed step as three uint32 values |
| 20 | 16 | Diffusion u, diffusion v, feed and kill as four IEEE binary32 values |
| 36 | 8 × width × height | Row-major pairs of binary32 u and v |

The start and last step are always checkpoints. Scheduled checkpoints and requested snapshots share a file when they coincide. A numeric restore requires a completed parent and a listed checkpoint. [Manifest recovery](checkpoint-recovery.md) also accepts `latest` for an interrupted study. It checks the digest, header, rates and finiteness before starting a separate campaign on the same backend. An observation alone does not grant restore eligibility.

## Numerical evidence

The [independent calibration](../tests/fixtures/field_calibration.py) compared explicitly rounded FP32 arithmetic with FP64 on 8 × 5 and 13 × 6 grids. The largest fraction of the proposed error budget across 3,776 values was 0.00626. The [frozen bounds](../tests/fixtures/field_bounds.json) were retained for F1. At steps 1 and 16, the [contract test](../tests/contract/field.py) requires each of 126 finite values per frame to satisfy the following bound against [independent FP64 data](../tests/fixtures/expected.json).

```text
abs(observed - reference) <= 2e-6 + 2e-5 * abs(reference)
```

At step 16, the periodic 9 × 7 grid has distinct horizontal and vertical neighbors of (4, 3). The frozen FP64 reference gives the following values.

| Coordinates | u | v |
|---|---|---|
| (3, 3) and (5, 3) | 0.9896217607094575 | 0.004107126823827932 |
| (4, 2) and (4, 4) | 0.9894411906162633 | 0.0041162470107962805 |

On the M1 Pro, the [CPU](../benchmarks/receipts/field-cpu-arm64.json) and [Metal](../benchmarks/receipts/field-metal-m1-pro.json) workers both passed. The largest absolute error at step 16 was 1.36e-7 at (1, 0) in u. The two implementations first differed at step 2. Their maximum absolute difference across all steps was 5.96e-8. Same-backend restores reproduced all 13 saved frames from steps 4 through 16 byte for byte. Direct CPU-to-Metal and Metal-to-CPU worker tests imported step 4 exactly and passed the final numerical comparison. These two diagnostic imports bypass campaign placement and do not qualify the full E02 matrix.

F2 covers equilibrium, a corner perturbation wrapping along both axes, custom coefficients, unclipped finite output, deliberate overflow and invalid parameters. The suite also checks damaged snapshots and reindexing. Run `ctest --preset cpu-dev -R field --output-on-failure` for CPU and the hardware suite for the selected device.
