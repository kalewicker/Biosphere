# Planar mesh projection

[SUB11](supplemental.csv) advances oriented 2D triangles with stretch
constraints. The [translation control](../examples/mesh.json) starts at
(0,0), (2,0), (0,1). Its vertices move at (1,2) for four quarter steps.
Expect area 1, lengths 2, 1 and √5, and final vertices (1,2), (3,2),
(1,3). The [two-face sheet](../examples/mesh-sheet.json) pins its base,
moves the top corners with different inverse masses and projects the
diagonal in a second group.

From an installation with the bin directory on PATH and PREFIX set to
its root, use the following commands in a fresh workspace.

```sh
examples="$PREFIX/share/biosphere/examples"
biosphere project mesh "$examples/mesh.json" > triangle.json
biosphere project plan "$examples/mesh-project.json"
biosphere project submit sheet-project "$examples/mesh-project.json"
biosphere project run sheet-project
biosphere project inspect sheet-project membrane/sheet
biosphere project export sheet-project sheet-history
biosphere project history sheet-history membrane/sheet
```

For a continuation, copy the original model, increase only `steps`, and
pass the prior report as a second argument to `biosphere project mesh`.
The new step count is an absolute horizon. The solver replays the
prefix, requires an exact match including the residual history, then
continues from the verified positions and velocities. Preserve the
previous file. An interrupted project publication can be resumed from
the frozen input. A complete report must replay before it is accepted.

## Model and step

Vertex and face IDs are zero-based array positions. All vertices must
belong to a triangle. Supply one constraint per undirected triangle edge.
Groups are integers from 0 through 63. The solver sorts by group and
endpoint IDs before hashing or computing. Endpoint order and input
constraint order have no effect. Adjacent faces traverse a shared edge
in opposite directions. Select `ccw` or `cw` for the whole mesh.

Positions and rest lengths use model length units. `min_length` and
`min_area` are strict lower bounds on lengths and absolute areas in
length and squared length units respectively. The orientation-adjusted
area is half the signed cross product, negated for clockwise models.
An initial zero edge, collinear triangle or wrong winding fails validation
before the first projection. For a negative control, replace the last
vertex position of the translation model with [1,0]. The CLI exits 2.

1. Predict every position as position plus velocity times `dt`.
   Fixed vertices require zero velocity and zero inverse mass.
2. For each iteration visit groups in ascending order. Read a single
   snapshot per group. For edge i,j with length L, rest length R and
   inverse masses w, vertex i receives the unit vector toward j times
   (L − R) × wᵢ / (wᵢ + wⱼ). Vertex j receives the opposite direction
   weighted by its own share. Skip pairs of fixed vertices.
3. Sum each vertex's contributions with `math.fsum` and divide by the
   group's maximum active degree, at least one. Apply all corrections
   simultaneously. Record the divisor, skipped pairs and maximum
   absolute active length error after this group. Later groups can
   change an earlier residual. The iteration count is fixed.
4. Validate prediction and every group before proceeding. After all
   passes, derive velocity from corrected displacement divided by `dt`
   and commit the whole step.

## Reading a rejected step

Exit 1 returns a report with the last committed state. Project tasks
stop and retain this evidence. `failure` contains tentative positions,
tick, iteration, group, areas, lengths and masks. Iteration zero means
prediction. Face mask 1 indicates an area at or below the degeneracy
threshold in magnitude, 2 an inversion. Edge mask 1 marks an undefined
or too-short direction in canonical constraint order. Vertex mask 1
marks a coordinate outside ±10¹². Zero means clear. The catalog retains
masks on reindex. Offline history retains the full attempted geometry.
A rejected report cannot serve as a continuation checkpoint.

## Resource limits

The CPU reference admits up to 4,096 vertices, 8,192 triangles, 12,288
constraints, 128 iterations per step and 4,096 group passes overall.
The prediction and projection scans together may visit at most two
million vertex, edge and face entries. Plans include scratch counts,
constraint visits and a compact report size bound. Project admission
reserves 256 MiB host and 64 MiB disk per task by default.

The [installed contract](../tests/contract/mesh.py) covers the largest
vertex index, weighted corrections, pinned edges, inversion during
projection, rollback after a successful tick, replay and offline export.
The CPU reference uses binary64 arithmetic. Collision handling,
continuous nonintersection between steps and 3D materials are outside
this model.

## Device projection

```sh
bin=build/macos-metal/biosphere
"$bin" project mesh examples/mesh-sheet.json --backend metal > build/sheet-metal.json
"$bin" project families --run SUB11 --backend metal
ctest --preset macos-metal -R '^mesh_metal$' --output-on-failure
```

CPU remains the default. The standalone command and Studio family
selector can choose an installed Metal, CUDA or ROCm worker. Project
campaigns still run the CPU reference. Use the same worker for a
continuation. The prefix must replay exactly, including the placement
metadata, geometry and residuals. Studio's spatial inspector also
replays device reports with that backend before displaying the committed
or rejected geometry. Missing workers and altered reports fail closed.

The host predicts positions, checks geometry and computes edge
displacement, length and stretch error in FP64. Each Jacobi group uses
two device dispatches. The first normalizes displacement and computes
opposite inverse-mass corrections. The second accumulates each movable
vertex's corrections in canonical edge order with compensated FP32
summation. The host combines the sum and residual in FP64, divides by
the group maximum degree, applies the displacement and checks all masks
before continuing. Fixed pairs contribute no corrections. Nonzero packed
inputs below the normal FP32 range are rejected. Rounding can change a
decision near a degeneracy threshold.

For N vertices and M constraints in the largest group, host and device
each use a packed buffer of 4 × (12M + 5N + 1) bytes. This excludes JSON
transport, incidence lists and driver overhead. Prediction can reject
a step before any device dispatch. The report retains the rejected
positions and masks alongside the last committed state.

The [M1 Pro receipt](../benchmarks/receipts/mesh-metal-m1-pro.json)
covers eight [device comparisons](../tests/contract/mesh_device.py).
The largest observed absolute difference was 3.38 × 10⁻⁹ on the pinned
sheet, within the 10⁻⁵ test tolerance. The tested rejection masks matched
exactly. The [Qt contract](../tests/contract/spatial.py) accepts
`--qt --device metal` to inspect an inverted projection after installation.
Physical CUDA and HIP qualification remains open.
