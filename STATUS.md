# Project status

## Current handoff

**30 December 2026 · Headless optical trace under review.** [The starting revision 2cb66ce](https://github.com/firozkhanphy/VanePlan/tree/2cb66ce9b1ec4db7deff6cc77fa86ee4fe42cde7) includes the [#7](https://github.com/firozkhanphy/VanePlan/pull/7) plate intersection fixes. The existing bench performs **Prescribed diffuse transfer** and **Beam clearance**. [Published v0.3.0](https://github.com/firozkhanphy/VanePlan/releases/tag/v0.3.0) predates the new trace and subsequent desktop work.

**[PR #10](https://github.com/firozkhanphy/VanePlan/pull/10)** [`feature/laser-to-detector` at 4981353](https://github.com/firozkhanphy/VanePlan/tree/49813534e552078e547c4b430b7445ebac0269c7) adds [an explicit laser-to-detector experiment](docs/optical-trace.md). Run `python -m optical_trace` from source with the numerical dependencies. The trace connects a Gaussian source, mirror-face power split, nearest physical hits, detector maps and a matched absorbing stop. The [validation checks](VALIDATION.md#laser-to-detector) cover ancestry, power closure, the point limit and an independent footprint calculation. Weak signals require replicated sampling. This is a geometric power model with one scatter generation and no field or hardware validation.

**Integration.** Antigravity’s [#9](https://github.com/firozkhanphy/VanePlan/pull/9) merged into [main at f4726bc](https://github.com/firozkhanphy/VanePlan/tree/f4726bc68ee3b51b5550c91998e60c51d4279931) during review. The headless bench supports parametric profiles. The optical trace uses the existing Plate adapter only. The combined source passed 111 tests including both sets of regressions.

**Next handoff.** Check the point-event result, mirror orientation, physical ledger and stop independently before adoption. Once the interfaces are accepted, Codex should demonstrate a blank-to-result Windows trace with path highlighting, measurements and a matched comparison. This [revised priority](ROADMAP.md#near-term-plan) supersedes separate inspector or profile-editor work. The maintainer decides integration and release.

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

The source desktop adds a [baffle explorer](docs/baffle-explorer.md) for existing sweep results. It shares the sortable bench table, compares against the committed design at matching sampling and previews a separate geometry without scatter rays. The v0.3.0 solver reports a lower bound only. A failed bound remains unresolved unless the solver supplies a definite violation. The explorer accepts the extra diagnostic fields from [PR #3](https://github.com/firozkhanphy/VanePlan/pull/3), now merged on main.

Desktop analysis and sweeps run in a single reusable child process per window. Edits supersede incompatible work, and users can cancel and retry. The CLI, numerical kernels, seed and CSV order are unchanged by this desktop work. See the [responsiveness checks](VALIDATION.md#background-desktop-calculations) for process costs and limitations.

- **Beam and plate.** The envelope is a paraxial, free-space radius plus deterministic allowances. The solver sweeps bounding spheres along each finite leg, including endpoints. An ideal return advances the waist reference and walk, then becomes independent. The plate has a centred straight bore normal to its faces, or is solid. Box and ellipse describe half sizes. No bevel, skew bore, cone, aperture array, CAD model, 3D assembly tolerances, component interference check or housing fit.
- **Power.** Sources have prescribed, already scattered hemispherical power. Receivers are independent one-sided probes. Geometry tests segment visibility. `blocked_mw` partitions the contribution removed from a particular receiver. It does not measure absorbed heat. Beam wings do not generate sources. Missing capabilities include optical trains, secondary scattering, materials, diffraction, polarization, coherent summation and motion-to-readout coupling.
- **Search.** One enabled plate, one angular axis, common linear scale choices, one enabled receiver and one or more enabled beams and sources. Up to 500 attempted combinations and 1,048,576 combined source samples per sweep. The GUI offers orders 10, 12, 14 and 16. The API accepts 5–18. Results depend on the scene, feasible grid and sampling. The sweep denominator removes one plate. Bare analysis removes all.
- **Interchange.** `vaneplan.bench/1` and the tube's version-1 JSON are distinct. Opening a fixed `design` + `layout` creates nominal plates and a beam along +X. Keep the original file. Wall, ports, tolerance verification and placement constraints stay in the tube solver. The GUI warns and clears the save destination. Headless results carry no migration report.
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
