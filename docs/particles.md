# SUB05 particle dynamics

The [CPU reference](../engines/particle/system.hpp) advances a two-dimensional
system in double precision. Supply a rectangular extent, cutoff, time step,
periodicity and pair cap. The state holds stable unsigned IDs and parallel
arrays of positions, velocities, masses, radii and contact stiffnesses.
Coordinates start in the half-open domain. Mass, radius, stiffness, spring
rest length, domain dimensions, cutoff and time step must be positive
and finite. The reference accepts up to 65,536 particles and 65,536 bonds.
The default pair cap is 65,536.

`evaluate` returns sorted ID pairs at or inside the cutoff, forces in input
slot order and the number of coincident pairs. An occupied-cell index
searches the home cell and eight neighbors. Single-bin dimensions and
wrapped neighbors can alias, so the search visits each physical cell once
per particle. Only the lower ID emits a pair. Each periodic displacement
takes the minimum image, retaining its sign at exactly half a box.

Overlapping disks repel along the line of centers with force magnitude
equal to overlap times the smaller stiffness. The cutoff truncates contacts
even for large disks. Coincident centers use positive x from the lower ID
to the higher one. A separate sorted pass adds Hooke springs between
unique ID pairs even beyond the cutoff. Both passes accumulate equal and
opposite forces. There is no external drive or damping.

`advance` returns a new state after updating velocity then position with
the new velocity. Periodic positions wrap. A fixed-domain escape, invalid
input, nonfinite update or exhausted pair budget fails the step and leaves
the original state intact. Dense neighborhoods can require quadratic work.

The [contract](../tests/contract/particle.cpp) compares 17 particles with
exhaustive enumeration at four cutoffs with and without wrapping. It checks
the 0.1 and 9.9 seam on a length-10 axis, hand-computed velocities and
positions, a long bond, coincident centers, duplicate IDs and bonds,
invalid masses and a dense 136-pair capacity boundary. Force components
and total momentum after 500 bonded steps use an absolute tolerance of
1e-11 on this fixture.

```sh
cmake --build --preset cpu-dev --target particle-test
ctest --preset cpu-dev -R '^particle_cpu$' --output-on-failure
```

The [B07 transport workload](release.md#sys27-field-and-particle-transport)
couples this reference to CPU and Metal fields with an optional live
viewer. The standalone force worker below is separate from campaign placement.

## Particle recipes

```sh
biosphere substrate examples/particles.json > particles-out.json
echo '{"kind":"particle","steps":4}' > continue.json
biosphere substrate continue.json particles-out.json > continued.json
biosphere substrate examples/particles-null.json
biosphere substrate examples/particles-invalid.json
```

The [example](../examples/particles.json) starts two disks across a
periodic seam. Their distance is 0.2. The first step moves their centers
from 0.1 and 9.9 to 0.11 and 9.89. The fixed-wall control removes the
contact. The final command deliberately exceeds a zero pair cap and
fails without a partial result. Studio exposes both valid runs under
**Home → Traces → Particles**.

The CPU adapter accepts 1–1,024 bodies, up to 4,096 springs and 1–256
steps per request. A spring uses `a` and `b` IDs, `rest` length and
`stiffness`. The contact buffer holds at most 65,536 pairs. Each run
allows 65,536 recorded positions and 16,777,216 possible pair checks
across its steps. The estimate uses all unordered pairs as an upper
bound. Frames give actual nearby and coincident pair counts for each
outgoing update. Positions follow the returned ID order.

The versioned checkpoint retains the absolute tick, world parameters,
bonds and all body properties. Subsequent requests supply only the kind
and step count. The [CLI test](../tests/contract/substrate_cli.py) compares
a 5+7 split with a continuous 12-step trajectory and rejects a changed
checkpoint. This verifies same-host CPU replay only.

## Device forces

Use **Home → Substrate examples → SUB05 Particle** to select an installed
worker. The CLI accepts the same graph and particle backend names
(`metal`, `cuda`, `rocm`). Omit the option for the FP64 CPU reference.

```sh
biosphere project families --plan SUB05 --backend metal
biosphere project families --run SUB05 --backend metal
biosphere substrate examples/particles.json --backend metal > first.json
echo '{"kind":"particle","steps":4}' > more.json
biosphere substrate more.json first.json --backend metal
```

The `particle.force32.v1` worker keeps validation, spatial bins,
minimum-image displacement, overlap tests and sorted pair enumeration
on the CPU. Each active contact and spring gets one device lane. The
next dispatch gathers signed contributions in canonical order per
particle. It runs even when no contact or spring is active. The host
combines high and residual force components in FP64, advances velocity
and position, then checks boundaries. A request for a missing device fails.

For N particles and M active contacts plus bonds the shared array uses
`4 × (8M + 5N + 1)` bytes. Two signed incidence entries per interaction
reference the same force. Integer offsets remain exactly representable
within the CLI caps. Preflight uses the maximum possible M. Placement
reports peak logical device buffer size and dispatch count. Nonzero
force inputs outside absolute magnitudes 1e-18 through 1e18 are rejected.
The checkpoint schema includes the force profile and backend. Use the
same provider to resume. CPU and device checkpoints are incompatible.

### M1 Pro verification

The [hardware contract](../tests/contract/particle.py) compares first-step
pairs and forces with independent all-pairs enumeration. It checks every
position, tick and pair and coincidence count against the CPU trajectory,
plus final velocity and total momentum. The five 12-step fixtures use
an absolute limit of 1e-5 per numeric component and exact discrete counts.
Midpoint continuation must reproduce all frames and the final checkpoint
exactly on the same provider. The contract also rejects insufficient pair
capacity, nonpositive mass, mixed checkpoint profiles and changed state.

An initial FP32 sum split equal positions in the 17-body coincident case.
At tick one the CPU counted seven coincident pairs and Metal counted one.
Retaining TwoSum residuals restored agreement under the original checks.
The [M1 Pro receipt](../benchmarks/receipts/particle-metal-m1-pro.json)
covers the periodic seam, fixed-wall null, bonded cloud, reversed storage
and 136 coincident pairs. The bounds apply to these fixtures only.
Near decision thresholds other trajectories can diverge. No speedup,
campaign placement or physical CUDA or HIP qualification is claimed.

```sh
ctest --preset macos-metal -R '^particle_metal$' --output-on-failure
```
