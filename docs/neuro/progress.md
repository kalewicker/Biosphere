# Biosphere 2.0 progress audit

**Snapshot at [0ec77c1](https://github.com/kalewicker/Biosphere/commit/0ec77c10573d0ac0222d5a702f63a5f59cca8bbf).** Six features have a working minimum demonstration, 17 have partial evidence and 86 still need a demonstration under their own contract. No feature has an independent approval receipt. All eleven cumulative release gates remain open.

[109-item ledger](progress.csv) · [Recheck results](../../benchmarks/receipts/neuro-progress-0ec77c1.json) · [Earlier 127-item inventory](audit.csv)

The ledger gives the gate, evidence profile, direct dependencies, assessment, repository paths and outstanding check for each ID. Paths are relative to the repository root. The source package and its original status fields remain unchanged. This engineering audit credits work across all ten introductory steps, including one historical bridge that remains blocked.

## Decisions

1. **Review R00 first.** CORE01 can enter review now. Once reviewed, CORE02 and CORE03 can follow independently. MTL01 follows CORE02. The baseline, device policy, versioned point schema and installed probe have working examples. Each still needs a reviewer different from the implementation owner and a passing receipt with the required evidence roles.
2. **Start the next implementation with CELL01.** Preserve the old rate learner and add the missing Boolean, affine, saturation and continuous-leak checks. Test XOR, conflicting writes, reset and step refinement on CPU and Metal. CELL01 is a prerequisite of 77 later items, including the already demonstrated LIF solver. This count measures reach through the graph, not expected effort.
3. **In parallel, finish MTL02 and CORE05.** MTL02 reaches 72 later items. Stall a reader, force stale buffer reuse and show bounded allocation. For CORE05, corrupt the newest durable checkpoint and recover the previous complete generation. A rejected JSON checkpoint alone cannot demonstrate recovery.
4. **Keep reference acquisition separate from solver work.** CORE06 needs an installed replay-only journey for incomplete state. RED01 still lacks the approved historical physical recording and calibration. The [V4-062 reader](learning-archive.md) checks stored learning outcomes. Its lookup results cannot establish electrical or calcium trajectories. Replacing the historical target would require an explicit scope change.

## Coverage by release

The table counts each ID once at its assigned gate. The release decision also requires every earlier gate. Coverage is a manual judgment about demonstrated behavior. It is not weighted by effort or used as a percentage of product completion.

| Gate | Scope | Demonstrated | Partial | Related only | Gap | Total |
|---|---|---:|---:|---:|---:|---:|
| R00 | Baseline | 4 | 0 | 0 | 0 | 4 |
| R11 | Point circuits | 2 | 11 | 1 | 3 | 17 |
| R12 | Biophysics | 0 | 1 | 7 | 7 | 15 |
| R13 | Reduction | 0 | 0 | 3 | 4 | 7 |
| R14 | Development | 0 | 1 | 4 | 2 | 7 |
| R15 | Cell environment | 0 | 0 | 5 | 5 | 10 |
| R16 | Bodies and worlds | 0 | 0 | 9 | 1 | 10 |
| R17 | Controller families | 0 | 1 | 8 | 4 | 13 |
| R18 | Cognitive tasks | 0 | 0 | 4 | 4 | 8 |
| R19 | Dynamics and evolution | 0 | 3 | 8 | 0 | 11 |
| R20 | Integration and release | 0 | 0 | 4 | 3 | 7 |
| **Total** | | **6** | **17** | **53** | **33** | **109** |

- **Demonstrated** maps to Implemented. The minimum case works in the scope shown. CORE01–04, MTL01 and CELL02 are here. CORE04 covers the point scheduler. CELL02 has an unresolved CELL01 dependency.
- **Partial** maps to 16 Active and one Blocked (RED01). Some behavior directly meets the requirement. Missing variants, provider evidence or controls remain explicit.
- **Related only** and **Gap** map to Planned. Related work offers a reusable component or older fixture. A gap means the audit found no direct demonstration or sufficiently close test to cite. Neither classification proves the behavior impossible or absent from every external plugin.

## Next release boundary

R11 has 17 items. Together with R00 it needs 21 independent approvals.

| IDs | What works | What still distinguishes acceptance |
|---|---|---|
| CORE04–06 | Ordered point delivery, CPU/Metal transfer, capability refusals | Durable recovery and a legacy neural report with unsupported actions hidden |
| MTL02–04 | Shared/private state, ring contention, LIF timing and missing-kernel refusal | Slow reader and stale slot tests, alternative event paths, AdEx, skewed fan-in and fuller profiling |
| CELL01–04 | Legacy recurrent rate model and analytical LIF tests | Complete N0–N2, then test adaptive exponential and quadratic models independently |
| SYN01–04 | Delayed currents, pair and triplet timing, signed reward and masks | Conductance reversal, release and short-term state, rate-rule family and learning restart coverage |
| RED01 | Synthetic playback and provenance rejection | Historical source playback with independently pinned calibration |
| UX01–02 | Linked clamp, spike raster and matched suppression | Native save dialog, interaction evidence, plastic weight inspection and a stale branch action |

## Dependency routes

These are prerequisite closures, not calendar estimates. Independent review remains necessary even where implementation evidence exists.

| Target | Earlier IDs | Demonstrated | Partial | Related or gap |
|---|---:|---:|---:|---:|
| CELL08 active dendrites | 13 | 6 | 4 | 3 |
| SYN07 local calcium modulation | 19 | 6 | 6 | 7 |
| RED02 physical five-site comparison | 23 | 6 | 8 | 9 |

For **active dendrites**, complete the rate-to-LIF prerequisite chain and MTL02 → MTL03 → MTL05. The latter needs channel and branched-solver oracles on Metal. CELL05 joins those paths. CELL06 and CELL07 then supply extended mechanisms and cable validation for CELL08. The [passive CPU cable](cable.md) is a useful reference for this work. RED01 is outside this chain.

For **multicompartment learning**, add CELL09 after CELL08. In parallel, SYN01 → SYN02 → SYN04 builds the delivery and learning chain. SYN05 combines SYN01 and CELL09. SYN07 needs both SYN04 and SYN05. A physical five-site comparison adds MTL06 and CORE06 → RED01. The registered target is RED02. No registered item makes a V4-062 score audit equivalent to RED02.

**Release coverage risk.** CAP03 has 92 transitive prerequisites. Sixteen required IDs fall outside that ancestry, including the independent solver checks and adaptive boundary qualification. Keep using the cumulative R20 check over all 109 items. The omitted ancestry comprises CELL03, CELL04, CELL10, CELL11, SYN06, RED08, DEV03–05, ECO02, ECO05, ECO06, BODY03, BODY04, WORLD04 and IO02. The audit changes no dependencies.

## Evidence and limitations

- The frozen scope, original CSV and 12 supplement registers agree on all 109 IDs. The checker found no cycle or dependency on a later gate. A separately annotated private ledger passed the package metadata checker. Each release query returned the expected open-gate status of 2.
- The existing Apple Release build passed 118 of 118 selected CTests out of 217 registered. The selection includes all 103 distinct tests named in the earlier inventory and 15 additional checks. Eight selected tests carried the hardware label. The [receipt](../../benchmarks/receipts/neuro-progress-0ec77c1.json) records the selection and installed executable and shader hashes. This was an incremental build. The earlier clean-build evidence remains bound to its original source.
- The installed sparse CPU and Metal results and Life trace digest matched the preserved baseline. The exchange evaluator accepted all 12 required Apple routes. The other 36 routes are deferred. The current installed point probe used the recorded shader without fallback. Earlier measurements remain tied to their respective builds.
- Separate offscreen Qt tests passed at 200% scaling for the legacy UI18 journey and the NeuroLab rig on CPU and Metal. The legacy baseline had classified UI18 as unavailable in that configuration. The rig substitutes a temporary save destination. Actual monitor removal, a physical display and an independent usability review remain untested.
- The crossover receipt audit and rejection controls passed. No timing campaign or private learner study was repeated. An evidence path identifies a relevant implementation or test, not necessarily a test run during this snapshot. Evidence for all named variants is still required before promotion.

## Recheck

From the repository root, run these without the private package to validate the graph, referenced files, baseline comparisons and negative controls.

```sh
python3 -I -B benchmarks/neuro_progress.py
python3 -I -B tests/contract/neuro_progress.py
```

With the original local specifications, add the following command to compare the registers and write a new annotated copy under the ignored build directory. Choose an unused output name. It leaves the original package intact.

```sh
python3 -I -B benchmarks/neuro_progress.py --package build/neuroplan/biosphere_2_0 --export build/reviewed-features.csv
```

The checker is specific to this audit. It verifies consistency and coverage. It cannot confer scientific or independent approval.
