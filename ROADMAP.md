# Development roadmap

**Product direction revised 30 December 2026.** VanePlan is a standalone non-sequential stray-light simulation and baffle engineering application for precision laser interferometry. Build an unbaffled optical system, trace the laser through surfaces to a detector, identify an unwanted path, place a baffle and remeasure both stray power and science throughput. Support the optics needed for that experiment. A general sequential lens design suite is outside scope.

The sequence below is proposed. Milestones describe evidence needed to move on. Release dates, PR numbers and specific implementations remain open. [STATUS.md](STATUS.md) names the baseline. [ARCHITECTURE.md](ARCHITECTURE.md) separates agreed direction from proposed contracts. V1–V6 refer to [VALIDATION.md](VALIDATION.md).

## Near-term plan

The connected experiment takes priority over a standalone measurement inspector. The first headless delivery brings a small part of M1–M3 forward. The broader milestones remain validation and capability goals.

1. **Verify the [headless trace](docs/optical-trace.md).** Check a 1 W TEM₀₀ beam, an oriented finite mirror, two detector maps and the matched absorbing stop. Independently confirm the point and extended references, power ledger, path ancestry and sampling convergence. Keep **Prescribed diffuse transfer** and **Beam clearance** available with their existing inputs.
2. **Demonstrate blank bench to detector on Windows after interface review.** Offer a guided example and a blank project. Edit XYZ, orientation, local axes, laser waist and launch spot, face properties and active detector sides. Use a deliberate Run & Trace action, snapshot-based worker, cancellation, stale-output protection and clear missed-source/back-face diagnostics. Inspect detector and pixel contributions, highlight the ordered paths, then compare a saved reference against a baffled run. Include component measurements within this workflow.
3. **Design the interface around populated experiments.** Scope actions to project, selection, viewport and run. Share commands, typography, spacing and semantic styles. Distinguish units, path types, estimator connections, status and uncertainty. Check keyboard access, editing, preview, undo, cancellation, tables and maps at 100%, 125% and 150% Windows scaling. Select the visual direction with the maintainer. Renderer and palette remain open.
4. **Extend validated geometry and materials.** Adapt the profiles from Antigravity’s merged [#9](https://github.com/firozkhanphy/VanePlan/pull/9) as absorbing geometry in the optical trace and compare with straight plates before adding editor and preview support. Add a non-absorbing baffle with its own face scatter, virtual monitors, splitters, lenses and named versioned BSDFs incrementally, each with analytic checks. Preserve the arbitrary geometry, mandatory STEP, mesh, phase, mode and noise requirements below.

The v0.4.0 workbench is a planning target. The owner decides its contents and release timing.

## M0 · Establish reliable comparisons

**Ongoing regression gate.** Keep the v0.3.0 source and study reproducible. Resolve the high-impact numerical findings before expanding the optimizer.

1. Preserve the [merged clearance correction](https://github.com/firozkhanphy/VanePlan/pull/3). For ellipse work, compare a robust distance method against the [full-grid reference](AUDIT_ASSESSMENT.md#reproduce-the-independent-comparison). Preserve fixed Case 05, distinguish lower bounds from intersections and report actual refinement limits. Regenerate affected results in the responsible follow-up PR, retaining inputs and explaining reranked cases.
2. Retain the [#7](https://github.com/firozkhanphy/VanePlan/pull/7) regression cases for the A4 false miss, contact policy and unstable roots. Test each new primitive at its declared scales. Exercise the cap counterexample and document behavior at the resource limit. Address grid rounding in both tube engines with a conservative tick rule.
3. Preserve tube-import diagnostics in headless reports and prevent a failed original tolerance check from disappearing. Document sample dependence, zero-hit handling and sweep denominators. Establish finite-disk references and replicated uncertainty before ranking weak leakage.
4. Protect current workflows with installed CLI, Node parity and Qt tests. Add focused regression cases for each fix. Improve atomic saves and the end-on view independently of any renderer replacement.

**Exit.** V1–V4 fixtures are reproducible, numerical limits are visible, historical changes are explained, and the next reviewer can reproduce each corrected verdict.

## M1 · Agree on interfaces and test the hardest assumptions

- Review units, poses, stable IDs, surface and medium semantics, ray and path payloads, complex fields and tolerances together. Exercise them with a minimal headless scene. Define migration and error reporting before freezing any new schema. Preserve current CLIs and the version-1 readers.
- Run an early STEP feasibility study on synthetic assemblies, repeated instances and a beveled baffle. Compare a boundary representation with an analysis mesh, including face remapping and unit recovery. Assess Windows installation and redistribution. Preserve the CAD source for reversible modifications.
- Introduce the V5 moving-return calculation as a small **independent Python reference**. Record plane, polarization, coherence group, optical path and phase sign in the first path contract. General scattering can follow without discarding the information the coherent solver will require.
- Profile current numerical workloads, including zero-weight filtering. Compare the Python baseline with a narrowly scoped Rust trial only for a measured bottleneck. Start the V6 viewport comparison using the CAD fixture. Keep experiments isolated from release dependencies.

**Exit.** Reviewers can round-trip representative tube and bench examples with a loss report, identify any unsupported quantity, and reproduce the coherent reference. Record the results of each technical trial, including decisions to defer.

## M2 · Model real baffles and optical assemblies

- Implement local frames and instancing, analytic skew bores, off-centre and multiple openings, slants, wedges, bevels, knife edges, cones and housings. Specify finite edge treatment. Restore pivot, web, spacing, decentre and pose tolerances. Include interference checks.
- Deliver STEP and appropriate mesh import for analysis. Select components and faces, modify placement, properties and supported features without destroying the original, save the configuration, reimport and compare alternatives. Track tessellation and repair errors separately from display quality.
- Start with finite plane mirrors and automatic folds, then windows, splitters, curved and powered elements and translated returns. Introduce explicit media, phase path and Gaussian propagation conventions. Extend to astigmatism and nonideal beam quality only with defined limits.

**Exit.** A synthetic imported assembly and its analytic equivalent agree within the V5 error budget. An engineer can compare the baseline and a changed design under consistent tolerances and reproduce a folded optical path. **STEP remains mandatory** for the intended product even if early geometry increments ship separately.

## M3 · Trace scattered power from the incident beam

Extend the laser-driven model to more illuminated faces and beam-wing interception. Preserve independently prescribed diffuse sources as a separate model. Model surface regions, specular and diffuse response, then bounded measured BRDF/BTDF data. Distinguish surface load from lost receiver contribution. Track non-sequential paths, splits and losses. Validate direct and multibounce results before introducing next-event estimation, multiple importance sampling or Russian roulette.

**Exit.** Report where power originated, each contributing path, energy residuals, numerical and measurement uncertainty and unresolved weak signals. Pass V3–V5. Publish reproducible synthetic benchmarks. Compare measured data only where provenance and redistribution allow.

## M4 · Predict coherent coupling and readout noise

Propagate sampled complex fields with explicit edge diffraction, polarization and phase references. Couple them into receiver modes. Include surface motion, phase evolution, quadrature and instrument transfer. A radiometric scatter table alone cannot supply path phases. Compare linear response and nonlinear motion under documented assumptions.

**Exit.** Reproduce the V5 analytic field and moving-return tests end to end. Demonstrate sampling and window convergence, quantify phase error, and validate a representative interferometer response against an independent model before using it as a design objective.

## M5 · Optimize and deliver the unified Windows application

Develop the desktop incrementally across M1–M4. Preserve cancellable bench analysis and sweeps, expose path and error diagnostics and adopt a viewport after the V6 comparison. Compare fast discrete search against exact small cases. Expand to constrained shape, position and tolerance optimization only when the objective and error bars are credible. Validate finalists independently.

Preserve offline tube sizing, fixed-layout rechecks, visibility inspection, pointing headroom, count comparisons and useful exports in the desktop workflow or agree on explicit retirements. Publish migration examples and check old files before retiring `VanePlan.html`. Maintain Python/JS parity while both implementations remain supported.

**Exit.** A clean Windows machine can install offline and reproduce a saved study. Provide dependency locks, license review, integrity information and a versioned migration path. Demonstrate an imported baffle comparison from geometry through a stated optical observable with reproducible errors. Obtain explicit maintainer approval before a release.

## Coordination

Use the [current handoff](STATUS.md#current-handoff) and [live pull requests](https://github.com/firozkhanphy/VanePlan/pulls) for owners and dependencies. Keep a single writer per overlapping change. Follow [AGENTS.md](AGENTS.md) when handing work to another contributor.
