# Development roadmap

**Product direction revised 2 January 2027.** VanePlan is a standalone non-sequential stray-light simulation and baffle engineering application for precision laser interferometry. Build an unbaffled optical system, trace the laser through surfaces to a detector, identify an unwanted path, place a baffle and remeasure both stray power and science throughput. Support the optics needed for that experiment. A general sequential lens design suite is outside scope.

The sequence below is proposed. Milestones describe evidence needed to move on. Release dates, PR numbers and specific implementations remain open. [STATUS.md](STATUS.md) names the baseline. [ARCHITECTURE.md](ARCHITECTURE.md) separates agreed direction from proposed contracts. V1–V6 refer to [VALIDATION.md](VALIDATION.md).

## Near-term plan

**Accepted priority.** Minimize total scattered power in a specified spatial region of the readout plane, subject to science throughput, clearance and mechanical constraints. This is a radiometric design proxy. Interferometer noise prediction is a separate long-term goal. See the [measurement definition](ARCHITECTURE.md#spatial-overlap-power).

**Proposed delivery order**

1. **Finish the current integrations.** Use the [live handoff](STATUS.md#current-handoff). Preserve the folded mirror experiment, the classic workflows and the approved technical drawing style. On Windows check pan, orbit, selection, scaling and trace participation independently of visibility. Keep the direct scatter estimator optional.
2. **Measure the footprint headlessly.** Define the detector, reference beam footprint and acceptance limits once per study. Reuse forward transport. Return scattered watts inside and outside the region, whole-detector scatter, unscattered throughput and per-replicate estimates. Pass the [footprint tests](VALIDATION.md#spatial-overlap-acceptance) including a ranking reversal. Validate any detector-directed estimate separately for its supported paths.
3. **Compare actual baffles.** Show the same region and numbers on the detector map, in saved studies and in exports. Reproduce absent, intercepting and moved-clear results. Then vary position, bore and profile on a small explicit grid. Reject infeasible designs, separate unresolved differences and recheck finalists on independent samples. Include a simple case with a known optimum before automating larger searches.
4. **Improve physical coverage where it changes a decision.** Add per-surface materials and validated baffle scatter, including the extra scatter generation needed for mirror-to-baffle-to-detector paths. Add monitors, splitters, lenses and reusable BSDFs incrementally. Extend to non-axisymmetric and imported designs under M2. Scope all earlier conclusions to perfectly absorbing baffles.

The v0.4.0 workbench is a planning target. The maintainer decides its contents and release timing.

## M0 · Establish reliable comparisons

**Ongoing regression gate.** Keep the v0.3.0 source and study reproducible. Resolve the high-impact numerical findings before expanding the optimizer.

1. Preserve the [merged clearance correction](https://github.com/firozkhanphy/VanePlan/pull/3). For ellipse work, compare a robust distance method against the [full-grid reference](AUDIT_ASSESSMENT.md#reproduce-the-independent-comparison). Preserve fixed Case 05, distinguish lower bounds from intersections and report actual refinement limits. Regenerate affected results in the responsible follow-up PR, retaining inputs and explaining reranked cases.
2. Retain the [#7](https://github.com/firozkhanphy/VanePlan/pull/7) regression cases for the A4 false miss, contact policy and unstable roots. Test each new primitive at its declared scales. Exercise the cap counterexample and document behavior at the resource limit. Address grid rounding in both tube engines with a conservative tick rule.
3. Keep the original tube reserve check from [#18](https://github.com/firozkhanphy/VanePlan/pull/18) visible through analysis and sweeps. Distinguish original failure from unresolved geometry in the desktop. Document sample dependence, zero-hit handling and sweep denominators. Establish finite-disk references and replicated uncertainty before ranking weak leakage.
4. Protect current workflows with installed CLI, Node parity and Qt tests. Add focused regression cases for each fix. Extend interrupted-write coverage to remaining desktop save paths and test end-on views.

**Exit.** V1–V4 fixtures are reproducible, numerical limits are visible, historical changes are explained, and the next reviewer can reproduce each corrected verdict.

## M1 · Agree on interfaces and test the hardest assumptions

- Review units, poses, stable IDs, surface and medium semantics, radiometric weights, path records and tolerances together. Exercise them with a minimal headless scene. Define migration and error reporting before freezing any new schema. Preserve current CLIs and the version-1 readers.
- Run an early STEP feasibility study on synthetic assemblies, repeated instances and a beveled baffle. Compare a boundary representation with an analysis mesh, including face remapping and unit recovery. Assess Windows installation and redistribution. Preserve the CAD source for reversible modifications.
- Keep the [standalone V5 reference](docs/coherent-return.md) available. Defer complex payloads, field propagation and noise work to M4. Preserve physical coordinates, path provenance and units for future extensions.
- Profile current numerical workloads, including zero-weight filtering. Compare the Python baseline with a narrowly scoped Rust trial only for a measured bottleneck. Start the V6 viewport comparison using the CAD fixture. Keep experiments isolated from release dependencies.

**Exit.** Reviewers can round-trip representative tube and bench examples with a loss report and identify any unsupported quantity. Record the results of each technical trial, including decisions to defer.

## M2 · Model real baffles and optical assemblies

- Extend the current placed cylinders, cones, bevels and finite knife edges to instancing, skew bores, off-centre and multiple openings, slants, wedges and housings. Specify finite edge treatment. Restore pivot, web, spacing, decentre and pose tolerances. Include interference checks.
- Deliver STEP and appropriate mesh import for analysis. Select components and faces, modify placement, properties and supported features without destroying the original, save the configuration, reimport and compare alternatives. Track tessellation and repair errors separately from display quality.
- Extend finite plane mirrors and folded paths to windows, splitters, curved and powered elements and translated returns. Introduce explicit media and Gaussian propagation conventions. Extend to astigmatism and nonideal beam quality only with defined limits.

**Exit.** A synthetic imported assembly and its analytic equivalent agree within the V5 error budget. An engineer can compare the baseline and a changed design under consistent tolerances and reproduce a folded optical path. **STEP remains mandatory** for the intended product even if early geometry increments ship separately.

## M3 · Trace scattered power from the incident beam

Extend the laser-driven model to more illuminated faces and beam-wing interception. Preserve independently prescribed diffuse sources as a separate model. Model surface regions, specular and diffuse response, then bounded measured BRDF/BTDF data. Distinguish surface load from lost receiver contribution. Track non-sequential paths, splits and losses. Validate direct next-event estimation against independent integrals. Require separate references before extending it to multibounce paths or combining sampling methods.

**Exit.** Report where power originated, each contributing path, energy residuals, numerical and measurement uncertainty and unresolved weak signals. Pass V3, V4 and the relevant V5 scattering checks. Publish reproducible synthetic benchmarks. Compare measured data only where provenance and redistribution allow.

## M4 · Predict coherent coupling and readout noise

**Deferred until the maintainer activates interferometer noise prediction.** M4 does not gate baffle optimization or desktop delivery. No phase tracking in routine studies.

Propagate sampled complex fields with explicit edge diffraction, polarization and phase references. Couple them into receiver modes. Include surface motion, phase evolution, quadrature and instrument transfer. A radiometric scatter table alone cannot supply path phases. Compare linear response and nonlinear motion under documented assumptions.

**Exit.** Reproduce the V5 analytic field and moving-return tests end to end. Demonstrate sampling and window convergence, quantify phase error, and validate a representative interferometer response against an independent model before using it as a design objective.

## M5 · Optimize and deliver the unified Windows application

Develop the desktop incrementally alongside M1–M3. Preserve cancellable bench analysis and sweeps, expose path and error diagnostics and adopt a viewport after the V6 comparison. Compare fast discrete search against exact small cases. Expand to constrained shape, position and tolerance optimization only when the objective and error bars are credible. Validate finalists independently.

Preserve offline tube sizing, fixed-layout rechecks, visibility inspection, pointing headroom, count comparisons and useful exports in the desktop workflow or agree on explicit retirements. Publish migration examples and check old files before retiring `VanePlan.html`. Maintain Python/JS parity while both implementations remain supported.

**Exit.** A clean Windows machine can install offline and reproduce a saved study. Provide dependency locks, license review, integrity information and a versioned migration path. Demonstrate an imported baffle comparison from geometry through a stated optical observable with reproducible errors. Obtain explicit maintainer approval before a release.

## Coordination

Use the [current handoff](STATUS.md#current-handoff) and [live pull requests](https://github.com/firozkhanphy/VanePlan/pulls) for owners and dependencies. Keep a single writer per overlapping change. Follow [AGENTS.md](AGENTS.md) when handing work to another contributor.
