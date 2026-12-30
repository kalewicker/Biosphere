# E10 · What persists across frames?

The [comparison design](../protocols/specimens-e10.md) and [fixed inputs](../examples/specimens-e10.json) were recorded at `58715ff`. The [CPU receipt](../benchmarks/receipts/e10-cpu.json) contains the forecast scores, restoration counts and all ten isolation outcomes.

For the no-code glider comparison, choose **Museum → Add E10 glider** in [Studio](studio.md#museum). The card uses the frozen E10 design and template detector.

## Reproduce and inspect

After building the CPU preset, run from the repository root. Use a fresh directory and a new HTML filename.

```sh
python3 -m science.specimens run campaigns/specimens
python3 -m science.specimens verify campaigns/specimens --html campaigns/specimens/inspector.html
python3 -m science.specimens replay tests/fixtures/e10-specimens.json
```

Open the HTML locally. Start at beacon tick 1, then compare ticks 0 and 2. Change to the field at step 13 and try halos zero and one. The inspector embeds checked observations and needs no server.

The run uses the native CPU Life and Gray–Scott workers. Verification regenerates all frames in Python using neighbor counts and a separately implemented FP32 stencil, repeating the detector and transplant analysis. The Python and native simulation paths are independent. Both use the same detector logic. Detached replay takes the [portable cards](../tests/fixtures/e10-specimens.json), validates their sources against regenerated scenes and restores their extracts on the native workers. No original campaign directory is needed.

Use [object attribution](object-attribution.md) to test how individual and paired interventions affect these tracking rules on a periodic CPU Life trace.

## Reading a track

In `claims.json`, each node is one detection. Its ID gives the scene, detector version, time and local ordinal. Follow parent and child links to track continuity, since ordinals can change at the torus seam. The confidence of 1 indicates an exact match to the detector definition. It assigns no probability to persistent identity. Each candidate link records intersection over union of the two masks. An unmatched endpoint or empty frame leaves a gap. Forecasts with missing detections abstain.

At tick 6 the single glider shares no sites with its initial mask. Successive masks overlap throughout. The twins maintain separate links even though their phases and velocities agree. The beacon alternates between one and two Moore components for 12 splits and 12 merges. Its two-phase template remains one detection throughout.

| Scene | Stationary component forecast | Translated cycle forecast |
|---|---:|---:|
| Single glider | 0/12 | 12/12 |
| Two gliders | 0/12 | 12/12 |
| Beacon | 6/12 | 12/12 |

These are whole-mask matches at ticks 13–24. The motion assumption changes along with the detector. The perfect scores show that the short cycles continue on these fixtures. They cannot identify a uniquely correct partition or measure performance on unseen pattern families.

## Restoration and context

All four intact specimens matched all 13 frames including the extraction boundary. A translated glider matched again after inverse displacement. In the field the absolute contour disappears at step 13. A contour relative to the fading peak still exists at step 16.

For each step-4 extract both channels outside the periodic square were reset to U = 1 and V = 0. Peak V was measured at the original peak site, fixed throughout. The random control selected the neighboring site directly below it. The regions overlap and provide one paired comparison.

| Halo radius | Sites | Peak first below 0.01 | Maximum peak V error | Control first below 0.01 |
|---|---:|---:|---:|---:|
| 0 | 1 | 10 | 0.0113 | 6 |
| 1 | 9 | 13 | 0.000326 | 11 |
| 2 | 25 | 13 | 0.00000538 | 11 |
| 3 | 49 | 13 | 0.0000000177 | 11 |
| 4 | 63 | 13 | 0 | 11 |

At step 12 the isolated peak failed the persistence check while the intact peak passed. The intact random site had already dropped below threshold at step 11. Only the full grid reproduced every field value exactly. Smaller extracts can preserve an endpoint while changing the trajectory.

The archive keeps raw frames in `recordings.json`, provenance and selected sites in `specimens.json`, translation evidence in `translated.json`, and every extract, center trace and replay hash in `transplants.json`. The report links these records by digest. The fixed CPU assay does not cover arbitrary recordings, hardware equivalence or causal tests of autonomous organization.

## Competing identities

[MET10](../science/specimens/identity.py) adds a separate CPU audit. The
original E10 receipt and specimen cards remain unchanged.

```sh
bin=build/cpu-dev/biosphere
"$bin" project identity > build/identity.json
"$bin" project identity --verify build/identity.json
ctest --preset cpu-dev -R '^(competing_identities|specimens_e10)$' --output-on-failure
```

The audit records two gliders and, in a second scene, two beacons on
a periodic 16 by 16 Life grid. All detectors see the same frames within
a scene. The verifier regenerates each frame and isolated continuation
with the Python Life rule and repeats the analysis.

* Components use eight-neighbor connectivity. Template detections use
  translated phases of isolated E10 seeds.
* The process detector groups sites within two Moore steps, allowing a
  one-cell gap. It searches the most recent eight frames for the shortest
  period from one to four with a consistent integer translation and
  overlap between successive masks. The first seven frames are warmup.
* An occupancy pair records site and first tick of uninterrupted life.
  A tick-zero pair may predate the recording. Death followed by a birth
  at the same coordinate starts a new pair.

For successive detections of the same family, consider translations by
up to two sites per axis that yield overlap. Minimize Manhattan travel
plus twice the size of the aligned symmetric difference. Add the unaligned
symmetric difference to obtain the link cost. Equal alignment costs prefer
shorter travel and then lexicographic offsets. Retain every overlapping
association, including smaller children, plus all mutually minimum-cost
associations including ties. The resulting graph expresses alternatives.
A link alone cannot establish causal descent.

### Held-out isolation

Tick 13 captures a disconnected beacon phase. For each detector form a
second partition by passing each group's lowest row-major site to the
next group in detection order, wrapping at the end. This preserves group
sizes and the combined live mask. Run every capture group and its matched
alternative alone on a blank torus. For ticks 14–24, follow **all**
links in the intact graph. An exact hit requires the isolated mask to
equal the nonempty union of reachable detections. Each comparison stores
the candidate score first and the alternative second. No future frames
enter the capture partition or motif fit.

| Scene and definition | Capture groups | Exact frames per group | Alternative |
| --- | ---: | ---: | ---: |
| Gliders, each detector | 2 | 11/11 | 0/11 |
| Beacons, components | 4 | 0/11 | 0/11 |
| Beacons, templates or processes | 2 | 11/11 | 0/11 |

At tick 17 neither glider retains a continuously live capture cell.
Both still exhibit a period-four process moving by one site along each
axis. At tick 12 each beacon component has two equally ranked children
at tick 13. Both lead to the same reunited component at tick 14. The
period-two process spans both pieces. The zero component score records
the failure of either piece alone to reconstruct that reunion. This
comparison uses one deterministic alternative per group and supports
claims only about these scenes and definitions.
