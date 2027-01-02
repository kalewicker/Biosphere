# Implementation status

See the [consolidated gates and causal baseline](baseline.md) for the current M00–M09 and E01–E13 assessment, reproducible state hashes and sham comparisons.

[H2 birth identities and paired draws](../protocols/rng-v2.md) persist growing-edge identities across restores and compare priority draws after suppressing one birth.

See the [plan-to-code audit](v1-audit.md) for the milestone dependencies, release blockers and reproduced recipe issues. These rows describe individual fixtures.

## Current product work

[Metal preflight reuse](release.md#reusing-metal-preflight-and-verified-observations) reduced short Gray–Scott campaign time by 41.73% at the paired median on the M1 Pro. Reusing verified sample histories reduced paired reconstruction time by 4.03%. The 4,096-step overhead medians of 10.49% on CPU and 13.68% on Metal leave SYS27 open.

[Metal field validation and campaign startup](release.md#metal-field-validation-and-campaign-startup) reduced combined Metal advance and validation time by 8.97% in paired M1 Pro measurements. Short campaigns improved by 4.92% on CPU and 1.87% on Metal. Long campaign overhead remains above 5% at 9.68% on CPU and 14.55% on Metal.

[Contiguous field validation](release.md#contiguous-field-validation) reduced median paired CPU validation time by 19.74% on the M1 Pro. Metal showed no consistent gain. Separate 4,096-step campaign overhead medians were 10.49% on CPU and 21.09% on Metal. The 5% target remains open.

[Concurrent field indexing](release.md#overlapping-field-segment-publication-and-indexing) reduced median paired reconstruction time by 6.75% on the M1 Pro. A failed page check rolls back the SQLite transaction. Full 4,096-step campaign overhead remains above the 5% target at 11.07% on CPU and 18.90% on Metal.

[Ordered hypergraph rewrites](devices.md#ordered-hypergraph-rewrites) now support pinned CPU thread counts. Scalar and threaded tests compare match decisions, checkpoints, birth IDs, resource stops and restored continuations. Four threads delivered 2.44× to 3.21× the single-thread median throughput across six M1 Pro sparse B03 workloads. Dense campaign speedups remain unmeasured.

[Threaded CPU grids](devices.md#threaded-cpu-grids) support explicit CPU thread counts for Life and Gray–Scott. Four-thread M1 Pro campaigns matched scalar histories and snapshots with median speedups of 2.72× and 1.68× respectively. The overhead and accelerator gates remain open.

[SYS28 first-use reviews](walkthroughs.md#record-a-review-locally) now check saved artifacts for all four tasks in an installed package. The rehearsal used synthetic outcomes. Fresh-user observations remain outstanding.

[Field reconstruction and timing correction](release.md#field-reconstruction-and-timing-correction) measured a 30.24% paired median reduction against `acfb195` with matching reports, segments and SQLite contents. Long field overhead was 11.52% on CPU and 11.20% on Metal. The 5% target remains open.

[Long Gray–Scott campaigns](release.md#long-grayscott-campaigns) support 4,096 steps with bounded writes and full center histories. M1 Pro paired process overhead was 17.22% on CPU and 18.17% on Metal. The 5% target remains open.

[Long Life campaigns](release.md#long-life-campaigns) support 4,096 ticks, pinned recovery and indexed count queries. The M1 Pro paired process overhead medians were 3.72% on CPU and 3.87% on Metal. The spread and the Metal inner-loop comparison leave qualification open.

[Gray–Scott validation](release.md#grayscott-validation-cost) reduced median paired campaign time by 7.58% on CPU and 7.29% on Metal on the M1 Pro. Both updated overhead medians remain above 5%.

[Linux x86_64 CPU evidence](release.md#linux-x86_64-cpu-evidence) covers B01–B08 with virtual presentation and two one-minute E13 pilot windows. The installed worker hash matches the cost suite.

[Campaign overhead](release.md#campaign-overhead) exceeded 5% in all four 256-step M1 Pro comparisons. The matched minimal loops reproduced all 48 endpoints. Long-run qualification remains open.

[SYS27 mixed throughput](release.md#mixed-throughput-investigation) reproduced a 10.64% median paired slowdown against c890e63 on M1 Pro. Waking on child exit reduced the gap to 4.59%. All frame hashes agreed across both comparisons.

[SYS27 endurance evidence](release.md#verify-an-endurance-attempt) now includes per-sample RSS and step counts, mixed-cycle frame digests and separate checks for the 24-hour and 72-hour windows. A short pilot cannot satisfy either gate.

[SYS28](release.md#installed-walkthroughs) ships starter, external adapter, recovery and SDK exercises. The installed guide passed automated rehearsal on macOS arm64. Fresh-user walkthroughs remain open.

[SUB12 device matching](symbolic.md#device-matching) reproduced CPU traces, work limits and occurrence paths on M1 Pro Metal. CPU and Metal exchanged checkpoints. Physical CUDA and HIP tests remain open.

[SUB11 device projection](mesh.md#device-projection) passed eight CPU comparisons on M1 Pro Metal. The installed Qt inspector replayed the rejected projection and retained the inversion mask. Physical CUDA and HIP tests remain open.

[SUB10 device growth and traversal](recursive.md#device-growth-and-traversal) matched CPU checkpoint bytes, ordered query counts and capacity stops through 524,289 nodes on M1 Pro Metal. [Linux CI](https://github.com/kalewicker/Biosphere/actions/runs/52946990251) compiled the recursive workers. Campaign placement and physical CUDA and HIP runs remain open.

[SUB09 sparse recurrence](substrates.md#sub09-device-recurrence) passed ten CPU comparisons on M1 Pro Metal, including exact same-provider split replay and frozen weights. [Linux CI](https://github.com/kalewicker/Biosphere/actions/runs/52917634347) compiled the neural workers. CUDA and HIP hardware checks remain open.

[SUB08 batched execution](substrates.md#sub08-batched-execution) matched CPU checkpoints, child identities and messages on M1 Pro Metal. The CLI and Studio support explicit provider selection. [Linux CI](https://github.com/kalewicker/Biosphere/actions/runs/52917080897) compiled the VM workers. Campaign placement and physical CUDA and HIP checks remain open.

[SUB07 device reservations](tokens.md#device-reservations) passed on M1 Pro Metal with exact CPU agreement and checkpoint exchange. The host retains ledger reconciliation. [Linux CI](https://github.com/kalewicker/Biosphere/actions/runs/52916561292) compiled CUDA and HIP workers. Hardware checks remain open.

[SUB06 integer allocation](agents.md#device-allocation) passed the physical M1 Pro Metal contract with exact grant, receipt and checkpoint agreement. The [Linux builds](https://github.com/kalewicker/Biosphere/actions/runs/52906514216) verified CUDA and HIP compilation for graph, particle and agent workers. All three still require physical Linux receipts.

[SUB05 device forces](particles.md#device-forces) passed the M1 Pro Metal contract including exhaustive first-step forces, exact same-provider continuation and the dense coincidence regression. CPU binning and FP64 integration remain on the host. Physical CUDA and HIP receipts remain open.

[SUB03 device reduction](devices.md#directed-graph-reduction) reproduces the CPU multigraph example, null and four additional valid cases on M1 Pro Metal. CUDA and HIP sources share the reduction kernel. Physical CUDA and HIP results remain unverified.

[LIB06](extensions.md#portable-research-templates) transfers the four research templates between fresh installation prefixes on one host. The receiver verifies inputs, preserves experiment IDs and diagnoses missing or incompatible optional SDK providers. Two partial and nine hardware rows remain in the [supplemental register](supplemental.md).

[LIB05](gallery.md#substrate-examples) checks twelve CPU examples during the default build and launches the same recipes from Studio.

[SUB16](extensions.md#event-only-engines) adds the external event-only example, a queue timeline and [CPU particle replay](particles.md#particle-recipes) in the trace inspector. All twelve examples now have [CPU controls and observation tables](gallery.md#cpu-controls-and-observations), logical work checks and a repeated CPU receipt. The [CPU preflight](gallery.md#cpu-family-preflight) checks packed workspace estimates and compact observation limits before launch. The [device selector](gallery.md#device-checks-for-all-twelve-families) now covers all twelve examples with two matching Metal passes. The [process memory benchmark](gallery.md#process-memory) passed 48 CPU and Metal launches on M1 Pro. Physical CUDA and HIP receipts remain open.

[MET13](instruments.md#standalone-analysis-sdk) ships a standalone C and Python segment reader and reconstructs measurement reports from raw censuses.

[RUL09](sdk.md#instruction-conformance) passed 39 fixtures on CPU and M1 Pro Metal. Physical CUDA and AMD HIP runs remain open.

[DIS11](../protocols/distributed-e11.md#campaign-budgets-and-permanent-stop) keeps expired leases charged until final reconciliation and preserves [local search costs](search.md#stopping-and-auditing-search) across operator stops.

[EVO10](extensions.md#learning-plugins) verifies a CPU learner through project submission, midpoint restoration, episode and founder resets, and offline history. Gradient and optimizer requests fail during planning.

[REN09](studio.md#recorded-playback-and-capture) exports verified images and timestamped PNG sequences. The [M1 Pro native viewer](release.md#ren09-native-preview-and-feedback) measured 39.71 fps and 26.21 ms p95 marker feedback with a concurrent 1024² field. This is separate from Qt playback performance.

[REN08](studio.md#mesh-and-volume) adds orthographic scalar slices and clipped planar mesh inspection. The installed CPU and Qt contracts check voxel identity, original triangle coordinates, rejected geometry and read-only rotation. Offscreen checks do not qualify interactive performance.

[SUB11](mesh.md) implements bounded planar mesh dynamics on CPU. The installed contract checks translation, pinned and weighted corrections, inversion, rollback and offline masks.

[UI19](studio.md#research-notebook) stores private Markdown notes and revisions with immutable observation selections, plots and bookmarks. Installed tests reopen the original evidence after a second study run and removal of the source project and bookmark from the test library.

[UI18](studio.md#keyboard-navigation-and-layout) adds saved layouts for Home and Laboratory, keyboard inspection and compact panels. The installed Qt test checks the W01 keyboard journey at 200% scale and recovery from a simulated lost monitor. Physical hot-plug and native file dialogs still need hands-on qualification.

[LIB04](research-templates.md) installs four discovery projects. The editable designs freeze selection before validation, keep a low-scoring comparison and test recovery through the same archive as E07.

[DIS10](../protocols/distributed-e11.md#distributed-policy-decisions) adds optional cohort selection and reflected follow-ups to E11. The [installed contract](../tests/contract/distributed_policy.py) checks interrupted commits, stale work, concurrent duplicates and abstention on exhausted leases.

[DIS09](search.md#curiosity-and-learned-features) adds goal-directed mutation to resumable search. The [installed comparison](../tests/contract/curiosity.py) checks paired random budgets, learned feature calibration, target failures and cosmetic controls.

[MET12](complexity.md#cross-model-projections) compares periodic CPU Life and Gray–Scott activity at equal site updates and elapsed deadlines. The [installed contract](../tests/contract/projection.py) checks the native masks, size-matched controls, threshold sensitivity and elapsed-time cuts.

[MET11](attribution.md#prediction-dependency-and-intervention) compares held-out prediction, native Life reads and paired interventions on 32 evaluation grids. The [installed contract](../tests/contract/causal_evidence.py) checks individual effects, parent-level intervals and sham divergence away from the endpoint.

[MET10](specimens-e10.md#competing-identities) compares component, translated template and recurrent process histories on shared CPU Life recordings. The [installed contract](../tests/contract/identity.py) checks tied associations, reunion, full cell turnover and held-out partition controls.

[EVO09](development.md) compares generated lessons, recorded ecological inputs and interactive foraging with the E09 developmental learner. The [installed contract](../tests/contract/development.py) checks movement interventions, matched work, held-out accuracy and reversible lesions.

[EVO08](collective.md) compares isolated, intact, shuffled and sham transfers in a CPU ring model. The [installed contract](../tests/contract/collective.py) checks cue rescue, temporary contact, resource withdrawal, merger persistence and transmission.

[RUL07 and RUL08](mixed.md#generated-laws) add bounded constant mutation to CPU mixed environments. The [installed contract](../tests/contract/generated_laws.py) verifies next-batch activation, expiry, inherited permissions and exact restoration of accepted and rejected proposals.

[SUB15](open-systems.md#dynamic-subworlds) adds clocked child reservoirs, shared ancestry and delayed resource messages. [Installed replay](../tests/contract/subworlds.py) and [crash recovery](../tests/contract/environment_recovery.py) check cancellation, refunds and inventory across a restored exchange boundary.

[SUB12](symbolic.md) adds a CPU symbolic reducer, project adapter and Studio occurrence viewer. The [installed contract](../tests/contract/symbolic.py) checks W12, work and capacity stops, damaged checkpoints and project replay.

[REN07](studio.md#trace-inspector) shows bounded lazy recursion and explicit event dependencies in Studio. The [installed contract](../tests/contract/relations.py) covers shared children, cycles, checkpoint inputs, truncated streams and native rewrite competition.

[UI17](studio.md#life-atlas) adds selectable Life maps, exact neighbors, pinned cohorts and matched random campaigns. The [installed contract](../tests/contract/atlas.py) checks reindexing, immutable pair assignments and all 49 live counts against reference playback.

[UI16](studio.md#compare-field-context) brings E10 field context comparisons into the Museum. The [installed contract](../tests/contract/museum.py) tests ten matched extracts, CPU replay, missing dependencies and offline playback.

[UI15 and REN06](studio.md#draw-a-particle-body) add connected fixed particles in the Museum, a water field, signed activation and separate flux and proximity layers. The [installed contract](../tests/contract/organism.py) checks inheritance, conservation, failed placement and reconstruction of successive insertions.

[UI14](studio.md#connect-a-field-and-two-agents) adds process wiring to the Studio builder. The [installed contract](../tests/contract/process_graph.py) checks signal timing, cycle rejection, unit diagnostics and restore. Its optional Qt mode exercises cable dragging and named connections.

[LIB03](resource-panel.md) runs six resource fields, five model variants, matched sham and damage branches and empty backgrounds in one project task. The [installed contract](../tests/contract/resource_panel.py) checks catalog coverage, every trajectory balance and interrupted publication.

[EVO07 and MET09](learning.md) pair inherited and reset readout weights on disjoint delayed cues. The [installed contract](../tests/contract/learning.py) checks held-out actions, lesion budgets, signed forgetting and censored trial costs.

[MET08](ecology.md) audits population origins, reproduction, turnover and ancestry coverage. The [installed contract](../tests/contract/ecology.py) checks the nine-member census, reciprocal transfer, fusion, exact immigrant resource inputs and sampled ancestry.

[EVO04](population.md) reconstructs agent ancestry across phases and selection branches. The [installed contract](../tests/contract/population.py) checks distinct descendants after shared ancestry, extinct branches, donor contributions and verified continuation.

[EVO03](selection.md) compares three reproductive policies on one settled agent population. The [installed contract](../tests/contract/selection.py) checks matched attempts, exact inclusion probabilities, rejected conceptions and continuation from saved arms.

[EVO02](inheritance.md) separates parent intervals, donor transfers, inherited fields and environmental resources at agent births. The [installed contract](../tests/contract/inheritance.py) reconstructs edited children and compares matched founders with different stock histories.

[EVO01](genomes.md) adds five deterministic encodings and sequential mutation to agent births. The [installed contract](../tests/contract/genomes.py) verifies exact clones, replay, rejection accounting and substitution counts over 4,096 seeds.

[RUL06](mixed.md) couples stochastic transitions and Euler updates in CPU environments. The [installed contract](../tests/contract/mixed.py) checks feedback, competing atomic writes and exact continuation across a partially sampled window.

[SUB07](tokens.md) adds ordered integer token batches with snapshot predicates, bounded generation, signed transition columns and checked conservation rows. The [installed contract](../tests/contract/tokens.py) tests 1,024 small cases, duplicate output detection, capacity failures and continuation across processes.

[SUB06](agents.md) adds a CPU agent model with synchronous and ordered asynchronous activation, integer and rational transfers, funded births, deaths and checkpointed message queues. The [installed contract](../tests/contract/agents.py) checks all 576 storage and proposal order pairs for four agents and 1,750 small integer allocations.

[DIS08](research-client.md) restricts study proposals, execution and evidence access to one operator-defined project menu. The [installed test](../tests/contract/research_client.py) checks budget and permission refusals, isolation from other tasks, recovery, paired comparisons and a valid empty selection.

[DIS06](controller.md) separates observation, operator review and bounded action on CPU Life checkpoint histories. The [installed test](../tests/contract/controller.py) exercises stationary and periodic worlds, protected treatments, revoked authority, budget exhaustion and replay before approval.

[DIS05](search.md#versioned-archives-dis05) preserves the original search membership when reevaluating completed results under new descriptors, scales, bins or fixed affine models. The [installed contract](../tests/contract/search.py) checks reversed deliveries, exact ties, changed winners, empty archives and reopening previous versions.

[DIS04](search.md) adds six resumable search methods. The [installed test](../tests/contract/search.py) checks interrupted proposals, reversed feedback, lineage, replacement history, storage limits and changed native evidence.

[DIS03](regimes.md) records regime evidence, persistence and action refusals across complete observation windows. The [installed test](../tests/contract/evaluator.py) covers all eleven categories and removes required measurements and policy fields. The evaluator issues no commands.

[MET06](instruments.md#persistent-innovation) tracks structural class persistence in censuses and verified event windows. The [installed test](../tests/contract/innovation.py) checks first appearances, recurrence, missing follow-up, population matching and invariance to renaming and duplication. Individual track survival remains a separate [construction measurement](complexity.md).

[MET05](instruments.md#dynamics) checks Life recurrence against randomized motion and measures the response to a one-cell flip. The [installed test](../tests/contract/dynamics.py) compares both arms against a separate E05 fork and checks recovery censoring. The native path uses bounded CPU replay.

[MET04](instruments.md#predictive-information-and-compression) measures entropy, predictive information and compressed bytes per site on regular traces and native observations. The [installed test](../tests/contract/information.py) checks matched counts, controls, training boundaries, restored fields and censored hypergraphs.

[RUL05](sdk.md#regional-laws) records the winning rule for every lattice update. The [installed test](../tests/contract/regional.py) checks timed overlaps, absolute ticks across forks and rejection of altered ownership on CPU and Metal. Checked integer increments run on CPU. CUDA and AMD HIP still require physical qualification.

[RUL04](rewrites.md) adds a CPU reference interpreter for authored ordered hypergraph replacements. The [installed test](../tests/contract/rewrites.py) compares both rank orders with independent enumeration and checks atomic rollback, fresh identities and restoration. The fixed H1/H2 device paths remain separate.

[UI13](studio.md#rule-workspace) links the editable expression tree to YAML, a frozen neighborhood and a diff in Rule lab. The [installed test](../tests/contract/workspace.py) checks compiler round trips, all 512 local outputs, error navigation, undo and the first write of a fork.

[DIS02](project.md#paired-interventions) checks the parent before admitting or recovering a matched fork. [Life](../tests/contract/paired.py), [regional edits](../tests/contract/regions.py), [environment actions and flows](../tests/contract/environment_fork.py), [replicated pairs](../tests/contract/replication.py) and [factorial cells](../tests/contract/factorial.py) cover missing evidence and failed or cancelled parents.

[RUL03](sdk.md#dynamic-rule-edits) adds versioned binary lattice laws to the CLI and [Studio Rule lab](studio.md#rule-lab). The [contract](../tests/contract/laws.py) checks edits, restoration, unchanged forks and replay across CPU and physical Apple Metal.

[RUL02](sdk.md#portable-expressions) compiles typed binary lattice expressions into a bounded register stream. The [contract](../tests/contract/expressions.py) compares CPU and physical Apple Metal outputs across all 512 neighborhoods. Physical CUDA and AMD HIP execution remains open.

[REN05](studio.md#comparing-series) adds pixel-based plot reduction and numerical contrasts on native observation windows. The [installed checks](../tests/contract/analysis.py) cover a single spike among 100,000 zeros, partial coverage, different units, delayed branch origins and unchanged raw exports.

[REN04](studio.md#inspecting-layers) adds read-only CPU mask and depth inspection in Laboratory. The [installed checks](../tests/contract/studio.py) cover overlapping graph objects, ordered pins, directed links, periodic copies, raw field thresholds and delayed results across view changes.

[LIB02](gallery.md#guided-tutorial) connects W01, the L1 fixture, linked observations, native checkpoint forks and Museum transfers. The [installed walkthrough](../tests/contract/tutorial.py) verifies queue isolation, report links and reopening from the private library. Independent first-use evaluation remains open under SYS28.

[UI12](studio.md#museum) adds immutable Life specimens, clones, photograph references and a checked target picker. The [installed test](../tests/contract/museum.py) compares thirteen translated E10 glider frames with the native CPU worker and rejects incompatible or changed targets.

[UI11](studio.md#visual-life) adds a local Life workspace without scientific observers. The [installed test](../tests/contract/visual.py) checks periodic tracking, release on ambiguous motion, edit replay, private bookmark restoration and agreement with native saved frames on both boundaries.

[UI10](studio.md#linked-analysis) links native measurements, a bounded world cursor and raw observation rows. The [installed test](../tests/contract/analysis.py) compares exported samples with the native reader, including stopped and inherited observations and the nonzero origin of an E05 branch.

[UI09](studio.md#experiment-queue) adds stable multi-selection, persistent task holds, atomic retry and cancellation, and per-worker controls. The [installed queue test](../tests/contract/queue_actions.py) exercises concurrent worker pauses, selection drift during confirmation and reconnect after a temporary outage.

[UI08](studio.md#compare-life-branches) compares native E05 branches and verifies a separate CPU boundary replay from a shared checkpoint. The installed Qt test runs a sibling fork from an undo draft and checks that the original fork retains its history.

[UI06–07](studio.md#life-regions-and-timeline) add Life region drafts, matched checkpoint forks and a timeline with bounded replay. The [installed contract](../tests/contract/regions.py) checks all 111 branch frames against an independent oracle and distinguishes the count difference at tick 25 from the saved grid difference at 28.

[UI05](studio.md#interactive-workers) adds worker pause, single-step, paced and full-speed execution with a separate preview rate. Installed CPU and Metal tests compare every retained sample and frame hash with unattended runs on the same backend. Laboratory can query exact cells and ordered pins outside the displayed graph sample.

[UI03–04](studio.md#experiment-builder) add Studio recipe editing, undo, field diagnostics and source and resolved diffs. Installed tests edit both boundary treatments and repair a missing water connection before queueing. The full process canvas remains open.

[DIS01](project.md#bounded-campaign-designs) captures bounded grids and seeded random designs in the project journal and resumes unfinished tasks.

[LIB01](gallery.md) provides seven verified starter projects in Studio and the CLI. [SUB03](gallery.md#directed-multigraph) checks CPU multigraph reductions, relabeling and staged topology changes.

[MET01–02](instruments.md) add committed observations and checked Parquet replay for Life, Gray–Scott and ordered hypergraphs. Worker counters reconcile with checkpoints and CPU or Metal timing receipts. CUDA and HIP device cost measurements are still open.

[UI01 Studio Home](studio.md) can launch a project, reconnect to the same running attempt and show missed samples with the current storage budget. [UI02 Laboratory](studio.md#laboratory) displays Life, Gray–Scott and ordered hypergraphs. [REN01–03](viewer.md#preview-pressure-and-desktop-rendering) cover CPU preview pressure, exact tile inspection and draggable graph layouts.

The [supplemental review](supplemental.md) covers all nine documents. The S-series is paused. [SYS03](project.md#offline-project-lifecycle) adds durable project identities and offline duplication. [SYS04–SYS06](recipes.md) cover typed recipe overrides, journal reconstruction and external batch execution. [SYS07](environments.md#clock-and-event-queue) adds deterministic event dispatch and checkpointed pending work to coupled environments. [SYS08](../protocols/rng-v1.md) adds CPU random domains and verifies H2 priorities across thread counts and observer samples. [SYS09](state-snapshots.md) verifies complete CPU environment continuations with pending events, parameter edits and random counters. [SYS10](sdk.md#checked-read-leases) adds checked read leases and a standalone C consumer. [RUL01](sdk.md#static-rule-tables) validates and normalizes static grid tables. [SYS11](devices.md#native-placement-receipts) verifies native operations and pins provider decisions across recovery. [SYS12](viewer.md#preview-lifetime) protects held viewer pages and counts dropped previews. SYS13 still needs physical device routes. [SYS14](../protocols/checkpoint-recovery.md#measurement-recovery) recovers non-overlapping native samples and verifies interrupted environment publications. [SYS15](storage.md#capacity-and-full-volume-recovery) verifies capacity stops and full-volume recovery on CPU and Metal. [SYS16](evidence.md) adds indexed Parquet range queries and checks CSV parity for missing observations. [SYS17](project.md#consolidated-reporting) reconciles run outcomes, retries and cited results. [SYS18](external-progress.md) adds sequenced Level 2 progress over a dedicated socket. [SYS19](external-state.md) verifies external safe points, state inspection and deduplicated edits. [SYS20](python-client.md) verifies Python and CLI parity for plans, overrides and journals. [SYS21](external-ports.md) adds external process ports with rollback on missed barriers. [SYS22](../protocols/distributed-e11.md) checks late-attempt accounting against worker receipts and through OpenSSH loopback. SYS23 has an out-of-tree SDK fixture. [SYS24–25](offline.md) add portable project histories and offline installation with verified removal. [SYS26](devices.md#sys26-operation-coverage) checks installed operation receipts and reports missing platform and hardware coverage. [SYS27](release.md#sys27-grid-benchmarks) records B01 and B02 plus [B03 sparse ordered rewrites](release.md#sys27-ordered-rewrites) on CPU and Metal. [B04](release.md#sys27-bounded-growth) verifies H2 and [SUB10 recursive](recursive.md) growth and recovery. [B05](release.md#sys27-short-trial-queues) compares 1,000 external and native trials per campaign. [B06](release.md#sys27-checkpoint-cadence) measures retained checkpoints and exact midpoint restoration on CPU and Metal. [SUB05](particles.md) supplies CPU particle dynamics for [B07](release.md#sys27-field-and-particle-transport), measured headless and with a live viewer. [B08](release.md#sys27-uneven-workloads) measures the [SUB08 VM and SUB09 sparse network](substrates.md) on CPU. EVO06 checks structural replay with pending inputs. Additional device coverage, candidate endurance and the SYS28 independent walkthrough remain open.

## Position in the original plan

The project has bounded demonstrations through E13. The first release
gate, M04 (v0.1), remains open. M00 and M03 still need physical NVIDIA
and AMD verification, including the four-backend E02 exchange matrix.
The recent design and [portfolio](portfolio.md) work extends M06
campaign policies. M05 still needs the Studio workflow. M07–M09 have
partial demonstrations and open release requirements, including
heterogeneous execution, installers and endurance testing.

For M08, see [identity, update dependencies and sham replay](causal-readiness.md).
[CPU provenance replay](provenance.md) now supports bounded dependency
slices and event-derived identities across restores and E05 Life forks.
[Counterfactual attribution](attribution.md) tests single and paired
edits against a chosen Life cell outcome. [Object attribution](object-attribution.md)
applies E10 detection and tracking to each replay. Track continuity remains
an inference from observed overlap. [Organization assays](organization.md)
compare internal damage with exterior perturbations and one-time isolation.
[Regulation experiments](regulation.md) test explicit feedback and exposure memory in the E08 world.

## Evidence by workstream

| Ticket | Current evidence | Remaining work |
|---|---|---|
| [Clean build](clean.md) | Isolated tracked sources, full test roster, relocatable install, file inventory and build versus install replays | Cross-host qualification and signed releases |
| [S05 coexistence](coexistence-s05.md) | One seed supported simultaneous level-three types in a single chamber. Neither registered comparison passed | Test independent production with chamber-local scoring |
| [S04 exchange](exchange-s04.md) | With reactions confined to tiles, exchange raised level-three success from 0 to 11 of 48 worlds. No concurrent level-three types in 288 trajectories | See S05 for coexistence and capacity tests |
| [S03 compartments](compartments-s03.md) | 26 of 336 trajectories reached level three. Sealed tiles retained precursors but never brought distinct level-two types together. Neither registered comparison passed | See S04 for separate transport and bonding controls |
| [S02 transport](transport-s02.md) | Level three in 19 of 256 trajectories including one local control. No factor passed both registered thresholds | Fresh-seed interaction test in S03 did not confirm the effect |
| [S01 scaling](scaling-s01.md) | 192 completed and replayed trajectories. One late depth gain in 32 large local worlds, no material endpoint gain from side 8 to 16 | See S02 for transport and encounters |
| [Spatial chemistry](chemistry.md) | Exact atom and energy checks, event replay, persistent chain types and six local versus shuffled pairs | Spatial interventions and wider calibration |
| [Combination search](combination.md) | Split assembler recovered from 96 configurations, short-to-long rank calibration and six paired confirmations | Other substrates, provider discovery and independent confirmation of volume controls |
| [Plateau diagnosis](autopsy.md) | Four planted faults confirmed on fresh parents, hidden timer unexplained, intact control growing, campaign replay | Wider interventions, additional substrates and independent validation |
| [Planted assembler](assembler.md) | Exact level, novelty, parent and event-depth recovery on 72 fixtures, five faults, split pair and a failing persistence control | General coupling search and calibration on other substrates |
| [Complexity measurement](complexity.md) | Dependency paths, rival effects, Life component removals, H2 copying, persistent track statistics and per-level counts | Additional type detectors, replicated inference and calibration on natural histories |
| [Durable event recording](event-recording.md) | Checkpoint windows, H1 rival claims and native suppression, Life and field reads, H2 births and paired priorities, crash recovery | Device, coupled, neural and third-party recordings remain open |
| [Active regulation](regulation.md) | E08 resource stores, matched command replays, repeated challenges, memory transfer and reset, exact accounting | Acquired controllers, energetic costs of sensing and cross-world validation |
| [Causal organization](organization.md) | Periodic Life member effects, joint damage, sustained recovery, site replacement and initial context dependence | Repeated Life interventions and cross-history validation |
| [Object attribution](object-attribution.md) | Periodic Life components, gliders and beacons. Presence, continuity, structural recovery and ambiguous links | Other detectors and engines, reproduction and cross-history effects |
| [Counterfactual attribution](attribution.md) | Trace-selected Life cells, matched controls, pair interactions and minimal flips | Other engines, multi-tick edits and replicated attribution |
| [Computational provenance](provenance.md) | Life and field cells, edge splits and competing batches, replay checks, bidirectional slices and branch correspondence | Cross-engine event queries, accelerators and Studio |
| [Storage](storage.md) | Bounded native writers, project admission, checkpoint protection, gap reporting and three CPU full-volume recovery cases | Other filesystems, accelerators under exhaustion and cross-host accounting |
| [Campaign projects](project.md) | One local queue, immutable submissions, admission, reconnect, project catalogs and reports across native studies, external batch and E05–E11 profiles | Workflow-boundary controls, estimated reservations and local CPU E11 only. Remote pooling and Studio remain open |
| [Correctness follow-up](../protocols/life-v1.md) | [Five audit cases](../benchmarks/receipts/correctness-cpu-arm64.json) addressed. Paired Life reports, CSV/Parquet, rolling checkpoints and CPU preflight | Life endpoint tables only. Additional endpoint exports remain open |
| BS-001 | CPU presets, CLI, CTest, source checks and hosted CI configuration | Windows process and build support |
| BS-002 | Three native probe targets, one real Metal receipt | CUDA and ROCm compile in CI. Both need physical execution |
| BS-003 | Four explicit v1 profiles, two-job boundary expansion and invalid recipe checks | General plugin resolution, resource estimation and other study profiles |
| BS-004 | Campaign-local SQLite index rebuilt from immutable attempt records | Cross-project queries, durable recovery beyond process crashes |
| BS-005 | External integer fixture, timeout, exit, duplicate, malformed, stale and missing output tests | Additional endpoint types and resource controls |
| BS-006 | Crash, bounded retry, accepted selection and coordinator interruption tests | More extensive lease and storage fault injection |
| BS-007 | Offline Markdown and JSON reconstruction for successful and partially failed runs | Broader endpoint types and reporting |
| BS-008 | [Minimal Universe feedback](../examples/acceptance/BS008/) matched the archived R01 graph in full | One fixed case, no live event or checkpoint interface |
| BS-009 | [CPU Life](../protocols/life-v1.md) matched all 49 states per boundary and all 37 states per restored run | Reference profile limits. See E03 for interrupted runs |
| BS-010 | Strict Life placement and device counts. [Metal parity receipt](../benchmarks/receipts/life-metal-m1-pro.json) covers the M1 Pro | Open until both CUDA and AMD HIP pass the same hardware suite |
| Gray–Scott F1/F2 | [CPU and Metal](../protocols/gray-scott-v1.md) passed FP64 bounds, edge cases and restore tests | Real-device CUDA and AMD HIP evidence pending |
| Ordered hypergraph H1/H2 | [CPU and Metal](../protocols/hypergraph-v1.md) matched the greedy oracle and recovered 16 → 32 edges in a child | CUDA and AMD execution pending |
| E02 | [Portable checkpoint exchange](../protocols/e02.md) passed all 12 CPU and Metal cases | 36 cases involving CUDA or ROCm unstarted |
| E03 | [Shared checkpoint recovery](../protocols/checkpoint-recovery.md) across all three native engines. CPU writer interruptions, grid file-size limits, paired fallback, SDK migration and project follow-ups | Power loss and general controller or observer recovery remain open |
| E04 | [Boundary comparison](viewer.md) matched the frozen oracle headless and with a reader attached. Invalid wall override rejected before launch | Small CPU fixture. Viewer performance targets unmeasured |
| E05 | [Matched Life branches](../protocols/life-fork-v1.md) passed on CPU and Metal with exact sham, journal and detached replay checks | One cell at a committed checkpoint. CUDA and ROCm execution outstanding |
| E06 | [Observe-only measurements](../protocols/measurements-v1.md) passed seven histogram fixtures and 32 controlled cases on CPU and Metal recordings | Exploratory detectors. Independent detector qualification pending |
| E07 | [Fixed selection study](../protocols/discovery-e07.md) completed 432 CPU trials. All 80 controls matched their parent suffixes. [Restart after pick 12](../benchmarks/receipts/e07-cpu-arm64.json) reproduced the policy and event chain | Five fresh validation seeds per rule. Independent confirmation of any scientific claim remains open |
| [SDK environments](environments.md) | Three clocks, 24 water exchanges, independent ledger audit, native grid to Python state transfer and mid-cycle restores | Local CPU engines and fixed signal types. Device replay pending |
| [Power planning](power.md) | Paired and factorial searches, sensitivity scenarios, missing runs, simultaneous simulation bounds and export validation | Supplied founder pools and approximate work costs |
| [Pilot calibration](calibration.md) | Verified contrasts, within-founder failure patterns, empirical power and journaled holdout scoring | Independent founder blocks. Separate measurement noise remains unresolved |
| [Robust design](robust.md) | Single-founder omissions, injected zeros and reversals, simultaneous completion limits and conservative admission | Sensitivity to specified alternatives only. Requires independent founder completion within strata |
| [Sequential pilots](sequential.md) | Registered batches, cumulative evidence, review-adjusted error budgets, futility screening and held-out export | Fixed order by default. Decisions concern design admission only |
| [Adaptive allocation](allocation.md) | Costed information gain, evidence-dependent batch choice and error budgets across affordable subsets | One-step selection within a protocol. Independent repeated measurements are hypothetical |
| [Portfolios](portfolio.md) | Shared budgets across research questions, adaptive lookahead, fixed and greedy comparisons | Three paired decisions or two with factorial tasks. Model-based exploratory planning |
| [Factorial experiments](factorial.md) | Two factors, four cells per founder, fixed baseline groups, six Holm-adjusted tests per cohort and recovery between cohorts | Local CPU, one endpoint. Four-founder example cannot reach the adjusted threshold |
| [Replicated experiments](replication.md) | Six founder pairs, scheduled edits, exact randomization test, shift interval and recovery | One endpoint and up to 12 pairs per local CPU task. Sampling assumptions remain with the experimenter |
| [Environment forks](environment-forks.md) | Matched checkpoint replay, sham validation, exact contrasts and native grid effects on a Python sandpile | One action or flow amount per local CPU fork |
| [Open systems](open-systems.md) | Gated sources, sinks, shocks, conversion, nested Python and native assemblies, exact suffix replay and budget exhaustion after restore | One level of composition and declared accounts on local CPUs |
| E08 | [Coupled CPU reference](../protocols/coupled-e08.md) balanced 144 exchanges and 1,536 unique transfers across six arms. [Tick 12 checkpoints](../tests/fixtures/e08-checkpoints.json) replay through tick 24 | Fixed particle boundaries with two radii. No arm fully recovered within the horizon. Accelerator coverage pending |
| E09 | [Developmental neural comparison](neural-e09.md) scored five arms on eight founders with frozen test passes. All 40 episode-40 checkpoints continued exactly through episode 128 | Fixed CPU assay. Generalization to other task families and accelerator coverage remain open |
| E10 | [Competing detectors](specimens-e10.md) tracked two gliders and a split/rejoin oscillator. Four CPU specimens replayed exactly. Ten field transplants include the failed isolated peak | Finite fixtures and fixed detectors. General recording import and heterogeneous replay remain open |
| E11 | [Lease recovery](../protocols/distributed-e11.md) passed CPU and Metal disconnect and duplicate tests. OpenSSH loopback passed. Mixed queue accepted 2/6 trials | Open until both NVIDIA CUDA and AMD ROCm workers execute the other four trials on real Linux hosts |
| [Project engine SDK](project-engines.md) | Installed sandpile and user-defined counter, mixed Life scheduling, interrupted recovery and offline reindex | Trusted CPU Python, one integer series |
| [Extension discovery](extensions.md) | Shared C and Python registry, native project ABI checkpoints, typed views and measurements, offline reports | CPU only, 16 × 16 C grids. Additional schemas and device providers remain open |
| [Composable studies](composition.md) | Python and C engines, up to eight observers, scheduled edits, initialization, feedback and checkpointed memory | New control roles use Python. Stateful observers and distributed compositions remain open |
| E12 | [Installed SDK](sdk.md) built external C engine and observer fixtures. Two rule tables matched on CPU and Metal. Historical and current BS-009 exports matched | Narrow periodic grid ABI and one migration profile. CUDA and ROCm rule execution and broader compatibility pending |
| E13 | [Relocated archives](release.md), short CPU and Metal endurance and mixed pilots, interrupted publication, SQLite recovery, exact report rebuild and offline history | Release blocked on clean-host installers, broader volume exhaustion tests, hardware coverage, day-long GPU runs, 72-hour mixed run and walkthrough |

E02 remains open until the full matrix passes. The [device inventory](devices.md) lists the outstanding hardware checks.
