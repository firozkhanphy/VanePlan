# Project status

**Baseline reviewed 2026-12-29** · [v0.3.0 source](https://github.com/firozkhanphy/VanePlan/tree/f3abb65a91b88befe9c07cda50f574f3d117b2fb) · [release](https://github.com/firozkhanphy/VanePlan/releases/tag/v0.3.0) · MIT

The desktop and CLI support **preliminary geometric screening and direct diffuse transfer**. They can compare synthetic layouts. They cannot qualify hardware or predict interferometer noise. The first decision for the next contributor is which quantity a proposed change will improve.

**Immediate handoff.** The independent numerical work belongs on Antigravity's separate branch. Review its scope before touching clearance, affected tests or the worked study. This documentation change applies no fixes. Start with [the assessment](AUDIT_ASSESSMENT.md) and [validation gates](VALIDATION.md). Check [open PRs](https://github.com/firozkhanphy/VanePlan/pulls) before claiming work. There were 12 commits, two merged PRs and no issues at the baseline check.

### Concurrent numerical work

[PR 3](https://github.com/firozkhanphy/VanePlan/pull/3) opened during the handoff. Its [02ec00a snapshot](https://github.com/firozkhanphy/VanePlan/commit/02ec00ae8b55a8ce0022f2f26549ce7438a98ece) was checked separately from the release. All 171 clearance classifications agreed with the independent reference, including 111 positive cases. Its diagnostic fields still need review for outer box corners and thin plates. See [the two diagnostic fixtures](VALIDATION.md#diagnostic-contract-checks). This snapshot is outside the v0.3.0 results below. No merge or approval is implied.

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

- **Beam and plate.** The envelope is a paraxial, free-space radius plus deterministic allowances. The solver sweeps bounding spheres along each finite leg, including endpoints. An ideal return advances the waist reference and walk, then becomes independent. The plate has a centred straight bore normal to its faces, or is solid. Box and ellipse describe half sizes. No bevel, skew bore, cone, aperture array, CAD model, 3D assembly tolerances, contact check or housing fit.
- **Power.** Sources have prescribed, already scattered hemispherical power. Receivers are independent one-sided probes. Geometry tests segment visibility. `blocked_mw` partitions the contribution removed from a particular receiver. It does not measure absorbed heat. Beam wings do not generate sources. Missing capabilities include optical trains, secondary scattering, materials, diffraction, polarization, coherent summation and motion-to-readout coupling.
- **Search.** One enabled plate, one angular axis, common linear scale choices, one enabled receiver and one or more enabled beams and sources. Up to 500 attempted combinations and 1,048,576 combined source samples per sweep. The GUI offers orders 10, 12, 14 and 16. The API accepts 5–18. Results depend on the scene, feasible grid and sampling. The sweep denominator removes one plate. Bare analysis removes all.
- **Interchange.** `vaneplan.bench/1` and the tube's version-1 JSON are distinct. Opening a fixed `design` + `layout` creates nominal plates and a beam along +X. Keep the original file. Wall, ports, tolerance verification and placement constraints stay in the tube solver. The GUI warns and clears the save destination. Headless results carry no migration report.
- **Distribution.** Flat setuptools modules, NumPy and SciPy, optional PySide6 Essentials and Matplotlib. The HTML, examples and reproduction scripts belong to the source workflow. Windows uses `Start-VanePlan.cmd` and a writable folder with Python and initial package access. No self-contained installer, native Rust backend or CAD dependency has been adopted.

## Risks to carry into review

| Priority | Observed risk | Next evidence |
| --- | --- | --- |
| First | v0.3.0 reports 93 clear candidates. A tighter reference gives 111 in the same model. Historical Case 05 deserves review of the wording and ranking. | Preserve fixed input identities and reselect the best grid rows separately. See [A1–A2](AUDIT_ASSESSMENT.md#geometry-and-clearance). |
| First | A refinement cap can hide an inconclusive result. Extreme grazing tests can miss material. Tube import can lose a failed clearance check. | Reproduce the cap, grazing and import fixtures before changing behavior. |
| High | No production uncertainty estimate. Repeated samples, undocumented numerical error budgets and ambiguous interpretation of zero hits can change choices. | Independent scrambles, paired differences and held-out verification. |
| High | Three problem-specific engines, duplicate tube math, mutable lists in frozen objects and incomplete input/output provenance. | Versioned adapters and independent parity fixtures before moving modules. |
| Planned | End-view collapse, no depth test, fragile file saves, no locked offline install, incomplete CLI and UI coverage. | Separate PRs for file safety, viewport trials and distribution. |

## Evidence and upkeep

The [baseline workflow](https://github.com/firozkhanphy/VanePlan/actions/runs/52532269899) passed on Windows Python 3.12 with 44 tests and on Linux 3.10, 3.12 and 3.13 with 40 passed and four Qt skips per job. The independent Linux rerun also had four Qt skips. See [VALIDATION.md](VALIDATION.md) for exact workloads and the difference between baseline and target.

When work lands, add the merged SHA or PR, changed observable, evidence, remaining limitation and next owner here. Preserve the pinned baseline for comparison. [AGENTS.md](AGENTS.md) governs collaboration. [ARCHITECTURE.md](ARCHITECTURE.md) separates commitments from proposed interfaces.
