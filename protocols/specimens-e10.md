# E10 v1 · Identity and context

Use the [fixed scenes](../examples/specimens-e10.json) as CPU engineering checks. No optimization or selection across outcomes. Run all scenes and preserve all mismatches.

## Claims and forecasts

Observe binary occupancy only. Use periodic Moore components linked by shared sites in successive frames. Retain every candidate, including one-to-many and many-to-one links. Compare with exact translated phase templates learned from the first cycle of the isolated glider (four frames) and beacon (two). Require an empty one-cell Moore margin, allow disconnected templates and distinguish simultaneous occurrences by position. Repeated three- and four-cell fragments have no independent identity labels. Use detector-local IDs only. Record ambiguous matches and gaps. Link strengths describe spatial overlap, not calibrated identity probabilities.

For each Life scene fit through tick 12 only. Freeze two forecasts for ticks 13–24. Components persist at their last observed sites. The template forecast continues the shortest exact translated cycle, searching periods one through four and resolving translation ties by shortest toroidal displacement then coordinate order. Abstain if no cycle fits the full prefix. Score exact occupied-set matches and intersection over union per tick. These are observable persistence predictions. The assay has no ground truth for metaphysical identity. Check for replacement of every initially occupied site and distinguish the two simultaneous gliders even though they share a shape.

## Specimens

Capture the five-site glider at tick 12 across the periodic seam. Paste on a blank compatible torus, first in place and then shifted by (5,4). Require exact agreement of every suffix frame after undoing translation. Preserve the beacon and both gliders in place and check their entire suffixes too.

Use the Gray–Scott F1 field. Track V at or above 0.01 and separately at or above half the positive frame peak. Extract the step-4 maximum V site (row-major tie break) and square periodic halos of radius 0 through 4. Compare to the same sizes around one uniformly sampled nonpeak site using Python Random with the fixed seed. Copy both channels, fill other cells with (1,0), keep original coordinates and replay through step 16. Compare each center against its own intact trajectory. Report whether V reaches 0.01 at step 12, first loss below threshold, peak absolute V error and exact center and whole-world agreement across the suffix. Count an initially absent control as absent. A failed isolation remains a result. Require byte-exact intact checkpoint replay before testing extracts.

These fixtures measure finite pattern persistence and sensitivity to removed context. They do not demonstrate autonomous individuality, independence of overlapping controls or sustained self-maintenance.
