# Scientific verification and validation

This document separates **observed v0.3.0 behavior** from **proposed acceptance tests**. All numerical cases below are synthetic. Passing them demonstrates agreement with a stated model over tested inputs. Physical validation also requires independent measurements or justified external comparisons with traceable uncertainties.

## Laser to detector

Use the [fixed geometry and reproduction commands](docs/optical-trace.md). Run `python -m unittest -v test_optical_trace` and the full suite. These checks cover geometric power transport. Neither the reference nor the tracer models field diffraction at the stop.

### Launch and propagation

In each transverse dimension draw an independent waist position with standard deviation w₀/2 and slope with standard deviation λ/(2πw₀). For waist station s₀, back-propagate to the launch plane as position minus s₀ times slope. Normalizing the 3D direction preserves its transverse slope. At a normal plane s in free space the marginal 1/e² intensity radius is

    w(s)² = w₀² + (λ (s − s₀) / (π w₀))².

This is a paraxial phase-space model for an ideal TEM₀₀ beam. The source limits the 1/e² divergence to 10 mrad. The tilted-frame test measures twice the sampled standard deviation on each axis at 0, 100, 300 and 800 mm with s₀ = 100 mm, w₀ = 0.2 mm and λ = 1000 nm. Require 0.1% relative agreement. At one Rayleigh range a centered circular bore of radius w₀ transmits 1 − exp(−1) from the general fraction 1 − exp(−2a²/w²). Require absolute error below 0.004.

For the example, unfold the specular reflection across M. D1 becomes a disk centered at X = 200 mm. Rays within radius 10 mm at both X = 0 and X = 200 remain in that cylinder by convexity. At the tilted mirror their radius on the face is at most 10√2 mm, below 15 mm. The stop has minimum Z = 25 − 20/√2 > 10 mm, and reflection preserves Z. Thus the ideal lost power on this specular fold, including any additional stop loss, is bounded above by

    0.990 W × [exp(−200/w(0)²) + exp(−200/w(200)²)] < 3.85 × 10⁻²² W

with radii in mm. This is a union bound under the continuous Gaussian model, far below the sampled resolution. It does not bound loss from diffraction, misalignment or other real optics.

### Independent D2 references

**Point illumination.** The axial 1 W launch deposits 1 mW into the Lambertian lobe. The mirror normal has cosine 1/2 to the center of D2. Integrate the product of emission and reception cosines divided by π times squared separation over D2. The odd transverse term integrates to zero. At squared distance 5000 mm² the result is 0.001 W × 0.5 R²/(5000 + R²). At the halfway stop the open radius of 2 mm projects to R = 4 mm. The unobstructed R is 10 mm. With `--chief --order 18 --replicates 8`, the trace gave **9.81045 ± 0.00795** and **1.59597 ± 0.00288 µW** against **9.803921569** and **1.594896332 µW**.

**Extended beam.** [The independent integral](optical_reference.py) uses no trace or bench imports. In mm let H = (100+y, y, z) be the footprint point, x = 100+y, b = (0.001064/(4π))² the slope variance and V = 1 + bx² the transverse variance. Integrate over 2y² + z² ≤ 225 with density

    exp(−(y²+z²)/(2V)) × (1 − bxy/V) / (2πV).

The extra factor is the conditional mean of 1 − slopeᵧ, the Jacobian for crossing X − Y = 100. Slopes ≥ 1 and upstream stop interception have negligible probability here. The standard deviation of either slope is below 0.000085, and the incoming segment would need Z above 10.85 mm before X = 111 mm. These omissions are specific to this benchmark.

Let c point from mirror center M to D2, L = √5000, s = c·(H−M), a = H−M−sc and q = (L/2−s)/(L−s). The open disk projects onto D2 with center displacement −(1−q)a/q and radius 2/q. Clip it against D2. A path between these finite disks cannot bypass the 20 mm outer radius since both transverse endpoint radii are at most 15 mm. The integrand for any point on D2 is in the emitting hemisphere.

For displacement r from H to the visible disk boundary, the Lambertian fraction is the projected solid angle divided by π. By the vector-area identity on the unit sphere this equals

    n · ∮ (r × dr)/|r|² / (2π).

Orient each visible boundary arc about +c. Integrate the arcs by Gauss–Legendre quadrature and the mirror density by tensor Gauss–Hermite quadrature. With 24 nodes per arc, 24, 96 and 384 Hermite nodes per axis give baffled powers 1.5974082683, 1.5974082465 and 1.5974082464 µW. The unbaffled result is 9.8076100684 µW at those orders. This refinement check provides numerical evidence. A rigorous integration error bound remains open.

### Replicated sampling

Each launch carries P/2^order in one replicate. Four scrambled Sobol coordinates generate the independent Gaussian coordinates and slopes. Use 30-bit cell midpoints to exclude inverse-normal infinities. Two more coordinates sample a uniform projected unit disk for the cosine lobe. Its density cos θ/π cancels the Lambertian direction weighting. The diffuse child's weight is incident power times the diffuse fraction. Each branch ends in exactly one sink. No extra detector connection is scored.

The table reports mean µW ± one standard error of the replicate means, using the sample standard deviation divided by √replicates. Use `python -m optical_trace --order N --replicates K --seed S` on [4981353](https://github.com/firozkhanphy/VanePlan/tree/49813534e552078e547c4b430b7445ebac0269c7). Designs share the same draws. Refinements with the same seed are correlated.

| N | K | S | D2 without stop | D2 with stop |
| ---: | ---: | ---: | ---: | ---: |
| 10 | 8 | 17 | 10.25391 ± 0.48828 | 1.34277 ± 0.41009 |
| 13 | 8 | 17 | 10.04028 ± 0.16107 | 1.44958 ± 0.07802 |
| 16 | 8 | 17 | 9.79614 ± 0.02360 | 1.56403 ± 0.03338 |
| 18 | 8 | 17 | 9.79137 ± 0.01217 | 1.57261 ± 0.01427 |
| 18 | 32 | 17 | 9.79769 ± 0.00580 | 1.60027 ± 0.00729 |
| 17 | 8 | 1234 | 9.84478 ± 0.03253 | 1.57452 ± 0.01505 |

For paired powers A without and B with the stop, estimate reduction by 1 − r with r = mean(B)/mean(A). Estimate its standard error to first order from the standard error of B − rA divided by mean(A). Suppress the ratio if either estimate has no sampled power. Replicate spread cannot rule out missed paths. The trace resolves the stop effect, but cannot distinguish the small point-to-footprint correction at this precision.

The automated sampler checks use eight order-14 replicates and require over 100 hits per target and errors within the larger of five estimated standard errors and 2% of the reference. These are regression gates. Deterministic two-fold, capped cavity, angular cone, inactive face, laser-off, scene reorder, map integration, snapshot replay and linearity tests complement the statistical checks.

## Optical desktop profile regression

The [technical workstation checks](docs/design/IMPLEMENTATION.md) run with `python -m unittest -v test_technical_view`. Exercise the installed `vaneplan-desktop --smoke-test` and `vaneplan-desktop --classic --smoke-test` outside the checkout. The default launcher starts the horizontal bench. Choose **Experiment → Folded mirror** for the three-scene regression below. Compare exclusion with deletion and verify that hiding an included stop keeps its worker scene and results. Check sightline depths and picking against analytical solids, including rolled, translated profiles and both taper directions. Only tests use the analytical query as a rendering oracle.

Install the desktop extra and run `python -m unittest -v test_baffle_editor test_desktop_trace test_profile_absorbers` with `QT_QPA_PLATFORM=offscreen`. Follow the [folded mirror verification](docs/desktop-trace.md#folded-mirror-verification) for dimensions, seeds, sample errors, absorption, scene digests and screenshots. This checks integration with the existing headless reference.

- Inspect the scene actually submitted to the worker. Compare the full result with `optical_trace.trace` on a separately constructed scene at identical settings. The 4 mm Plate and cylinder should agree on detector data despite distinct snapshots. Reversing the cone changes D2 in this fixture.
- Absent, intercepting and moved-clear scenes must have distinct digests. Save, reopen and retrace each one. The moved and absent samples agree on detectors and accounting. Only the intercepting scene produces an absorption family at B. A guide toggle preserves the job. A pose edit clears old data and prevents a late reply from restoring it.
- Include a rotated and translated profile spanning local z = 50 to 54 mm. Preserve its coordinates across import, draft, reversal, undo and save. Invalid station order must leave the open project intact.

## Desktop baffle explorer

Sort the same candidate in both directions, including mixed power units and exact ties. Combine a shape filter and a plot click while sorted, preview a different row, apply it and undo. The original solver index, geometry and unfiltered CSV order must agree throughout.

On the current source branch, install the desktop extra and run `python -m unittest -v test_explorer test_desktop` with `QT_QPA_PLATFORM=offscreen`. Repeat with `QT_SCALE_FACTOR=1.5`. Test the installed `vaneplan-desktop --smoke-test` outside the source directory.

Use the [synthetic example](docs/baffle-explorer.md) to check selection from both plot and table, the linear and logarithmic scales, the separate no-hit band and the matched current marker. A filter must preserve the identity of each visible row and CSV must retain the full sweep. Preview multiple rows, cancel, apply a clear row and undo. Check that the original scene survives preview and undo, no previous scatter paths appear in the preview and an edit invalidates cached candidates. Check a lower-bound-only engine and one supplying explicit violations and unresolved diagnostics. The highlighted frontier describes the observed grid at one sampling setting.

## Background desktop calculations

With the desktop extra installed, set `QT_QPA_PLATFORM=offscreen` and run `python -m unittest -v test_bench_jobs test_explorer test_desktop`. The process tests compare analysis (including display rays), a sweep and an exported report with direct engine calls at the same sample order and seed 17. They exercise replacement of a running job, rapid edits, cancellation, recovery after exceptions or worker exit, close during startup and close during a sweep. A changed scene must immediately clear incompatible overlays. Only its matching result may refill them.

The desktop uses one Qt-managed process per window. NumPy can release the GIL, but Python control loops and entire solver calls have no cooperative cancellation point. A separate process permits stopping the calculation without interrupting a thread sharing GUI state. It costs an interpreter and scientific imports at startup and again after terminating an active calculation. Requests contain scene JSON and sampling/grid settings. Results contain the ordinary summaries, candidate rows or small ray overlays. Sample arrays stay in the worker. Qt applies a complete reply after matching its request number and inputs.

Run `python bench_responsiveness.py` from source for a local observation. It uses the 171-candidate [demonstration](docs/baffle-explorer.md#try-the-demonstration-bench) with seed 17, a 20 ms Qt timer and camera rotation every fifth tick. Timings include input capture, dispatch, solver work, transfer and population of the table, up to return to the event loop. They exclude the next paint. The cancel probe changes scale 0.95 to 0.96, waits 300 ms on the event loop and times the cancel click through worker exit.

One Linux offscreen run with the explorer and the clearance changes on main at `a90efbf` used Python 3.12.14, NumPy 2.3.5, SciPy 1.17.0, PySide6 6.12.1 and one thread each for OpenBLAS and OpenMP.

| Calculation | Wall time | Timer ticks | Longest interval |
| --- | ---: | ---: | ---: |
| Initial analysis, 4,096 samples per pair, cold worker | 1.976 s | 94 | 71.9 ms |
| Sweep, 4,096 per pair | 4.027 s | 176 | 102.3 ms |
| Analysis, 65,536 per pair | 0.263 s | 13 | 22.1 ms |
| Sweep, 65,536 per pair | 7.949 s | 381 | 66.0 ms |

Cancellation reached process exit in 11 ms. These are individual event-loop observations on a synthetic scene. Hardware, operating system, painting costs and workload will affect timing. No speedup or frame-rate guarantee follows from these observations.

## Reproduce the baseline

Use a fresh checkout of [f3abb65a91b88befe9c07cda50f574f3d117b2fb](https://github.com/firozkhanphy/VanePlan/tree/f3abb65a91b88befe9c07cda50f574f3d117b2fb) and an isolated Python environment. Run from the repository root. Choose a new output directory each time. The study writes named files and can overwrite an old run. Use Node.js 18+ for the offline parity check.

```sh
python -m pip install .
python -m unittest -v
python vaneplan.py --demo
python vaneplan.py --csv rays.csv --max-vanes 2
python beamtube.py --demo
python beamtube.py --template > design.json
python beamtube.py --case design.json
python bench_study.py study
python bench.py study/02-start.json --sweep "Aperture 1" --scales 0.95 1 1.05 --compare-openings --order 16 --csv rerun.csv --save editable.json > report.json
```

For the GUI, install `python -m pip install ".[desktop]"`, set `QT_QPA_PLATFORM=offscreen` in the process environment and run `python bench_desktop.py --smoke-test` and the test suite. On Windows also exercise `Start-VanePlan.cmd --smoke-test` and the installed `vaneplan-bench --order 10`. For the figure, install the plot extra and run `benchmark.py` with a disposable working directory so the tracked PNG stays intact.

**Evidence from this assessment.** Source text was retrieved at the pinned commit and checked against the Git blob IDs. Linux, CPython 3.12.16, NumPy 2.3.5, SciPy 1.17.0, Node 24.24.0, OpenBLAS and OMP thread counts set to 1. The analysis commands above ran using available dependencies. A local package installation and Windows launch were not part of this rerun.

- 44 tests discovered, 40 passed, four desktop tests skipped because PySide6 was absent. The Node parity check ran. [CI at this commit](https://github.com/firozkhanphy/VanePlan/actions/runs/52532269899) independently ran all 44 on Windows. The three Linux jobs each skipped the four Qt tests.
- The tube template replay matched the demo. Eight scenes, 171 sweep rows and 21 comparison rows were generated. The CLI sweep CSV matched the study CSV byte for byte and saving 02 round-tripped the scene. The standalone plot script produced an 1800 × 750 PNG outside the source tree. No visual or bytewise baseline comparison of that figure was performed.
- The [independent assessment](AUDIT_ASSESSMENT.md) includes an executable distance check, fixed candidate definitions, migration and grazing counterexamples, and the DXF parser check. Preserve these as reproduction evidence even when expected behavior changes.

## Reference cases and regression gates

Unless explicitly labelled observed, criteria below are **proposed** for the listed fixtures. They are numerical test tolerances, never general hardware specifications. For deterministic comparisons use `abs(error) ≤ atol + rtol × abs(reference)`. Name the unit of atol. Compare signs, status, ordering, units and topology separately. Near zero, use an absolute budget and a three-way decision. A new reference needs an independent derivation, convergence evidence or identified source, plus an explanation of what changed.

### V1 · Weighted interception and tube geometry

| Test | Reference and proposed check |
| --- | --- |
| Weighted paths | `rays.csv` gives residuals 1, 0.3 and 0.1 for 0–2 stops. Best pair indices [1,2], zero-based. Require exact chosen indices and absolute error ≤ 1e−12 on fractions. Repeat after converting `paths.csv` at 20, 60, 100, 140 mm. Use an independent reflection trace for the cylinder. |
| Independent samples | Observed 4,096 design rays, seed 13, three stops at 30, 70, 140 mm gave zero residual. The same layout on 32,768 rays, seed 91, gave 0.0012648719733. Replay to 1e−10 absolute with the same generator. A zero design value cannot establish extinction. |
| Tube visibility | For defaults the bounded lengths for 0–4 vanes are 320, 237.361408911, 154.734873284, 72.159873284 and 0 mm. Four positions are 64, 128, 192, 256 mm. Require the exact grid positions, 2,673 feasible subsets across counts and ≤ 1e−6 mm error. A thin radius-5 stop at z = 160 mm between equal radius-5 ports gives 160 mm nominal shared length with default radius and length. |
| Geometry and tolerances | Independently project each bore face onto both end disks. Test reversal, keep-outs and spacing at their boundaries, eccentric perturbations, and containment by the relaxed visibility geometry. For each fixed tube layout check worst-endpoint beam clearance before resizing. A zero-length shared interval cannot serve as a power test. |
| Gaussian checks | Convert λ to the same units as w₀. `zR = πw₀²/λ`, `w(zR) = √2 w₀` from a waist. For w₀ = 1.15 mm and λ = 1064 nm, zR = 3904.846131929 mm. Centred loss at a = 4w is exp(−32) = 1.26641655e−14 **fraction**. Displaced w = 2, a = 4.2, shift = 0.8 mm gives 829.882810307 ppm. Compare survival function to independent radial quadrature as in [test_beamtube.py](test_beamtube.py), rtol 1e−9. |
| Browser parity | Compare defaults, displaced pivot, empty and fixed layouts, keep-outs and an exact machining tick with neighboring representable inputs in Python and JS. Require identical decisions and grid indices. Current case A6 exhibits a shared shortcoming. Add physical invariants alongside engine parity. |

### V2 · Intersections, continuous clearance and migration

1. Verify `RᵀR = I` and `det R = 1` to 1e−12 for representative poses including poles. Check forward and inverse maps, rigid motion invariance and hit existence under reversal. First-contact fractions need not sum to one through a thick object. Include start-in-material, parallel, zero-thickness, rim, side wall, outer miss, coincident surfaces, tiny holes, translated coordinates and unsupported scales. A4 must give a hit or an explicit unresolved diagnostic within the documented input policy. A silent clear ray fails.
   - *Implemented convention (`first_hit` in `bench.py`):* Outer boundary and bore rim belong to material; open hole interiors do not; both segment endpoints `[0, 1]` are included; starting in material returns `0.0`; tangencies count as hits; definite misses return `inf`. A vectorized binary64 fast path uses exact cardinal `{-1, 0, 1}` axes for `90°`-multiple poses, Citardauq quadratic roots, scale-aware forward error bounds (including full reachable segment displacement for near-parallel slab/ellipse checks), and a single-plane crossing path for zero-thickness plates. Flagged ambiguous rays (including exit-rim ties such as Fixtures 1 and 2, zero-length segments, near-parallel/coplanar directions, and extreme-scale grazing such as A4) are resolved via exact `Fraction` arithmetic (for cardinal poses without outer-ellipse roots, and slab-limited endpoints of circular apertures with cardinal normals) or cached 140-digit `Decimal` arithmetic using normal cross products for roll-invariant circular boundaries (`test_intersections.py`).
2. Use circular, rectangular and eccentric ellipse references. For arbitrary interior and exterior points minimize squared distance to `(a cos θ,b sin θ)` over all relevant extrema, independently of the production routine. Include axes, origin, circle limit, high aspect ratio, roll, corners, endpoint-only minima and finite thickness. Test both major-axis orders. For the 10 × 5 mm cases in A1 require absolute point-distance error ≤ 1e−9 mm for a claimed exact routine.
3. Reproduce the historical grid, then run [the full-leg reference](AUDIT_ASSESSMENT.md#reproduce-the-independent-comparison). Historical counts are 33/17/43 clear for ellipse/circle/box. For the improved distance solver target 51/17/43 on this fixture. Check candidate identities, both legs and all signs. With a claimed 0.002 mm refinement allowance and tight shape distances, the lower result must be no more than 0.002 mm below the reference and must not exceed it beyond the reference budget (1e−7 mm plus declared roundoff). Include the cap case A2. A resource limit that prevents precision must be reported.
4. Keep −35°, scale 1, thickness 2 mm, reserve 0.15 mm, semi-axes 10 and 5 mm fixed. Case 05 gives −0.19547818 mm in v0.3.0 and +0.60077639 mm for the reference return. Preserve the historic clear/review labels in old reports. Only compare power at identical geometry, sources, order and seed. A clearance-only change should leave fixed-geometry power unchanged within reduction roundoff. Rerank separately.
5. For tube import test an empty layout, failed tolerance case A3, pivot on either side and inside the tube, and unsupported constraints. Check that the original file survives, that axis and units are explicit, and that every dropped or unevaluated constraint is reported. Round-trip a disabled item and a translated return. Never upgrade nominal clearance to a tolerance-qualified result.

### Diagnostic contract checks

**Separate branch observation.** [PR 3 at 02ec00a](https://github.com/firozkhanphy/VanePlan/tree/02ec00ae8b55a8ce0022f2f26549ce7438a98ece) was available during this assessment. In a separate snapshot, the source suite discovered 50 tests, passed 46 and skipped four Qt tests. A sweep with the original 171 geometries at order 12 matched all independent reference signs by shape, angle and scale. The maximum absolute margin difference was 0.0019861 mm. At −35° / 1 the reported return interval [0.598791, 0.600776] mm, rounded here, contained the independent value at full precision. The comparison concerns clearance only. These observations are neither release results nor a full review of that PR.

Two additional acceptance cases exposed problems in the proposed diagnostics. Use all unspecified defaults and call `clearance_report(beam, plate)` in that snapshot.

| Fixture in mm | Independent expectation | Observation and proposed requirement |
| --- | --- | --- |
| Solid box at (0,0,0), half sizes (2,2), thickness 2. Beam from (−0.5,5,6) to (+0.5,5,6). | The whole leg is inside the axial slab. Transverse distance to the outer corner is hypot(3,4) = 5. The minimum margin is 5 − E(1) ≈ +2.221739 mm. | The corner flag is present but `upper_bound_mm` is +1.221739 mm, below the true minimum. The reported gap omits about 1 mm of shape error. Clearance itself is positive. Use a valid Euclidean witness or omit the upper bound and total gap when unavailable. |
| Same plate with zero thickness. Beam from (−1,0,0) to (2,0,0). | The axis crosses the centre at segment fraction 1/3, as confirmed by `first_hit`. | `axis_intersects` is false because the best sampled station has a distance of 0.00048828125 mm. Compute a separate segment contact query, or explicitly return an unknown state when only sampled evidence exists. |

Keep a sampled witness, a bound and an exact contact predicate distinct. Test a fallback or cap with and without a decisive sign, including consistency between the report, sweep and UI.

### V2b · Parametric axisymmetric baffles (`baffle_profile.py`)

Observed on `feature/parametric-baffle-profiles` (Linux x86-64, Python 3.12.16, NumPy 2.6.0, SciPy 1.18.1; `test_baffle_profiles.py`, `profile_benchmark.py`).

- **Analytical fixtures:**
  - *Cylindrical equivalence:* `AxisymmetricProfile.cylinder(20, 4, 4)` matches `Plate(..., outline="ellipse", outer=(20, 20), hole=(4, 4), thickness=4)` on 1,024 random segments (`atol = rtol = 1e-12`), beam clearance bounds, and direct transfer power; on the Section 8 rays, `max |t_prof - t_plate| = 0.0` with zero classification mismatches.
  - *Conical bore `[(-2, 2), (2, 4)]`, R = 20 mm:* At constant `ρ = 3 mm`, local `z = +3 → -3` hits `bore_0` at `t = 0.5` with outward normal `(-1, 0, +0.5) / sqrt(1.25)`; reversed `z = -3 → +3` hits `front_face` at `t = 1/6` with outward normal `(0, 0, -1)`.
  - *Euclidean distance:* At local `(z, ρ) = (0, 2)` the exact meridional distance to `bore_0` is `1 / sqrt(1 + 0.5²) = 0.8944271909999159 mm` (observed `0.8944271909999156 mm`, `closest_zr = (-0.4, 2.8)`).
  - *Corners, lands and roll invariance:* Double-bevel junctions report `NORMAL_EDGE` on exact station hits and `is_corner_tie=True` when equidistant to adjacent regions; strict interior starts report `REGION_INTERIOR` / `NORMAL_INTERIOR` at `t = 0.0`. Cardinal-normal bores are invariant under `roll` for intersections and `normal_world` (using `n × p` with exact integer `n`), while smooth `normal_local` is projected into the component's actual `baffle.axes` frame (`normal_local = normal_world @ baffle.axes`).
  - *Desktop guard:* Opening a `vaneplan.bench/2` scene containing one or more `ProfileBaffle` objects in `bench_desktop.py` is rejected with an explanatory warning, preserving the currently loaded scene, file path, unsaved state, undo history and results (`test_desktop.py`).
- **Fixed-sample direct-transfer benchmark (`order=12`, `seed=17`, `Source("S", (-10, 6, 0), radius=2, power_mw=1)`, `Disk("R", (10, -2, 0), az=180, radius=2)`, baffle at origin, `+X` normal, `R_outer = 20 mm`, `z ∈ [-2, 2]` mm; bare = `7.35684584601 µW`):**

| Profile | Transmitted | Ref (NumPy 2.3.5 / SciPy 1.17.0) | Power (µW) | Ref (µW) | Exact fallbacks | Median (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Straight cylinder `[(-2, 2), (2, 2)]` | 469 | 469 | 0.86297055998 | 0.86297055998 | 0/4096 | 5.94 |
| Expanding cone `[(-2, 2), (2, 4)]` | 469 | 469 | 0.86297055998 | 0.86297055998 | 0/4096 | 5.70 |
| Contracting cone `[(-2, 4), (2, 2)]` | 3240 | 3240 | 5.78521284300 | 5.785212843 | 0/4096 | 5.94 |
| Double bevel `[(-2, 4), (-0.25, 2), (0.25, 2), (2, 4)]` | 1549 | 1549 | 2.78989026868 | 2.789890269 | 0/4096 | 10.55 |

These are fixed-sample numerical reference values for cross-validation, not continuous integrals or experimentally validated optical power.

### V3 · Direct radiometry

Use two facing disks, source power 1 mW, source centre (0,0,0), receiver (20,0,0) mm, normals +X and −X, no plates. For a directional Lambertian point the fraction is `R²/(d²+R²)`. For a circular source of radius r and receiver radius R the [coaxial disk factor](https://www.thermalradiation.net/sectionc/C-41.html) in a cancellation-resistant form is

```math
F=\frac{2R^2}{D+\sqrt{D^2-4r^2R^2}},\qquad D=d^2+r^2+R^2.
```

The point limit agrees. Unequal disks should satisfy `A₁F₁₂ = A₂F₂₁`. With an ideal thin concentric stop at the halfway plane, a point sees effective radius `min(R,2a)` if the stop covers the receiver projection.

| Fixture, R = 4 mm | Reference fraction | Observed order 16 mean ± SE, seeds 0–15 |
| --- | ---: | ---: |
| r = 3 mm | 0.0376771202082 | 0.0376771352373 ± 1.27e−8 |
| Point, source azimuth +30° | 0.0333086693763 | 0.0333086689931 ± 3.96e−10 |
| r = 3 mm, receiver azimuth 150° | 0.0332219177165 | 0.0332219292906 ± 8.24e−9 |

For the tilted point, multiply the on-axis point result by cos(30°) since the full disk lies in the emitting hemisphere and odd transverse terms cancel. The last row uses an independent tensor quadrature. On each disk integrate normalized radius ρ with Gauss–Legendre on [0,1] weighted by 2ρ, and average equally spaced azimuths. For unit-disk coordinates (u,v) and (p,q), use source (0,3u,3v), receiver (20−2p,−4cp,4q), c = √3/2. For receiver minus source (x,y,z), average `16 x (cx−y/2)/(x²+y²+z²)²`. Increasing radial nodes from 8 to 16 with four times as many azimuths changed the result by less than 1e−14. This checks convergence without providing a rigorous error bound.

For these smooth fixtures require absolute fraction error ≤ 2e−7 for the specified 16-scramble mean, report SE and compare coarser estimates. Check back-facing zero, disabled objects, duplicate shadowing and `bare = remaining + sum(blocked)` per pair to 1e−12 relative to nonzero bare power plus 1e−15 mW absolute. Check zero-reference ratios separately. Independent probes must not be summed as an energy budget.

For the released `bench_study.py`, order 18 and seeds 17, 21, 59, 86 gave mean bare 475.36746 nW and remaining 145.43636, 106.61782, 44.21909, 17.58046, 8.62448, 3.04816 and 0.79607 nW for 01–07. Compare against these rounded figures within 0.00001 nW only for replay of the same generator, fixtures and algorithm. Sampling accuracy is a separate question.

## V4 · Uncertainty and study decisions

For a new study, declare the observable, acceptable absolute and relative errors, minimum useful signal, comparison set and stop rule **before** running it. State the cost of a false-clear decision. Log code and asset digests, operating system, CPU/GPU, library versions, thread counts, input units, model flags, tolerances, backend, sample generator and seed schedule. Preserve raw replicate results, including zeros and failures.

1. For randomized quasi-Monte Carlo use complete independently scrambled [Sobol nets](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.qmc.Sobol.html) of 2^m samples. Start with at least eight independent replicates for a reported estimate and three increasing orders when assessing convergence. The four-seed release table remains historical evidence. Nested orders of one scramble are dependent.
2. Within each replicate compute the actual statistic of interest, including the sum over source pairs. Reuse points to compare alternatives and compute **paired differences**. For M independent replicate values y, report the mean and `SE = sqrt(sum((y−mean)²)/(M(M−1)))`. For a ratio of means retain paired numerator and denominator values and account for covariance. Report undefined or unstable denominators. Do not treat individual Sobol points or shared-source estimates as independent trials.
3. Give any interval's method, assumptions and nominal coverage. A Student interval on replicate means is approximate and can be unreliable for sparse or skewed leakage. Zero detected paths or zero empirical variance do not establish an upper limit. Record positive-weight counts, contribution concentration and support. Refine or use a separately validated targeted estimator. Do not use an independent-binomial limit on a scrambled net.
4. For a precision claim require the uncertainty interval half-width and estimated refinement change each within their preallocated budgets. Validate the rule on known cases over repeated independent experiments. If budget, coverage or convergence fails, flag unresolved. Compare finalists on fresh seeds excluded from ranking. When claiming a winner among many alternatives account for selection or simultaneous comparisons. Otherwise report indistinguishable candidates.
5. Budget separately for geometry, floating-point error, sampling, solver truncation, material calibration, alignment and model inadequacy. Record correlations and shared perturbations. Use conservative accumulation for bounded errors unless a tighter combination is justified. Never combine unknown systematic errors in quadrature by default.

## Integration checks

Observed on development source, 2 January 2027. These checks supplement the historical release results above.

- **Tube import and saving, `48d2f4b`.** Run `python -m unittest -v test_m0_reliability`. With `bench.from_tube({"design": {}, "layout": [[160, 6.8]]})`, the nominal bench margin is +0.0569160 mm. At the limiting tube endpoint z = 160.7 mm, use `w = 2.2 hypot(1, (z−80) 0.001064 / (π 2.2²))` in mm. Subtract `0.05 + 0.10 + 0.25 + z tan(0.0006) + w sqrt(−ln(1e−7)/2) + 0.15` from the bore radius in mm. The original reserve margin is −0.0919813 mm. Expect `tube_reserve_failed` despite nominal clearance. A 7 mm radius gives +0.1080187 mm and clears. Both were reproduced after save and reload. A forced `os.replace` failure preserved the old scene and left no temporary file in the test directory.
- **Baffle regions, `48d2f4b`.** Run `python -m unittest -v test_baffle_illumination`. Additional check with spatial maps enabled and a cylinder of outer radius 10, bore radius 2 and thickness 4 mm at the origin. Launch along local +Z from z = −10 mm at (u,v) = (3,0), (0,3), (−3,0), (0,−3) mm. Use exact signed axis permutations for the launch. At each combination of azimuth and roll in {0°,90°,180°,270°} and elevation in {0°,90°,−90°}, the default front face map placed the hits in radial bin 1 and azimuth bins 0, 3, 6, 9 respectively. All 192 checks agreed.
- **Direct Lambertian estimate, `09fdaf9`.** Run `python -m unittest -v test_detector_nee`. For `optical_trace.example.experiment(stop=False)` and `stop=True` use `estimate_direct_scatter` with `Settings(order=15, replicates=8, seed=17)` and default estimator settings. Whole D2 powers were 9.80752 ± 0.00013 and 1.59563 ± 0.00569 µW (one replicate-based standard error), consistent with the [independent extended-beam integrals](#independent-d2-references). These results use the zero-thickness stop. A 4 mm thick `AxisymmetricProfile.cylinder(20, 2, 4)` at the same pose instead gave 1.42433 ± 0.00344 µW. That final value is a simulation result, outside the thin-stop reference. All three returned `counts_as_physical_ledger=False`.

**Spatial control with existing radiometry.** On `09fdaf9`, repeat the direct estimate above with `Settings(order=12, replicates=8, launch="chief", seed=17)`. Change only `D2.radius_mm` in each pair of folded scenes. In this geometry the smaller disk intercepts the same direct paths as a concentric selection on the larger disk. There are no intervening elements downstream whose contributions change when D2 shrinks. This control does not implement an arbitrary mask.

| D2 radius (mm) | No stop (µW) | Thin stop (µW) |
| --- | ---: | ---: |
| 3 | 0.8983830 ± 0.0000001 | 0.8983830 ± 0.0000001 |
| 5 | 2.4875627 ± 0.0000007 | 1.59495 ± 0.00010 |
| 10 | 9.803926 ± 0.000005 | 1.59462 ± 0.00040 |

Values show the mean and one standard error across scrambles. The two 3 mm estimates coincide because every point in that disk is visible through the opening from the axial hit. A distributed footprint can give a different result.

## Spatial overlap acceptance

**Proposed tests for the next implementation.** Apply the [objective definition](ARCHITECTURE.md#spatial-overlap-power) and V4. These are expected values, separate from the runs above.

1. **Analytic mask.** For uniform scattered irradiance of 1 W/m² on a 10 mm radius disk, a concentric 5 mm radius region collects 25π µW of 100π µW total. For a discrete hit set, test an offset region with hits inside, on and outside its rim, including two hits in one display pixel. Changing the bin count, camera or path display limit must preserve the result within reduction roundoff.
2. **Point launch with a real stop.** Use the [chief-ray D2 geometry](#independent-d2-references). For a centered region of radius r ≤ 10 mm expect `500 r²/(5000+r²)` µW without the stop. With the zero-thickness stop replace r by min(r, 4 mm). At r = 3 mm both give 0.898383 µW even though the full detector drops from 9.803922 to 1.594896 µW. At r = 5 mm require a reduction. The extended beam needs a separate reference.
3. **Ranking.** Give candidate A 10 µW total scatter with 1 µW inside, and B 4 µW total with 3 µW inside. With both feasible and exact weights choose A. Reject A if it blocks the required science path. Keep unscattered watts out of the score. For every replicate require inside + outside = total scatter within reduction roundoff. Flag a truncated footprint or changed reference.
4. **Comparison.** Trace absent, intercepting and moved-clear designs with identical settings. Retain per-replicate powers, hit support, paired differences and reference throughput through save and replay. Zero sampled contributions alone cannot establish a winner. Test direct estimates only on matched paths. Include a post-scatter reflection fixture that prevents treating direct-only power as total scatter.

**Observed on `feature/spatial-overlap-power` (base `90ea9b9`, 2 January 2027).** Linux x86-64, Python 3.12.16, NumPy 2.6.0, SciPy 1.18.1; `python -m unittest -v test_spatial_overlap` ([API and schema guide](docs/spatial-overlap.md)). Physical `D2.radius_mm = 10 mm` remained fixed. With `Settings(order=12, replicates=8, seed=17)`:

| Launch | Mask `r` (mm) | No stop (µW, hits) | Thin stop (µW, hits) | Paired decrease (µW) | Analytic chief ref (no / stop, µW) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `chief` | 3 | 0.854492 ± 0.079914 (28) | 0.854492 ± 0.079914 (28) | 0.000000 ± 0.000000 | 0.898383 / 0.898383 |
| `chief` | 5 | 2.563477 ± 0.216408 (84) | 1.647949 ± 0.110636 (54) | 0.915527 ± 0.158154 | 2.487562 / 1.594896 |
| `chief` | 10 | 9.704590 ± 0.119871 (318) | 1.647949 ± 0.110636 (54) | 8.056641 ± 0.172633 | 9.803922 / 1.594896 |
| `gaussian` | 3 | 0.701904 ± 0.085543 (23) | 0.671387 ± 0.076512 (22) | 0.030518 ± 0.030518 | N/A (extended beam) |
| `gaussian` | 5 | 2.563477 ± 0.138415 (84) | 1.281738 ± 0.151274 (42) | 1.281738 ± 0.171085 | N/A (extended beam) |
| `gaussian` | 10 | 10.131836 ± 0.145902 (332) | 1.373291 ± 0.137933 (45) | 8.758545 ± 0.218549 | N/A (extended beam) |

In every case `D1` unscattered loss was `0 W` and `inside + outside == total_scattered` per replicate. At `r = 3 mm` and `5 mm` forward Monte Carlo hit counts fell below 100 and triggered `weak_baseline_overlap`; `r = 10 mm` (318/332 hits) did not. In the coaxial ranking-reversal fixture (`order=12, replicates=4, chief`, mask `r = 3 mm`), central disk A gave `10.9863 mW` inside / `428.4058 mW` total while annular stop B gave `82.5806 mW` inside / `112.1826 mW` total. Automated tests also cover rim inclusion, rotated/offset frames, same-pixel splitting (`pixels=1`), pixel/example invariance, all five clipping states, post-scatter specular inclusion (`L -> diffuse -> specular -> D`), science-beam blocking, absent vs. moved-clear zero difference, truncation/single-replicate/zero-hit flags, strict comparison rejection, and JSON save/replay.

Near-tangency clipping stability (`R_det = 10 mm`, center `(u, 0)` mm; Sterbenz-safe gaps, chord sagittae, and `theta < 0.4 rad` series in `_disk_clipping()`):

| Fixture | Old coverage (`737fa46`) | Corrected coverage | Ref coverage (70-digit chord) | Abs error vs ref |
| --- | ---: | ---: | ---: | ---: |
| `r = 0.001, u = 10.000999` | `-7.427758e-4` | `1.897653894716948e-5` | `1.89765389472e-5` | `3.05e-17` |
| `r = 0.01, u = 10.0099999` | `-4.416203e-6` | `1.897082292387855e-8` | `1.89708229239e-8` | `2.15e-20` |
| `r = 0.0001, u = 10.0000999999` | `2.416288` | `6.002099591617129e-10` | `6.00209959162e-10` | `2.87e-22` |

### Desktop spatial overlap

Run `python -m unittest -v test_desktop_overlap test_spatial_overlap` with the desktop extra and `QT_QPA_PLATFORM=offscreen`. The [workstation recipe](docs/desktop-trace.md#compare-a-physical-footprint) uses the real worker and compares complete reports to separately invoked forward traces with `baffle_diagnostics=True`. Worker parity checks integration. The [point-source integral](#independent-d2-references) supplies an independent physical reference for the thin aperture only.

All cases below use eight scrambles, seed 17, one example per family and D1 science. Values are inside scatter ± one scramble-based SE in µW, with hit counts. Decreases use paired baseline minus current samples. D1 unscattered ratios were 1.0.

| Scene and launch | Order | Mask radius | Baseline | Current | Decrease |
| --- | ---: | ---: | ---: | ---: | ---: |
| Horizontal Gaussian, S1 excluded → included | 15 | 3 mm | 0.122070 ± 0.014127 (32) | 0.057220 ± 0.013448 (15) | 0.064850 ± 0.013448 |
| Folded point, absent → thin R2 opening | 12 | 3 mm | 0.854492 ± 0.079914 (28) | 0.854492 ± 0.079914 (28) | 0, SE unavailable |
| Folded point, absent → thin R2 opening | 12 | 5 mm | 2.563477 ± 0.216408 (84) | 1.647949 ± 0.110636 (54) | 0.915527 ± 0.158154 |
| Folded Gaussian, absent → R2 bore, 4 mm thick | 15 | 5 mm | 2.452850 ± 0.012815 (643) | 1.354218 ± 0.043899 (355) | 1.098633 ± 0.047907 |

D2 stayed R11 horizontally and R10 in both folded tests. The first three comparisons flag weak baseline support. The thin-stop point controls agree within one observed SE with 0.898383 µW at R3 and 2.487562 → 1.594896 µW at R5. Moving the Gaussian cylinder from X = 75 to 175 mm restored every absent-case overlap replicate. Equal samples give no physical guarantee.

## V5 · Future physics and CAD gates

These are proposed acceptance problems. The v0.3.0 bench cannot execute them.

| Stage | Independent reference and exit criterion |
| --- | --- |
| CAD and mechanics | Import the same dimensioned annulus and beveled frustum as analytic, STEP and mesh fixtures, including rotated repeated instances and a unit conversion. Verify dimensions, topology, placement, face assignments, normals and material mapping after save/reload. Repeat at three decreasing tessellation errors. Require stable hit classification outside the uncertainty band and clearance error within the stated geometry budget. Missing units, unresolved face mapping or an open volume must give diagnostics. |
| Optical train | Plane reflection obeys equal angles and preserves power for an ideal mirror. Test a known fold, normal and oblique refraction, total internal reflection, a plane slab with OPL nL and reduced translation L/n, analytic Gaussian waist and resonator limits. For well-conditioned unit tests target direction error ≤ 1e−10 rad and relative path error ≤ 1e−11, with absolute near-zero budgets specified. |
| Scattering | Integrate a Lambertian lobe ρ/π to ρ. Test specular limits, passivity, applicable reciprocity and measured-table interpolation. On a closed synthetic ledger balance emitted, detected, escaped, absorbed and unresolved power. Deterministic lossless fixtures should balance to 1e−10 relative. For stochastic splitting report uncertainty, bias and truncation separately. Probe an analytically solvable multibounce series and weak paths with both direct and importance sampling. |
| Fields | Check unit-mode self-overlap, orthogonal modes, identical fields in and out of phase and a centred circular stop. Equal Gaussian modes with common planar phase and lateral displacement d have power overlap `exp(−d²/w²)`. Double sampling and enlarge the window independently. Compare complex overlap, integrated power and phase away from zeros. Require ≤ 1e−6 absolute normalized overlap error for smooth reference fixtures and report unresolved aliasing or clipping. |
| Noise | Reproduce the moving-return fixture below, test two correlated movers, compare nonlinear time-domain and small-signal predictions, and state calibration, spectrum convention and valid frequency range before quoting displacement or strain. |

### First coherent benchmark

The [standalone calculation](docs/coherent-return.md) accepts supplied overlaps. End-to-end field and noise tests are deferred to M4 and do not gate spatial power comparisons.

Use one normalized readout mode with 1 W local oscillator, a matched parasitic return of amplitude ratio ε = 1e−6, λ₀ = 1064 nm in vacuum, static phase φ₀ and normal-incidence reflector displacement x increasing the round trip. With forward phase positive, the synthetic direct-detection test is

```math
\Delta\phi=4\pi x/\lambda_0,\qquad
P/P_0=1+\epsilon^2+2\epsilon\cos(\phi_0+\Delta\phi).
```

At quadrature φ₀ = π/2 and x = 1 pm, Δφ ≈ 1.18104987e−5 rad and the linear fractional power change is −2.36209974e−11. Compare the difference to the analytic sine form to avoid subtracting two nearly equal totals. Target relative error ≤ 1e−5 on this nonzero response. At φ₀ = 0 the linear term vanishes. Check the quadratic response and a full fringe for x = λ₀/2. Test phase invariance under a large common path offset.

For a linearized readout y with transfer vector H and one-sided displacement cross-spectrum S, `Syy = H S H†`. Divide its square root by the magnitude of the calibrated readout-per-metre transfer to report m/√Hz, excluding singular frequencies. Strain needs the appropriate strain response. Large motion produces nonlinear frequency mixing and requires a separate time-domain check. See [Scattered Light Control in Advanced LIGO](https://dcc.ligo.org/LIGO-P1000002/public) and [Reducing Scattered Light in LIGO's Third Observing Run](https://arxiv.org/abs/2007.14876) for physical context. The toy readout has no detector calibration.

## V6 · Delivery and performance

- Keep the current Python, Node and Windows checks. Add headless Linux Qt coverage, installed wheel and CLI tests, legacy migration and atomic-write failure tests. Verify end-view area and picking, cancellation, stale-result rejection, undo and unsaved changes. Introduce type, lint and coverage checks incrementally with reviewed exceptions. Test an offline Windows install, launch, save/reopen, uninstall and upgrades on a clean machine before promising offline deployment.
- Benchmark identical workloads with pinned inputs and numerical policies. Include the 171-row sweep, a nearly flat clearance case, the two-source fold, sparse and dense shadows, and later a large multi-instance CAD scene. Record warm-up, cold start, at least ten warm repetitions, median, spread, peak memory, thread counts and raw samples. Break out setup, building acceleration data, copies and reporting. Compare reference and candidate outputs first. Reject a speed claim if it depends on reduced accuracy or excludes a material cost.
- For viewport trials record hardware, driver, DPI, backend and fixed camera track. Compare frame-time distributions over at least 1,000 frames, input latency, peak memory, startup, package size and selected IDs. Verify pick positions against known world points at multiple scales and offsets. Set numerical and usability thresholds with the target workstation before selection. No performance target has yet been demonstrated.
