# Project status

## **Current handoff**

**2 January 2027** · [Verified main 90ea9b9](https://github.com/firozkhanphy/VanePlan/tree/90ea9b93f0625f7815ede47a4d9c167a19aa1696) · [Live PRs](https://github.com/firozkhanphy/VanePlan/pulls) · [Released v0.3.0](https://github.com/firozkhanphy/VanePlan/releases/tag/v0.3.0)

**Decision.** Optimize baffles for [scattered power inside a defined spatial footprint](ARCHITECTURE.md#spatial-overlap-power) while protecting science throughput and clearance. PR #19 (`90cd674`) aligned project priorities and PR #13 (`90ea9b9`) merged the technical optical workstation into `main`. Antigravity implemented the opt-in headless [spatial overlap measurement](docs/spatial-overlap.md) on `feature/spatial-overlap-power` (base `90ea9b9`, pending review). No phase or noise calculation is required for it.

### What runs on this main revision

- [#13](https://github.com/firozkhanphy/VanePlan/pull/13) (`90ea9b9`) merges the technical optical workstation and interactive baffle designer into `main`, keeping the classic workbench available via `--classic`. [#19](https://github.com/firozkhanphy/VanePlan/pull/19) (`90cd674`) records the revised spatial-overlap priority.
- [#11](https://github.com/firozkhanphy/VanePlan/pull/11), [#12](https://github.com/firozkhanphy/VanePlan/pull/12) and [#15](https://github.com/firozkhanphy/VanePlan/pull/15) connect the laser, finite mirrors, absorbing plates and axisymmetric profiles to circular detectors in the [desktop workbench](docs/desktop-trace.md). Try the [folded mirror comparison](docs/desktop-trace.md#folded-mirror-verification). It measures the entire D2 detector. The older prescribed-source explorer solves a different problem.
- [#14](https://github.com/firozkhanphy/VanePlan/pull/14) adds optional [baffle illumination by region](docs/baffle-illumination.md) to the headless trace. A baffle absorbs every incident ray. Surface loading and reduction at a detector are different quantities. The transport model permits one scatter generation. Real baffle scatter, arbitrary CAD solids and STEP import remain open.
- [#16](https://github.com/firozkhanphy/VanePlan/pull/16) adds an optional headless [detector-directed estimator](docs/detector-nee.md) for direct Lambertian scatter. It excludes specular legs after scatter. The forward trace remains the physical power ledger.
- [#18](https://github.com/firozkhanphy/VanePlan/pull/18) and [#21](https://github.com/firozkhanphy/VanePlan/pull/21) (`9ff9baa`) preserve original tube reserve diagnostics, strengthen numeric inputs and complete the legacy desktop reserve and atomic-save work (bench file and CSV writes). Edited geometry needs fresh tube qualification.
- [#17](https://github.com/firozkhanphy/VanePlan/pull/17) supplies an isolated [analytical return example](docs/coherent-return.md). It takes coupling as input. Leave it separate until interferometer modelling is commissioned.

### Integration and next owner

| Owner at this checkpoint | Scope and next action |
| --- | --- |
| Antigravity | [#20](https://github.com/firozkhanphy/VanePlan/pull/20) on `feature/spatial-overlap-power` (base `90ea9b9`, open for review, not merged): opt-in circular `SpatialOverlap`, `trace(..., overlap=...)`, `compare_spatial_overlap()`, `test_spatial_overlap.py`, [docs/spatial-overlap.md](docs/spatial-overlap.md), and the Sterbenz-safe sagitta/circular-segment fix in `_disk_clipping()` for near-tangency cancellation. `overlap.py` is hashed into `engine_sha256`. |
| Codex | Next after review/merge of #20: consume `SpatialOverlap`, `trace(..., overlap=...)`, and `compare_spatial_overlap()` to display and compare the fixed footprint on detector maps, studies, and exports. |
| Coordinator / Maintainer | Review #20 on Linux and Windows CI; interactive Windows display input on merged #13 remains open for maintainer verification. |

**Checks at this checkpoint.** On `main` `09fdaf9`, [main CI](https://github.com/firozkhanphy/VanePlan/actions/runs/53302363432) passed all 4 jobs (including `windows-desktop`); `90ea9b9` integrated #19 and #13, and `9ff9baa` merged #21 (legacy desktop reserve and atomic saves). On #20 (`feature/spatial-overlap-power`), see the PR description and [spatial overlap validation](VALIDATION.md#spatial-overlap-acceptance) for Linux offscreen test results and limitations. Interactive Windows input remains unverified. Use the [collaboration rules](AGENTS.md#coordinate-through-github) and live PRs to resume.

<details>
<summary>Desktop branch notes from earlier checkpoints. The current handoff supersedes assignments and review states below.</summary>

**2 January 2027 · Technical workstation ready for review.** [Main at 48d2f4b](https://github.com/firozkhanphy/VanePlan/tree/48d2f4b98f03fb40a37f87b3037a50dfd3d5ab70) includes the [profile baffle designer from #15](https://github.com/firozkhanphy/VanePlan/pull/15), coherent return (#17), reliability changes (#18) and absorber diagnostics (#14). Codex continued [PR #13](https://github.com/firozkhanphy/VanePlan/pull/13) on `feature/technical-drawing`, preserving the coordinator's work through d3a9ae2. The branch incorporates that main revision after the [desktop integration checks](https://github.com/firozkhanphy/VanePlan/tree/571f35597767bff1c940195c2da91d55bc8b9a92). The [published v0.3.0 release](https://github.com/firozkhanphy/VanePlan/releases/tag/v0.3.0) predates these changes.

**Try it on this branch.** Start with the horizontal bench or choose **Experiment → Folded mirror**. Run, capture the baseline and choose **+ Add → Design baffle…**. Inspect a placed bore with **View → Frame selection**. The [desktop guide](docs/desktop-trace.md) covers the editor, recorded paths, detector maps and matched comparisons. Hiding a drawing leaves the worker scene intact. Unchecking **Trace** temporarily removes a Plate or profile from that scene and invalidates results. Save preserves the complete assembly. Export run preserves the traced scene. The classic optical window remains available with `--classic`. The Experiment menu retains prescribed transfer and clearance.

**Evidence.** D1 unscattered power stayed at 0.990 W. D2 scattered power was 9.8381, 1.3885 and 9.8381 µW with B absent, intercepting and moved clear. Exclusion reproduced deletion and drawing-only hiding reproduced inclusion. The [integration handoff](docs/design/IMPLEMENTATION.md) records the full inputs, sample errors, geometry and picking checks, screenshots and before/after navigation timings. At the desktop checkpoint all 146 tests passed on Linux and [Windows](https://github.com/firozkhanphy/VanePlan/actions/runs/53285809774/job/165018880187) with Qt offscreen. Extra Windows checks passed at 125% and 150%. Transport still uses analytical absorbing baffles and one scatter generation.

**Next handoff.** The maintainer should check mouse navigation, small-bore selection and label legibility on the target Windows display before deciding on integration. Subpixel features may need framing or the dimensioned section. Timing runs exclude the window compositor and physical input latency. Keep the classic fallback available during evaluation. The new illumination and coherent return tools remain headless. See the [PR checks](https://github.com/firozkhanphy/VanePlan/pull/13/checks) for the combined suite.

</details>

## Earlier desktop handoff

The earlier notes below retain the preview and review history. The current handoff above supersedes the ownership, review states and proposed sequence in this snapshot.

**30 December 2026** · [Integrated source 2af8eed](https://github.com/firozkhanphy/VanePlan/tree/2af8eed51680a9c5e48e3e996df0b3892435629a) · [Integration checks](https://github.com/firozkhanphy/VanePlan/actions/runs/52776966734) · [Main checks](https://github.com/firozkhanphy/VanePlan/actions/runs/52777228971) · [Live pull requests](https://github.com/firozkhanphy/VanePlan/pulls)

Start with [AGENTS.md](AGENTS.md). Compare this snapshot with live main and open PRs before assigning work. The maintainer approves integration and releases. The coordinator maintains the plan. Codex and Antigravity own individual tasks.

| State | Evidence and consequence |
| --- | --- |
| Merged | [#4](https://github.com/firozkhanphy/VanePlan/pull/4) established the scientific documentation. [#3](https://github.com/firozkhanphy/VanePlan/pull/3) corrected elliptical clearance and introduced explicit diagnostic states. The demonstration now has 111 clear designs out of 171, up from 93. |
| Merged | [#5](https://github.com/firozkhanphy/VanePlan/pull/5) added sorting, filtering, design comparison, preview, apply and undo. [#6](https://github.com/firozkhanphy/VanePlan/pull/6) added cancellable analysis and sweeps. The Windows offscreen integration run passed 73 tests. Manual Windows interaction and display scaling still need user feedback. |
| Distribution | The [published v0.3.0 archive](https://github.com/firozkhanphy/VanePlan/releases/tag/v0.3.0) predates these changes. The separate x64 development preview uses the integrated source above. Its [assembly recipe](https://github.com/firozkhanphy/VanePlan/tree/a9ea66be3b9566846ee4470df83eb3b63e07c186/packaging) passed the [Windows launch test and all 73 tests](https://github.com/firozkhanphy/VanePlan/actions/runs/52777507182) with the bundled interpreter. Package metadata still reads 0.3.0. Use the commit to identify a development build. |
| Merged | [#7](https://github.com/firozkhanphy/VanePlan/pull/7) merged at [2cb66ce](https://github.com/firozkhanphy/VanePlan/commit/2cb66ce9b1ec4db7deff6cc77fa86ee4fe42cde7). Hardened `first_hit` finite-segment intersections with cardinal-axis exactness, Citardauq roots, full-segment parallel checks, roll-invariant circular cross-sections, a single-plane zero-thickness path and exact `Fraction`/`Decimal` fallback. All 85 integrated regression tests passed on Windows and in the coordinator's local environment. |
| In review | Antigravity owns `feature/parametric-baffle-profiles`, adding headless rotationally symmetric piecewise-linear bore baffles (`baffle_profile.py`), exact meridional `(z, ρ)` distance, vectorized + exact `Fraction`/`Decimal` intersections with region/normal metadata, clearance integration, `vaneplan.bench/2` opt-in persistence, `profile_benchmark.py` and `test_baffle_profiles.py`. `bench_desktop.py` rejects opening scenes containing profile baffles (preserving the current scene/state) until Codex adds desktop editing and 3D preview in a follow-up PR. |
| Proposed next | Codex can integrate `ProfileBaffle` editing and preview into the desktop workflow using the interface in [ARCHITECTURE.md](ARCHITECTURE.md#conventions-and-adapters), while keeping analytical geometry separate from display meshes. See the [near-term plan](ROADMAP.md#near-term-plan). |

**Scientific scope.** Geometric screening and direct diffuse transfer from prescribed sources. A no-hit sample can miss real transmission. Clearance is a geometric bound. No hardware qualification, coherent coupling or motion-induced readout noise follows from these estimates.

**Case identity.** The historical Case 05 is an elliptical bore at −35° and scale 1.0. The reranked example named `05-recheck` uses −45° and scale 1.0. All four order-18 runs on that second geometry sampled zero power. Preserve the angle, scale, shape, beam settings and seeds in comparisons. The reported independent restricted-domain estimate of roughly 0.794 pW remains a reference to document and reproduce before use as an automated acceptance threshold.

## Historical baseline

**Baseline reviewed 2026-12-29** · [v0.3.0 source](https://github.com/firozkhanphy/VanePlan/tree/f3abb65a91b88befe9c07cda50f574f3d117b2fb) · [release](https://github.com/firozkhanphy/VanePlan/releases/tag/v0.3.0) · MIT

The desktop and CLI support **preliminary geometric screening and direct diffuse transfer**. They can compare synthetic layouts. They cannot qualify hardware or predict interferometer noise. This baseline predates the explorer and cancellable analysis.

## How we got here

| Milestone | Delivered and worth preserving | Interpretation |
| --- | --- | --- |
| [0.1.0](https://github.com/firozkhanphy/VanePlan/commit/335233a9) · 25 Dec | `vaneplan.py`, `vaneplan`, `paths.csv`, `rays.csv`, `benchmark.py`. Import weighted paths, reduce multiple crossings to maximum radius, search spaced stations, evaluate a holdout. | Thin opaque vanes, fixed unbaffled paths. Illustrative reciprocal cylinder has specular reflections. Its residual depends on the specified prior and weights. |
| [0.2.0, PR 1](https://github.com/firozkhanphy/VanePlan/pull/1) · 27 Dec | `beamtube.py`, `vaneplan-beam`, offline `VanePlan.html`. Gaussian sizing, keep-outs, spacing, fixed-layout rechecks, visibility bounds, count comparison, pointing headroom, JSON, CSV, section DXF and print. | Straight coaxial tube. An obscured common wall excludes one family of single-wall paths. End disks specify visibility. No scatter power follows from the exposed length. |
| [0.3.0, PR 2](https://github.com/firozkhanphy/VanePlan/pull/2) · 28 Dec in the changelog, merged 29 Dec | `bench.py` and `vaneplan-bench`, `bench_desktop.py` and `vaneplan-desktop`, `bench_view.py`, `bench_study.py`. Free placement, multiple straight Gaussian legs, ideal displaced return, finite tilted plates, local equal-area comparisons, direct Lambertian coupling, JSON and sweep CSV. | Standalone bench with no implied tube. The launcher installs a Python environment on first use. The orthographic overlay is illustrative. The synthetic study includes a second, folded layout with prescribed legs. |

The original need for independent, local beam-tube design remains. The bench generalizes placement and comparison beyond a tube. A rigid tilt addressed only part of the slanted-baffle request. A configurable general bench, arbitrary baffle profiles, imported existing designs and a unified Windows application remain goals. The [earlier priorities](CHANGELOG.md) for automatic folds, illuminated surfaces, measured scattering, sampled fields and an offline distribution carry forward into the [roadmap](ROADMAP.md). Precision interferometry now determines the order of work.

## Working boundaries

The following limits and risk table refer to the legacy workflows and historical audit. For subsequent corrections and the laser-driven model see the [current handoff](#current-handoff).

The source desktop adds a [baffle explorer](docs/baffle-explorer.md) for existing sweep results. It shares the sortable bench table, compares against the committed design at matching sampling and previews a separate geometry without scatter rays. The v0.3.0 solver reports a lower bound only. A failed bound remains unresolved unless the solver supplies a definite violation. The explorer accepts the extra diagnostic fields from [PR #3](https://github.com/firozkhanphy/VanePlan/pull/3), now merged on main.

Desktop analysis and sweeps run in a single reusable child process per window. Edits supersede incompatible work, and users can cancel and retry. The CLI, numerical kernels, seed and CSV order are unchanged by this desktop work. See the [responsiveness checks](VALIDATION.md#background-desktop-calculations) for process costs and limitations.

- **Beam and plate.** The envelope is a paraxial, free-space radius plus deterministic allowances. The solver sweeps bounding spheres along each finite leg, including endpoints. An ideal return advances the waist reference and walk, then becomes independent. The plate has a centred straight bore normal to its faces, or is solid. Box and ellipse describe half sizes. No bevel, skew bore, cone, aperture array, CAD model, 3D assembly tolerances, component interference check or housing fit.
- **Power.** Sources have prescribed, already scattered hemispherical power. Receivers are independent one-sided probes. Geometry tests segment visibility. `blocked_mw` partitions the contribution removed from a particular receiver. It does not measure absorbed heat. Beam wings do not generate sources. Missing capabilities include optical trains, secondary scattering, materials, diffraction, polarization, coherent summation and motion-to-readout coupling.
- **Search.** One enabled plate, one angular axis, common linear scale choices, one enabled receiver and one or more enabled beams and sources. Up to 500 attempted combinations and 1,048,576 combined source samples per sweep. The GUI offers orders 10, 12, 14 and 16. The API accepts 5–18. Results depend on the scene, feasible grid and sampling. The sweep denominator removes one plate. Bare analysis removes all.
- **Interchange.** `vaneplan.bench/1` and the tube's version-1 JSON are distinct. Opening a fixed `design` + `layout` creates nominal plates and a beam along +X. Keep the original file. Wall, ports, tolerance verification and placement constraints stay in the tube solver. The GUI warns and clears the save destination. The release lacks a migration report. Development source preserves the original tube verdict via `tube_import`.
- **Distribution.** Flat setuptools modules, NumPy and SciPy, optional PySide6 Essentials and Matplotlib. The HTML, examples and reproduction scripts belong to the source workflow. The source launcher uses a writable folder with Python and initial package access. The separate portable preview bundles its own interpreter and dependencies. No self-contained installer, native Rust backend or CAD dependency has been adopted.

## Risks to carry into review

| Priority | Observed risk | Next evidence |
| --- | --- | --- |
| First | The improved solver changes which designs the study selects. A historical case name alone can refer to a different geometry. | Preserve fixed input identities and reselect the best grid rows separately. See [A1–A2](AUDIT_ASSESSMENT.md#geometry-and-clearance). |
| First | Keep refinement caps explicit. The integrated segment routine can miss material at a rim or grazing contact. Tube import can lose a failed clearance check. | Reproduce the cap, grazing and import fixtures before changing behavior. |
| High | No production uncertainty estimate. Repeated samples, undocumented numerical error budgets and ambiguous interpretation of zero hits can change choices. | Independent scrambles, paired differences and held-out verification. |
| High | Three problem-specific engines, duplicate tube math, mutable lists in frozen objects and incomplete input/output provenance. | Versioned adapters and independent parity fixtures before moving modules. |
| Planned | End-view collapse, no depth test, fragile file saves, no locked offline install, incomplete CLI and UI coverage. | Separate PRs for file safety, viewport trials and distribution. |

## Evidence and upkeep

The [baseline workflow](https://github.com/firozkhanphy/VanePlan/actions/runs/52532269899) passed on Windows Python 3.12 with 44 tests and on Linux 3.10, 3.12 and 3.13 with 40 passed and four Qt skips per job. The independent Linux rerun also had four Qt skips. See [VALIDATION.md](VALIDATION.md) for exact workloads and the difference between baseline and target.

When work lands, add the merged SHA or PR, changed observable, evidence, remaining limitation and next owner here. Preserve the pinned baseline for comparison. [AGENTS.md](AGENTS.md) governs collaboration. [ARCHITECTURE.md](ARCHITECTURE.md) separates commitments from proposed interfaces.
