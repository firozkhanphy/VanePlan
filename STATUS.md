# Project status

## **Current handoff**

**2 January 2027** · [Verified main 09fdaf9](https://github.com/firozkhanphy/VanePlan/tree/09fdaf90b96311a5a097cdca140e848dea5c8475) · [Live PRs](https://github.com/firozkhanphy/VanePlan/pulls) · [Released v0.3.0](https://github.com/firozkhanphy/VanePlan/releases/tag/v0.3.0)

**Decision.** Optimize baffles for [scattered power inside a defined spatial footprint](ARCHITECTURE.md#spatial-overlap-power) while protecting science throughput and clearance. The current optical trace reports detector powers and maps. A configurable footprint comparison is the next scientific deliverable. No phase or noise calculation is required for it.

### What runs on this main revision

- [#11](https://github.com/firozkhanphy/VanePlan/pull/11), [#12](https://github.com/firozkhanphy/VanePlan/pull/12) and [#15](https://github.com/firozkhanphy/VanePlan/pull/15) connect the laser, finite mirrors, absorbing plates and axisymmetric profiles to circular detectors in the [desktop workbench](docs/desktop-trace.md). Try the [folded mirror comparison](docs/desktop-trace.md#folded-mirror-verification). It measures the entire D2 detector. The older prescribed-source explorer solves a different problem.
- [#14](https://github.com/firozkhanphy/VanePlan/pull/14) adds optional [baffle illumination by region](docs/baffle-illumination.md) to the headless trace. A baffle absorbs every incident ray. Surface loading and reduction at a detector are different quantities. The transport model permits one scatter generation. Real baffle scatter, arbitrary CAD solids and STEP import remain open.
- [#16](https://github.com/firozkhanphy/VanePlan/pull/16) adds an optional headless [detector-directed estimator](docs/detector-nee.md) for direct Lambertian scatter. It excludes specular legs after scatter. The forward trace remains the physical power ledger.
- [#18](https://github.com/firozkhanphy/VanePlan/pull/18) preserves original tube reserve diagnostics, strengthens numeric inputs and makes bench file and CSV writes atomic through the covered APIs. Legacy desktop direct writes still need separate coverage. The explorer can show “Unresolved” for a known source reserve failure. Edited geometry needs fresh tube qualification.
- [#17](https://github.com/firozkhanphy/VanePlan/pull/17) supplies an isolated [analytical return example](docs/coherent-return.md). It takes coupling as input. Leave it separate until interferometer modelling is commissioned.

### Integration and next owner

| Owner at this checkpoint | Scope and next action |
| --- | --- |
| Codex | [#13](https://github.com/firozkhanphy/VanePlan/pull/13), draft at `8e741df` on `feature/technical-drawing`, includes `48d2f4b`. Codex owns the branch. Maintainer review covers Windows navigation, picking and the distinction between hiding a drawing and excluding a stop from transport. |
| Antigravity | [#16](https://github.com/firozkhanphy/VanePlan/pull/16), merged at `09fdaf9` from `83d55ba`. Integration complete. No second estimator task assigned. |
| Coordinator | Reconcile #13 here after its review. Assign one writer for the [headless footprint comparison](ROADMAP.md#near-term-plan) after checking the estimator interface. No parallel implementation or new coherent work is assigned. |

**Checks at this checkpoint.** On Linux with Qt offscreen, `python -m unittest -v` passed all 157 tests on `48d2f4b`. The four files added or changed by #16 match the tested head. Its five targeted tests passed separately. See [main CI](https://github.com/firozkhanphy/VanePlan/actions/runs/53302363432) and [targeted checks](VALIDATION.md#integration-checks). In a separate combination of #13 at `8e741df` with `09fdaf9`, all 25 tests in `test_detector_nee test_technical_view test_baffle_editor` passed offscreen. Interactive Windows input remains unverified. Use the [collaboration rules](AGENTS.md#coordinate-through-github) and live PRs to resume.

<details>
<summary>Desktop branch notes from earlier checkpoints. The current handoff supersedes assignments and review states below.</summary>

**2 January 2027 · Profile baffle editor ready for review.** [Main at f66dfce](https://github.com/firozkhanphy/VanePlan/tree/f66dfcec327940ec9d3e2d79d1f9acd43d5de903) includes the [profile absorber adapter](https://github.com/firozkhanphy/VanePlan/pull/11) and [desktop optical trace](https://github.com/firozkhanphy/VanePlan/pull/12). Codex owns `feature/interactive-profile-baffles` with [implementation c1a8f83](https://github.com/firozkhanphy/VanePlan/commit/c1a8f83e6cb184712c7162bfea4f4efd4f82c1d9). The [published v0.3.0 release](https://github.com/firozkhanphy/VanePlan/releases/tag/v0.3.0) predates these changes.

**Try it.** In Optical trace, run the folded example, capture the baseline, choose **+ Add → Design baffle…** and trace again. The [desktop guide](docs/desktop-trace.md#design-a-baffle) covers circular Plates, cylinders, cones, bevels, finite knife edges, custom stations, reversal, pose, measurement and replay. Every listed stop participates. Guides are graphical. Delete removes a physical component. Optical snapshots retain their local origins. Legacy benches with profiles remain CLI-only. The baffles are perfect absorbers and the optical model allows one scatter generation.

**Evidence.** In the [matched experiment](docs/desktop-trace.md#folded-mirror-verification), D1 unscattered power stayed at 0.990 W. D2 scatter was 9.8381, 1.3885 and 9.8381 µW with B absent, intercepting and moved clear respectively. Three distinct worker inputs reproduced after saving, reopening and retracing. See the guide for hits, sampling errors, absorption and hashes. Zero sampled hits cannot prove extinction.

**Checks.** On Linux offscreen with Python 3.12.14, NumPy 2.3.5, SciPy 1.17.0 and PySide6 6.12.1, `python -m unittest -v` passed all 134 tests. Source and installed desktop smoke passed. [Windows CI](https://github.com/firozkhanphy/VanePlan/actions/runs/53272605844) passed all 134 and the launcher smoke test at c1a8f83. An isolated checkout with Antigravity's [#14 at e873cdb](https://github.com/firozkhanphy/VanePlan/pull/14) passed 14 editor and illumination tests with Qt scaling 1.5. The desktop uses the existing trace outputs.

**Next handoff.** The coordinator owns [#13 at d3a9ae2](https://github.com/firozkhanphy/VanePlan/pull/13). Its base predates #11. An isolated combination with current main and this editor passed 31 targeted tests. The experimental renderer still accepts Plates only. A profile import there leaves the project, results, selection, history and baseline intact. Update the drawing workspace to the integrated engine, adapt `technical_view/parts.py` and `viewport.py` for profile outlines, bore picking, labels and extents using actual station limits, then opt in with `TechnicalView.supports_profiles = True`. Keep drawing visibility independent of the Trace column and `StopTrial.job()`. Repeat the three-scene check and test Windows mouse input and scaling before promotion. The maintainer decides integration and release.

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
