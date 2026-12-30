# Designing a baffle on an optical bench

Version 0.3.0 · Firoz Khan · MIT

This guide follows one question. How far can a plate be tilted to screen an off-axis scatter source while two displaced laser beams still fit through its aperture? The bench has no implicit enclosure. A second example uses perpendicular beam legs and two independent sources. All dimensions and powers are synthetic.

![Desktop view of the two-leg example with a sweep in progress](bench.png)

## Start on Windows

1. Extract the desktop release ZIP to a writable folder. Use a standard 64-bit Python installation. Python 3.12 is the Windows test configuration.
2. Run **Start-VanePlan.cmd**. It creates a private `.venv` in that folder and uses pip to install the desktop dependencies on first use. This requires access to the Python package index. Subsequent sessions use the local environment.
3. Select **Aperture 1**. Double-click to edit dimensions. Use **Disable** to check the unbaffled result, then enable it again.
4. Drag to orbit, right-drag to pan and scroll to zoom. Double-click the viewport to refit. Use **Top**, **Side** or **End** to inspect registration. The display is an orthographic overlay with transparent faces. It shows a subset of paths for orientation. The numerical intersections use the full solids.
5. On **Baffle sweep**, select **Azimuth**, enter `-45 45 5` for start, end and increment, and enter `0.95 1 1.05` for the scale factors. Tick **Match area**. Use **Sweep** and export the CSV before applying a row. The top metrics refer to the current scene until you choose **Apply row**.
6. Review both rows in **Beam clearance**. Raise **Samples** and check the receiver again. **Undo** restores the previous geometry. **Save as** writes an editable scene. **Export** writes a report containing the inputs, sample count, seed, pair results and clearance checks. Open the saved scene to edit it again.

Choose **New** for an empty bench. Add a beam, a source, a receiver and any number of baffles within the component limits. A scene without a beam can still report receiver power. The optimiser requires a protected beam and one active receiver. To compare several receivers, evaluate all of them and then enable one at a time for the sweep.

For a managed workstation, use your approved package source and storage. The numerical analysis runs locally. The desktop program does not upload scenes. Only synthetic examples belong in public bug reports.

## One bench, several options

The protected legs run 260 mm along +X and −X with a 6 mm Y separation. Each starts from the same ideal 1064 nm beam model with a 1.15 mm waist radius and an initial waist station of 95 mm on the outgoing leg. The return generator includes 24 mm of extra propagation. The plate centre is at (118, 0, 0) mm. Its outer dimensions are 62 × 38 mm, its thickness is 2 mm and the ellipse has 10 × 5 mm semi-axes. The source at (251, 19, 1) mm emits 0.8 mW diffusely into its front hemisphere. The receiver at (6, 3, 0) mm has a 6 mm radius.

The grid contains 19 azimuths, three scales and three opening shapes. Of 171 combinations, 111 satisfy the clearance check (51 ellipse, 17 circle and 43 rectangle clear; up from 33 of 57 ellipses and 93 of 171 total under the earlier v0.3.0 inscribed-ball ellipse lower bound). The comparison below re-evaluates selected layouts at higher sampling. Bare receiver power is about 475.37 nW.

| Example | Opening | Azimuth | Scale | Power at receiver | Reserved margin (lb) |
| --- | --- | ---: | ---: | ---: | ---: |
| 01 · Normal | Ellipse | 0° | 1 | 145.44 nW | +1.113 mm |
| 02 · Initial scene | Ellipse | +20° | 1 | 106.62 nW | +0.959 mm |
| 03 · Tilt only | Ellipse | −40° | 1 | 1.45 nW | +0.319 mm |
| 04 · Tilt and size | Ellipse | −45° | 1.05 | 0.21 nW | +0.145 mm |
| 05 · Reselected (`05-recheck`) | Ellipse | −45° | 1 | 0.00 nW (no hits) | −0.209 mm · alignment violation |
| 05 (v0.3.0 historical) | Ellipse | −35° | 1 | 8.62 nW | +0.599 mm · clear (was −0.195 mm) |
| 06 · Equal area | Circle | −10° | 1 | 3.05 nW | +0.214 mm |
| 07 · Equal area | Rectangle | −35° | 1 | 0.80 nW | +0.112 mm |

Compare 01 and 03 to isolate tilt. Keep the historical v0.3.0 Case 05 geometry (`−35°`, scale `1`, `8.62 nW`, originally reported as `−0.195 mm · review`) distinct from the reselected `−45°`, scale `1` geometry produced by `bench_study.py`. With exact point-to-ellipse distance, `−35°`, scale `1` is `clear` at `+0.599 mm` lower bound (`+0.601 mm` upper witness on the Return leg; Outbound `+0.748` to `+0.750 mm`). On the reselected `−45°`, scale `1` layout, all margins below use the swept-sphere beam model:

- **Outbound leg:** reserved `[−0.060, −0.058] mm` (`violated`), alignment `[+0.090, +0.092] mm` (`clear`), centred Gaussian `[+0.339, +0.341] mm` (`clear`) → `reserve_exceeded`.
- **Return leg:** reserved `[−0.209062, −0.207076] mm` (`violated`), alignment `[−0.059062, −0.057076] mm` (`violated`), centred Gaussian `[+0.329139, +0.331124] mm` (`clear`) → `alignment_violation` (beam axis remains `separated`).

Zero detected paths on `−45°`, scale `1` at 262,144 samples is strictly a **sampling result**, not proof of zero light; independent restricted integration predicts about **0.794 pW** of direct transfer for that geometry. That figure is neither a measurement nor resolved by the release Sobol estimator.

Compare 03, 06 and 07 at the same local area of 50π mm²: the tilted ellipse outperforms the circle (1.45 vs 3.05 nW, with larger margin +0.319 vs +0.214 mm) and narrows the gap to the rectangle (0.80 nW). Their angles differ because each is optimised separately. To isolate shape, enter a single angle such as `0 0 5` and scale `1` with **Match area** checked. Equal area is measured in the plane of the plate. The projected area depends on incidence.

The rectangular result depends strongly on the patch location. Test it by moving the source in Z or adding another patch. A different source map, reserve, tolerance model or coating can change the ranking. The screen omits scatter from the plate itself.

### Reproduce the study

From the repository root with the desktop dependencies installed, run the following commands. The first command generates eight editable scene files plus `sweep.csv` and `comparison.csv` in a new or existing output folder. Use a fresh folder to preserve previous runs.

```sh
python bench_study.py results
python bench.py results/02-start.json --sweep "Aperture 1" --scales 0.95 1 1.05 --compare-openings --order 16 --csv candidates.csv
python bench.py results/07-box.json --order 18 --seed 86
python -m unittest -v
```

The second command prints a JSON report. All power fields ending in `_mw` use milliwatts. Multiply by 10⁶ for nW. The installed command `vaneplan-bench` accepts the same arguments. Example 08 is a separate bench with a right-angle fold, an elevated source, a circular stop and a rolled rectangular opening. Its two legs are prescribed. No mirror is inferred at their joint.

The study ranks at 65,536 samples per pair with seed 17. It then checks selected cases at 4,096, 65,536 and 262,144 samples per pair for scrambled Sobol seeds 17, 21, 59 and 86. The table reports the mean of the largest runs. For case 07 the range across those four runs was 0.790–0.801 nW; for case 04 it was 0.195–0.215 nW; for case 03 it was 1.434–1.468 nW. Reselected case 05 (`−45°`, scale `1`) recorded 0.000 nW on all four runs, a sampling result only (independent restricted integration predicts about 0.794 pW, which is neither a measurement nor resolved by the release Sobol estimator). The range is a numerical repeatability check, without a statistical coverage guarantee. Change the seed and sample count when checking weak leakage. Zero detected samples only indicate that the sampled paths missed the opening.

## Component conventions

- All positions use one right-handed Cartesian frame in mm. Enter vector components separated by spaces. Angles use degrees. A normal at azimuth 0° and elevation 0° points along +X. Azimuth rotates toward +Y. Elevation tips toward +Z. Positive roll turns local U toward V about the normal. At zero rotation U is +Y and V is +Z.
- The baffle is a straight extrusion centred on its midplane, with a concentric through-hole normal to that plane. Use ellipse with equal radii for a circle. Use box for a rectangle, or solid to omit the opening. Enter **half** sizes. A 20 × 10 mm slot uses `10 5`. The thickness can be zero. Edges count as material.
- Beam legs have explicit start and end positions. The waist station is signed distance from the start in the propagation direction. Negative values put the waist upstream. Each leg has its own waist, wavelength, radial offset, radial angular error, reserve and Gaussian tail allocation. The latter is a power fraction in ppm.
- **Add return** creates an independent antiparallel leg after a transverse shift and optional extra propagation. For an X-directed incident beam enter `0 6 0 24` to shift 6 mm in Y and advance the Gaussian by 24 extra mm. The ideal return copies the incident beam, advances its waist reference and accumulates the pointing allowance. Subsequent changes to either leg are independent. Model folds with explicit legs. Internal retroreflector geometry, wavefront errors and powered elements require separate models.
- Sources are uniformly emitting Lambertian disks or directional Lambertian points of zero radius. Enter total **already scattered** power into the front hemisphere. Each receiver is an ideal one-sided disk. The disks are probes and emitters. Only enabled baffles occlude rays. Use disjoint source and receiver bounding spheres. Receivers are evaluated independently.
- Sweeps change one baffle at a time over absolute angles and relative linear scales. **Match area** preserves the current aspect ratio for the rectangle and ellipse, plus a circle with equal area. A circular base gives a circle and square. Scale multiplies lengths, so area changes by scale squared. Solid screens use scale 1. The search skips shapes that do not fit the outline, checks every enabled beam against every enabled baffle, then ranks clear rows by receiver power and decreasing margin. The CSV column `relative_to_removed` uses a reference with only the swept baffle removed. The main panel's bare value removes all baffles.
- A sweep accepts up to 500 combinations and 1,048,576 combined source samples. Reduce sample count for exploration. The editor runs analysis synchronously. Large designs can take time. Bench files allow up to 100 objects of each type.

### Import a 0.2 design

Open a saved tube JSON containing both `design` and `layout`. The importer maps tube z to world X, converts each nominal annulus and transfers the beam. A nonzero pivot contributes an additional conservative start offset of |pivot| tan(pointing). There is **no automatic wall, source or receiver**. Tube-specific tolerances, spacing rules and common-wall visibility stay in [the 0.2 solver](BEAM_TUBE.md). A tilted, circular outer edge may leave gaps or protrude beyond a real tube. Check the fit separately.

## Numerical model

### Protected volume

All three margins are computed in the sphere-swept beam model, enclosing each transverse disk in a 3D sphere of the corresponding radius:

- **Centred Gaussian contour:** `k·w(s)` with `k = √(−ln f / 2)` for tail power fraction `f`.
- **Alignment-expanded envelope:** `k·w(s) + offset + s·tan(pointing)`.
- **Reserved envelope:** `k·w(s) + offset + s·tan(pointing) + reserve`.

In plate coordinates, combine the axial distance to the material slab and the exact signed 2D transverse distance in quadrature. Rectangular boundaries use exact Euclidean signed distance (`hypot(max(q_u, 0), max(q_v, 0)) + min(max(q_u, q_v), 0)` for `q = |uv| − half_sizes`). Circles use exact `hypot(u, v) − R`. Ellipses with ordered semi-axes a ≥ b and dimensionless coordinates (p, q) = (|u|/a, |v|/a), r = b/a solve coordinate axes (including inside the evolute cusp p < 1 − r²) in closed form and reduce general points to the strictly monotone convex normal equation

```math
\left(\frac{p}{t + 1}\right)^2 + \left(\frac{r q}{t + r^2}\right)^2 = 1, \qquad t > -r^2.
```

General points use safeguarded Newton updates and geometric bisection fallback across three cancellation-free branches (outside `t > 0`, near-boundary inside `δ = −t ∈ (0, r²/2)` and deep inside `s = t + r² ∈ (0, r²/2]`), requiring tight bracket convergence so the reported error bound reflects actual spread. Any unconverged point falls back to the finite conservative inscribed-ball lower bound, sets `converged=False` (`stop_reason="ellipse_unconverged"`), and withholds invalid upper witnesses (`None`).

The solver subdivides each finite leg with forward floating-point error bounds propagated from world-to-local transforms, trig rotations, shape evaluations, and beam envelopes. Active-set budgets (`max_points=32768`) are enforced **before** allocation alongside separate `max_depth=45` and `ellipse_max_iter=64` limits. When further subdivision cannot beat the floating-point rounding floor, refinement halts with `stop_reason="roundoff_limit"` and `converged=False` rather than certifying an unsupported sign. `subdivision_bound_mm` reports the remaining active-interval Lipschitz half-width (`lip·half`) separately from `roundoff_bound_mm`; `gap_mm = upper_bound_mm − lower_bound_mm` (or `None` if no valid upper witness exists).

An independent finite-segment contact predicate classifies `axis_contact` as `"contact"`, `"separated"` or `"unresolved"` (`axis_intersects` is `True`, `False` or `None`), covering zero and finite thickness, rims, endpoints and bore walls while refusing to claim separation when floating-point error makes contact ambiguous. `clearance_report()` combines certified intervals (never claiming clear from an upper bound or violation from a lower bound) into:

- `clear`: reserved lower bound ≥ 0 and `axis_contact == "separated"`.
- `axis_contact`: full finite beam axis contacts solid material.
- `gaussian_violation`: valid witness penetrates the centred `k·w(s)` contour.
- `alignment_violation`: valid witness penetrates the alignment-expanded envelope (centred Gaussian status retained separately).
- `reserve_exceeded`: alignment clearance is established **and** reserved clearance is violated.
- `reserve_exceeded_alignment_unresolved`: reserved clearance is violated while the alignment interval straddles zero.
- `unresolved`: sign cannot be certified (refinement cap, `roundoff_limit`, `ellipse_unconverged`, coarse tolerance straddling zero, or ambiguous `axis_contact`).

**Optical clipping loss** (power fraction removed from the beam) is intentionally **not** computed by `clearance_report()`; even a `gaussian_violation` only flags a geometric excursion relative to the nominal `k·w(s)` contour. For a single shifted circular stop on an unperturbed Gaussian, use `aperture_loss_ppm()` in [beamtube.py](beamtube.py).

### Direct scattered power

Sample uniform points on both disks with a [scrambled four-dimensional Sobol sequence](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.qmc.Sobol.html). For each segment of length d and unit direction q, let V be one for a clear path and zero for any opaque intersection. For receiver radius R, the transfer estimate is

```math
P_{\rm rec} = \frac{P_{\rm diffuse} R^2}{N}
\sum_{i=1}^{N} V_i
\frac{\max(0,n_s\cdot q_i)\max(0,-n_r\cdot q_i)}{d_i^2}.
```

The Lambertian factor 1/π cancels the π in receiver area. Each segment is transformed to local coordinates, clipped to the axial slab and outer footprint, then tested against the opening interval. A ray can enter a hole and strike its side. Rays that miss the finite outer edge survive. The nearest hit receives the blocked contribution once, even when two shadow regions overlap. The per-baffle metric measures blocked receiver contribution, not total incident load on the baffle.

Analytical tests cover the coaxial point-to-disk fraction R²/(d²+R²), the equivalent disk behind an annular stop, and tilted geometry. Additional tests verify `ellipse_signed_distance()` against an independent 60-digit `Decimal` reference across special cases, high eccentricity and near-boundary points, all 57 elliptical sweep candidates, historical and reselected Case 05 margins, independent contact predicates (including zero/thin plates, bore walls, endpoints, rim ambiguity and extreme-scale PR #4 A4), Euclidean exterior box corners, pre-allocation `max_points` budgets, `1e8` cancellation handling (`roundoff_limit`), rolled/elevated rigid-transform invariance, fixed-geometry power invariance, circle/box regressions, rigid transformations, path reversal, side contacts, nearest-hit accounting, return propagation, JSON import, equal-area shapes and desktop actions. The Windows job runs the launcher and Qt tests offscreen.

## Model boundary

Use this for preliminary geometry and direct diffuse transfer from specified patches. The protected Gaussian legs do not generate or illuminate sources automatically. The solver does not propagate light through lenses, infer fold directions, compute BRDF from a coating, trace secondary reflections or scatter from the baffles, model coherent fields, edge diffraction or detector mode overlap. Manufacturing tolerances, plate-to-plate interference and housing fit need explicit checks. Verify any hardware candidate with independent optical modelling and measurements.
