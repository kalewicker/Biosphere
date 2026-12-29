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
