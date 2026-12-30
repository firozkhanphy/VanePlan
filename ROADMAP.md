# Development roadmap

**Product direction agreed 2026-12-29.** Build a local, general optical bench for precision interferometry. The design loop should let an engineer import or construct a baffle, change the design, check beam and mechanical margins, identify where scattered light goes, and estimate how much couples back into a measurement. Gravitational-wave detectors and similar instruments are the first use cases.

The sequence below is proposed. Milestones describe evidence needed to move on. Release dates, PR numbers and specific implementations remain open. [STATUS.md](STATUS.md) names the baseline. [ARCHITECTURE.md](ARCHITECTURE.md) separates agreed direction from proposed contracts. V1–V6 refer to [VALIDATION.md](VALIDATION.md).

## Near-term plan

**Product decision, 30 December 2026.** The desktop needs a distinctive, coherent engineering interface. Improve the layout, command structure, tools, settings and palette together. The choice of colors, exact layout, rendering backend and release contents remain open.

**Proposed order for the next desktop iteration**

1. Exercise the [integrated preview](STATUS.md#current-handoff) on Windows. Complete the focused contact review. Keep nominal tube imports visibly separate from tolerance-qualified designs.
2. Before adding more toolbars, inventory repeated actions and identify what belongs to the project, the current selection, the viewport and a running analysis. Give new controls shared style definitions and reusable actions. Keep measurement math headless. Avoid a new desktop framework or a palette-only rewrite.
3. Build component inspection and two-component measurements. For beam–plate inspection, label the local coordinates, station, incidence convention and Gaussian radius. Distinguish the infinite plane, bounded face, open bore, solid contact and envelope clearance. Selection and measurement should leave the model and undo history intact.
4. After the intersection work, agree on a local axial profile with entrance and exit dimensions and finite edge thickness. Start with conical and beveled bores and a cylindrical limit. Share the profile between geometry, clearance, editing and preview. Preserve the longer-term arbitrary geometry and STEP requirements in M1–M2.
5. Review the complete workflow before the next release. Compare designs at ordinary laptop resolution and 100%, 125% and 150% Windows scaling. Check dense tables, keyboard operation, viewport space, persistent units and readable text or symbol alternatives to color. Verify cancel, preview, apply and undo. Ask the maintainer to choose the visual direction using real bench scenes.

The v0.4.0 workbench is a planning target. Keep the scientific, CAD and coherent-field milestones below visible while delivering smaller increments.

## M0 · Establish reliable comparisons

**First priority.** Keep the v0.3.0 source and study reproducible. Resolve the high-impact numerical findings before expanding the optimizer.

1. Preserve the [merged clearance correction](https://github.com/firozkhanphy/VanePlan/pull/3). For ellipse work, compare a robust distance method against the [full-grid reference](AUDIT_ASSESSMENT.md#reproduce-the-independent-comparison). Preserve fixed Case 05, distinguish lower bounds from intersections and report actual refinement limits. Regenerate affected results in the responsible follow-up PR, retaining inputs and explaining reranked cases.
2. In separate changes, handle the A4 false miss, contact/tie policies, unstable roots and unsupported geometry scales. Exercise the cap counterexample and document behavior at the resource limit. Address grid rounding in both tube engines with a conservative tick rule.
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

Connect the prescribed source model to illumination by beam wings and intercepted power. Model surface regions, specular and diffuse response, then bounded measured BRDF/BTDF data. Distinguish surface load from lost receiver contribution. Track non-sequential paths, splits and losses. Validate direct and multibounce results before introducing next-event estimation, multiple importance sampling or Russian roulette.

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
