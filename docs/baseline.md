# Scientific baseline and causal correctness audit

**v0.1 remains open at M04.** This snapshot uses the original [design revision and acceptance criteria](v1-audit.md) and the [4fe75fc runtime](https://github.com/kalewicker/Biosphere/tree/4fe75fc32cae402c509402465bf1d530b49dfdca). The tag `baseline-4fe75fc` identifies the evidence commit. The [machine-readable baseline](../benchmarks/receipts/baseline-4fe75fc.json) identifies the runtime revision. The patch proposals do not change the release matrix.

On Apple silicon, the starting build passed 44/44 CPU tests and 11/11 Metal hardware tests. The hardware selection includes short qualification exercises. The new CPU baseline also matched when run from the Metal-enabled build with CPU placement. Its 15 trace digests cover 28,766 records counting repeated branch prefixes. Counts below refer to the specific evidence linked in each row. A pass covers the stated gate or section 19 fixture only. Partial means a required condition lacks evidence. Open milestones still need their predecessors even where the local gate has been demonstrated.

## Consolidated gates

| Gate | Status | Evidence and remaining boundary |
|---|---|---|
| M00 | Partial | [CPU CI and Metal probe](devices.md) available. Physical NVIDIA and AMD probes untested. |
| M01 | Pass | [External adapter](../tests/contract/check.py) runs three seeds and produces one report. |
| M02 | Pass for CPU fixtures | [Grid restore](../tests/contract/checkpoint_grids.py) and [graph recovery](../tests/contract/e03.py) reproduce continuations. General random stream guarantees remain open. |
| M03 | Partial | [Forced placement](../benchmarks/receipts/e02/matrix.json) lacks both Linux GPU families. |
| M04 | Open | v0.1 needs E01–E04 together. E02 is incomplete. |
| M05 | Open | [E05](../tests/contract/e05.py) works via CLI. The full no-code Studio comparison is missing. |
| M06 | Local gate met | [E06](../tests/contract/e06.py) and [E07](../tests/contract/e07.py) include a disjoint validation cohort. M05 still blocks promotion. |
| M07 | Partial | E08 and E09 have CPU evidence. [Accelerator coverage](devices.md) remains incomplete. |
| M08 | Partial | [Specimens](specimens-e10.md) and CPU replay work. E11 lacks a completed heterogeneous queue. |
| M09 | Open | [Release qualification](release.md) lacks full installation, compatibility, endurance and target evidence. |
| E01 | Pass | [Recovery](../tests/contract/check.py) selects 1, 4, 9 once each from four attempts, retaining seed 2's failure. |
| E02 | Partial | [Archived matrix](../benchmarks/receipts/e02/matrix.json) has 12/48 passing, 36 unstarted. L1 and H1 are exact, F1 is bounded. |
| E03 | Pass | [H2](../benchmarks/receipts/checkpoint-e03-cpu-arm64.json) stops at 16, resumes to 32 and selects committed batches 4 or 5 across writer kills. |
| E04 | Pass | [Attached and headless](../tests/contract/e04.py) agree on counts and frames. First differences occur at ticks 25 and 28 respectively. Invalid treatment fails preflight. |
| E05 | Pass | [Life fork](../tests/contract/e05.py) preserves three histories, exact sham and replayable intervention. See the dense comparison below. |
| E06 | Pass | [Evaluator](../tests/contract/e06.py) covers seven histogram cases, 32 controls, missing observations, abstention and preservation of recorded inputs. |
| E07 | Pass | [Selection restart](../tests/contract/e07.py) reproduces selected IDs after pick 12. All 432 logical trials completed. |
| E08 | Pass | [Transfers](../tests/contract/e08.py) split equally in both orders. Six arms including four ablations give 144 exchanges, 1,536 unique transfers and portable continuation. |
| E09 | Pass | [Five arms × eight founders](../tests/contract/e09.py) have 40 exact continuations and frozen held-out scoring. Founders share the test deck. |
| E10 | Pass | [Competing claims](../tests/contract/e10.py) cover gliders, split/rejoin and field structure. Four restorations and ten transplants preserve failed isolation results. |
| E11 | Partial | [Mixed queue](../benchmarks/receipts/e11-mixed-partial.json) accepted 2/6. Late and duplicate submissions were exercised. Four real Linux GPU jobs remain unstarted. |
| E12 | Partial | [Installed SDK](../tests/contract/e12.py) checks external builds, observer, ABI, two placed rules and matching migrated export. Locally authored templates supply the external engine. Independent third-party adoption remains unverified. |
| E13 | Partial | [Relocation and short pilots](release.md) and [full-volume recovery](storage.md) leave clean target installations, 24-hour family and 72-hour mixed runs open. |

## Reproduction and coverage

After the [CPU build](../README.md#build-and-run), run either command from the checkout.

```sh
ctest --preset cpu-dev -R '^causal_baseline$' --output-on-failure
python3 benchmarks/baseline.py build/cpu-dev
```

The [runner](../benchmarks/baseline.py) builds temporary campaigns and compares the result with the committed receipt. Use `--write build/candidate.json` to inspect a separate candidate. It requires a new path and skips comparison. Review any differences before accepting a new baseline. The reference revision identifies the comparison target, independent of which binary directory the caller supplies.

* Native arrays contain SHA-256 of each serialized state, starting at tick zero except E05 suffixes starting at 12. Life uses dense snapshots for both boundaries. F1, the four successful F2 variants, H1, H2 including the cap transition and both organization arms are included. Trace digests cover ordered logical events including references, values, lifetimes and decisions. They exclude paths, worker binaries, attempt IDs, timing and device telemetry.
* E01 stores selected numerical results. BS-008 hashes the archived external graph. E06 hashes the normalized seven-case observation rows. E08 hashes each arm's full sequence of world and exchange records. E09 hashes each phase's state collection. E10 hashes each source frame. E12 hashes both CPU rule trajectories. Regulation hashes conditioning histories and challenge runs separately. Structured digests use [sorted compact JSON](../engines/coupled/study.py).
* E07 stores the ordered trajectory digest and the distribution of final live counts for each role. Master seed 70017 fixes the proposals. Seeds 101–103 yield 192 discovery runs through tick 8. Seeds 201–205 yield 80 parents, 80 controls and 80 perturbations through tick 24. Control suffixes duplicate parent evidence. E09 stores correct counts out of 256 on each task after B, paired by founder 901–908 for each arm. These fixed samples detect drift. They supply no new independent replications.
* E02, E03, E04, E11 and E13 reuse engine states or test infrastructure. Their delivery, crash and resource evidence remains in the linked tests and receipts. This inventory covers named reference worlds and profiles. Ad hoc generated SDK compositions, design simulations, invalid inputs and hardware-specific traces are outside the frozen CPU dataset. Cross-device field comparisons retain the [numerical bounds](../protocols/gray-scott-v1.md).

## What the causal checks establish

The [audit](../benchmarks/causal_record.py) checks logical events emitted by CPU replay. The existing replay compares reproduced artifacts with the original run. The audit additionally checks the contents of the event lists. Negative controls must fail for the specified reason.

| Question | Evidence | Limit |
|---|---|---|
| Does tracing change outcomes? | Ordinary and traced artifacts agree. Truncating a field frame breaks replay. | Disabled-recording overhead against the 5% target remains unmeasured. |
| Do writes reconstruct state? | Rebuilt dense Life, organization, F1, H1 and H2 frames match byte for byte, including headers. A missing no-op write and a damaged fork frame fail. | The fixture supplies clock and format metadata. No general checkpoint decoder is inferred. |
| Are reads sufficient? | Independent stencil geometry checks latest producers and boundary constants on every L1, organization and F1 update. Native one-step replays change every unlisted cell at two sites per L1 boundary and two F1 sites. Dropping a consequential input changes the result. Stale references fail separately. | Six perturbation probes. Logical cells include the Life center supplied by the trace builder. H1 records one whole batch. Removing its blocked rival fails. |
| Can a deletion explain the difference? | Site (4,3) is empty at tick 11 and born at 12. A separate Life calculation suppresses that birth and matches all 37 intervention grids. Every differing subsequent value has a differing input value. An unexplained change fails. | Native E05 records a birth followed by an edit. The deletion oracle agrees on state only. Arbitrary event suppression and competing rewrite deletion remain untested. |
| Does the sham align? | All 37 serialized suffix grids and 4,851 simulation records agree in value and identity. An intervention substituted for the sham fails. | The extra journal event changes producer indices. See [sham boundaries](causal-readiness.md#does-a-sham-fork-reproduce-its-parent). |
| Does a poke preserve unrelated identities? | Across 4,851 aligned Life records, 3,332 IDs and 348 values change. Every ID difference coincides with changed input versions. A fabricated ID fails. | Including the explicit edit in a sham versus treatment comparison adds one to both counts. Life makes no random draws. Stochastic alignment remains untested. |

A changed input version can propagate through an unchanged value. Counting every changed ID as a measured effect would overstate the observed response. Only the bounded CPU fixtures passed these checks. The remaining priorities are a genuine no-op fork for growing graphs and neural state, finer records for rewrite competition, and tests of draw alignment before stochastic attribution.

## Design reconciliation

The [F1 protocol](../protocols/gray-scott-v1.md) gives separate horizontal and vertical references. Three other proposals require runtime decisions. Preserve existing recipe and state contracts until their migrations have tests.

* [Project cancellation](../runtime/project.py) handles queued tasks and pause stops new admissions. Worker transitions from queued or preparing to stopped and from paused to failed need distinct persisted reasons and recovery tests.
* [Recipe v1](../protocols/study-v1.schema.json) is closed. Prediction, alternative, minimum effect, failure handling and confirmation set need compiler validation and a versioned identity decision.
* [Histogram coverage](../science/measurements/histograms.py) records incomplete samples. An instrument that exhausts its budget needs an explicit saturation result and examined versus eligible counts. Missing observations must stay distinguishable from measured zeros.
