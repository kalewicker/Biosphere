# Supplemental product backlog

The S-series is paused after [S05](coexistence-s05.md). Keep the
receipts as regression evidence. Product work now follows the
[capability index](supplemental.csv). The first user journey is to
open a local project, run an existing example or imported executable,
follow progress, close the viewer and reconnect to the same work.

## Baseline and scope

This is a repository assessment against the 21 December 2026 revision
1.0 supplements, starting from [3ac2050](https://github.com/kalewicker/Biosphere/tree/3ac205095744acf3f39f27c65410ddd340d7a815)
and updated through SYS12 plus SYS14–28, SUB03, SUB05–16, RUL01–09, EVO01–10, UI01–19, REN01–09, MET01–13, DIS01–11 and LIB01–06. The bundled master plan
has the same SHA-256 as the [original audit](v1-audit.md). The Life
study, reference generator and frozen outputs already match the
checkout byte for byte. The bundle's separate teaching verifier is
outside the product runtime.

The CSV retains the source IDs, names, target gates and prerequisites.
Each required row has an assessment and a next check or implementation
task. Evidence paths are relative to the repository root. The original
proposals remain separate from the public engineering assessment.

| Area | Implemented | Partial | Hardware | Gap |
|---|---:|---:|---:|---:|
| Product runtime and distribution | 23 | 2 | 3 | 0 |
| Studio and interaction | 19 | 0 | 0 | 0 |
| Rendering | 9 | 0 | 0 | 0 |
| Substrates | 12 | 0 | 4 | 0 |
| Rules | 7 | 0 | 2 | 0 |
| Evolution and learning | 10 | 0 | 0 | 0 |
| Instruments | 13 | 0 | 0 | 0 |
| Discovery | 11 | 0 | 0 | 0 |
| Example library | 6 | 0 | 0 | 0 |
| Required through v1.0 | **110** | **2** | **9** | **0** |

**Implemented** means an implementation and relevant fixture exist at
the named scope. It does not certify a release, close dependencies or
claim independent verification. **Partial** identifies reusable code
with a remaining requirement or acceptance gap. **Hardware** identifies
a primary blocker in physical backend evidence. **Gap** means no
matching end-to-end capability was located. Six **Later** extensions
are outside the denominator. Several capabilities depend on the same
missing device runs. The counts measure rows, not effort.

## Implementation order

1. **Maintain the M01 project workflow.** [SYS03](project.md#offline-project-lifecycle)
   covers offline identity and copying. [SYS04–06](recipes.md) cover
   relocated trial identities, journal reconstruction and batch imports.
   Keep the installed CLI and legacy graph replay as regression checks.
2. **Provide the shared runtime contracts.** [SYS07](environments.md#clock-and-event-queue)
   orders pending events through restore. [SYS08](../protocols/rng-v1.md)
   isolates CPU draws from scheduling and sampling. [SYS09](state-snapshots.md)
   restores pending events, changed parameters and live counters together.
   [SYS10](sdk.md#checked-read-leases) checks native lease lifetimes.
   [RUL01](sdk.md#static-rule-tables) normalizes finite grid tables.
   [SYS11](devices.md#native-placement-receipts) checks native operations and
   pins provider decisions. [SYS26](devices.md#sys26-operation-coverage)
   checks installed workers against the operation catalog. Physical
   qualification remains open for SYS02, SYS13 and SYS26.
3. **Make the first live desktop workflow possible.**
   [SYS12](viewer.md#preview-lifetime) bounds live HTML previews.
   [SYS18](external-progress.md) adds sequenced external progress.
   [SYS19](external-state.md) verifies checkpoint continuation, typed inspection
   and edits across acknowledgment failures. [SYS20](python-client.md) checks
   Python and CLI plans and journal entries. [SYS21](external-ports.md)
   tests atomic hybrid exchange across missed barriers.
   [SYS22](../protocols/distributed-e11.md) reconciles late and accepted
   worker receipts across lease expiry. [SYS24–25](offline.md) cover
   portable study histories and offline installation. [UI01 Studio Home](studio.md)
   attaches to local projects and catches up missed samples. [UI02 Laboratory](studio.md#laboratory)
   covers three read-only spatial views. [REN01–03](viewer.md#preview-pressure-and-desktop-rendering)
   check delayed readers, exact seam picks and layout isolation. The existing
   [HTML viewer](viewer.md) is useful for replay. It cannot currently
   provide Qt Studio attachment, live editing or reconnection.
   [LIB01](gallery.md) provides seven starter projects with checked reports.
4. **Qualify the first release.** Run the physical [device checks](devices.md)
   and [checkpoint matrix](../protocols/e02.md) as hosts become
   available. [SYS14](../protocols/checkpoint-recovery.md#measurement-recovery)
   checks recovery of committed samples. [SYS15](storage.md#capacity-and-full-volume-recovery)
   covers interrupted capacity expansion. [SYS16](evidence.md) verifies indexed
   range queries and missing observations. [SYS17](project.md#consolidated-reporting)
   reconciles outcomes and checks evidence links. Continue M04 metrics
   and campaign checks in parallel. [SYS27](release.md#sys27-grid-benchmarks)
   has B01–B08 measurements, including recovery of [SUB10](recursive.md)
   shared and cyclic references on CPU and [1,000-job queues](release.md#sys27-short-trial-queues).
   [B06](release.md#sys27-checkpoint-cadence) measures checkpoint costs on CPU
   and Metal. The [SUB05 CPU model](particles.md) passes the periodic
   particle oracle. [B07](release.md#sys27-field-and-particle-transport)
   measures CPU and Metal fields with particles and a live viewer.
   [SUB13](environments.md#closed-exchange-validation-and-recovery) verifies
   restart between participant credits. [SUB08, SUB09 and EVO06](substrates.md)
   cover bounded copying, sparse learning and structural replay.
   [B08](release.md#sys27-uneven-workloads) measures uneven CPU populations.
   [Linux CPU](release.md#linux-x86_64-cpu-evidence) adds B01–B08 with
   virtual presentation and short recovery and endurance evidence.
   [Campaign overhead](release.md#campaign-overhead) exceeded the 5% target
   in all four bounded M1 Pro comparisons.
   [E13 v2](release.md#verify-an-endurance-attempt) records the sampling
   intervals and mixed cycles for separate duration checks.
   [SYS28](walkthroughs.md) ships four first-use exercises with the application.
   The [automated rehearsal](release.md#installed-walkthroughs) checks their
   commands. Fresh-user observations remain open.
   [MET01–02](instruments.md) verify native observation replay and
   reconcile worker cost on CPU and Metal. [DIS01](project.md#bounded-campaign-designs)
   expands bounded grid and random designs.
   [SUB03](gallery.md#directed-multigraph) checks CPU multigraph updates.
   [UI03–04](studio.md#experiment-builder) cover draft editing, validation
   and comparison. [UI05](studio.md#interactive-workers) controls native workers and
   inspects exact values. [UI06–07](studio.md#life-regions-and-timeline)
   add matched Life region edits and verified timeline replay.
   [UI08](studio.md#compare-life-branches) compares matched branches
   and opens historical undo in a new draft. [UI09](studio.md#experiment-queue)
   adds queue selection and batch actions. [UI10](studio.md#linked-analysis)
   links chart selection to worlds and exports the contributing samples.
   [UI11](studio.md#visual-life) supports visual Life exploration without
   observers. [UI12](studio.md#museum) preserves and restores Life
   specimens in compatible empty worlds. [LIB02](gallery.md#guided-tutorial)
   connects these tools in a checked W01 walkthrough. [REN04](studio.md#inspecting-layers)
   ties asynchronous layer inspection to the displayed frame and camera.
   [REN05](studio.md#comparing-series) preserves extrema and gaps on
   reduced plots and checks paired coverage. [RUL02](sdk.md#portable-expressions)
   runs local expressions on CPU and Metal. CUDA and HIP execution remain
   open alongside SUB01 device qualification. [RUL03](sdk.md#dynamic-rule-edits)
   preserves parent histories and restores versioned lattice laws at committed ticks.
   [DIS02](project.md#paired-interventions) checks parent availability before
   admitting a fork and reports blocked arms. [UI13](studio.md#rule-workspace)
   links graphical editing to source and compares every binary neighborhood.
   [RUL04](rewrites.md) executes ordered atomic replacements with competing
   matches, fresh identities and capacity checks on CPU.
   [RUL05](sdk.md#regional-laws) resolves timed overrides and replays the
   winning rule at every site on CPU and Metal.
   [MET04](instruments.md#predictive-information-and-compression) checks
   matched information, train-only quantization and compression controls.
   [MET05](instruments.md#dynamics) separates exact and translated recurrence,
   tests random motion and measures checkpoint perturbations and recovery.
   [MET06](instruments.md#persistent-innovation) tracks first appearances
   through gaps and compares matched populations against shuffled labels.
   [DIS03](regimes.md) checks persistent regime evidence and abstention
   across successive windows and records hypothetical action eligibility.
   [DIS04](search.md) resumes six search methods with ordered feedback.
   [DIS05](search.md#versioned-archives-dis05) preserves earlier archive
   membership across descriptor changes. [DIS06](controller.md) checks operator
   review, protected cohorts and bounded action. [DIS07](../protocols/discovery-e07.md)
   checks held-out validation. [DIS08](research-client.md) limits proposals
   and execution to a grant for one project. [SUB06](agents.md) checks
   agent allocation, duplicate requests and message recovery. [SUB07](tokens.md)
   checks abstract token batches against declared conservation rows.
   [RUL06](mixed.md) couples numerical and stochastic laws with explicit
   sampling and conflict policies. [EVO01](genomes.md) verifies encoding,
   cloning and mutation replay. [EVO02](inheritance.md) tracks parental
   contributions, transfer, vertical state and world stocks separately.
   [EVO03](selection.md) compares reserve-based reproduction, external
   rank and uniform sampling with matched attempts. [EVO04](population.md)
   reconstructs lineage survival and extinct branches. [MET08](ecology.md)
   audits immigration, transfer, fusion and resource inputs. [EVO07 and MET09](learning.md)
   check delayed cue transfer, inheritance, retention and censoring.
   [LIB03](resource-panel.md) bundles paired hybrid resource ablations.
   [UI14](studio.md#connect-a-field-and-two-agents) checks typed links
   and delayed feedback. [UI15 and REN06](studio.md#draw-a-particle-body) cover
   fixed bodies, inherited graphs, transfer layers and insertion replay.
5. [UI16](studio.md#compare-field-context) compares five extraction halos
   with intact and random controls. [UI17](studio.md#life-atlas) launches matched
   Life campaigns from frozen map selections. [REN07](studio.md#trace-inspector) shows
   recursive references and gaps in event recordings. [SUB12](symbolic.md) covers
   sorted occurrence rewriting and bounded replay. [SUB15](open-systems.md#dynamic-subworlds)
   checks creation, retirement and in-flight messages. [RUL07 and RUL08](mixed.md#generated-laws)
   check generated laws, receiver authority and ancestry across restoration.
   [EVO08](collective.md) separates temporary contact, durable fusion and
   confirmed group propagation. [EVO09](development.md) compares matched
   learning exposure in isolated, recorded and interactive environments.
   [MET10](specimens-e10.md#competing-identities) checks competing tracks,
   cell turnover and reunion. [MET11](attribution.md#prediction-dependency-and-intervention)
   separates statistical prediction, direct dependency and intervention
   evidence. [MET12](complexity.md#cross-model-projections) compares
   Life and Gray–Scott activity under two budgets. [DIS09](search.md#curiosity-and-learned-features)
   compares goal mutation and random proposals with cosmetic controls.
   [DIS10](../protocols/distributed-e11.md#distributed-policy-decisions)
   freezes distributed decisions across reordered, late and duplicate receipts.
   [LIB04](research-templates.md) adds editable exploration, paired nulls
   and held-out evaluation. [UI18](studio.md#keyboard-navigation-and-layout)
   checks the keyboard journey at 200% scale and simulated screen removal.
   [UI19](studio.md#research-notebook) preserves a notebook selection
   across reruns and offline export. [SUB11](mesh.md) checks planar stretch
   projection and rejected face masks through offline history. [REN08](studio.md#mesh-and-volume)
   checks voxel IDs, clipped face picks and read-only rotation. [REN09](studio.md#recorded-playback-and-capture)
   adds timestamped capture and [M1 Pro preview measurements](release.md#ren09-native-preview-and-feedback).
   [EVO10](extensions.md#learning-plugins) checks a reservoir, frozen probes
   and channel resets through the installed project runner.
   [DIS11](../protocols/distributed-e11.md#campaign-budgets-and-permanent-stop)
   retains expired reservations and audits [local search stops](search.md#stopping-and-auditing-search).
   [RUL09](sdk.md#instruction-conformance) covers all 16 local instructions
   on CPU and Metal. Physical CUDA and HIP evidence remains open.
   [MET13](instruments.md#standalone-analysis-sdk) recomputes observation
   reports in an analysis-only installation and reads detached segments.
   [SUB16](extensions.md#event-only-engines) exercises an external dated
   event provider and adds [particle recipes](particles.md#particle-recipes).
   [LIB05](gallery.md#substrate-examples) checks all twelve CPU examples at build time.
   [LIB06](extensions.md#portable-research-templates) verifies data-only
   template exchange and optional provider diagnostics between fresh installations.
   [SUB16 CPU controls](gallery.md#cpu-controls-and-observations) cover all
   twelve examples. [CPU preflight](gallery.md#cpu-family-preflight)
   checks payload estimates and observation caps for the pinned cases.
   [Device checks](gallery.md#device-checks-for-all-twelve-families) reproduced all
   twelve on M1 Pro Metal. [Process memory samples](gallery.md#process-memory)
   cover CPU and Metal. Physical CUDA and HIP receipts remain open.
   M04 remains open. The later model, editor, evolution, discovery and
   library work stays in the index.

## Checking the index

```sh
python3 scripts/supplemental.py
python3 scripts/supplemental.py --bundle /path/to/biosphere_specifications.zip
```

The first command checks all 127 IDs, prerequisites, gate ordering,
cycles and evidence paths, then counts coverage by group and gate.
CTest runs this offline. The optional second command checks the frozen
source register digest, each mapping and the three existing fixtures
without executing code from the archive. Review acceptance evidence
before changing coverage. A valid index alone cannot establish behavior.
