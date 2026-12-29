# Independent assessment of the Antigravity audit

**Reviewed 2026-12-29** against [v0.3.0 at f3abb65a91b88befe9c07cda50f574f3d117b2fb](https://github.com/firozkhanphy/VanePlan/tree/f3abb65a91b88befe9c07cda50f574f3d117b2fb). This is a historical assessment of the read-only report. Resolutions below are recommendations. No solver or study has been changed here.

**Decision.** Accept the main finding about lost feasible designs. Keep the one-sided interpretation of a clearance bound. Correcting the ellipse distance is a high-priority improvement to design selection. A separate, demonstrated false miss in segment intersection deserves its own numerical task. Preserve the earlier solvers as independent references while building shared contracts. The report's version schedule, tool choices, projected speedups and permanent division of work are unapproved.

**Evidence.** “Run” means executed against the pinned source or an explicitly described independent calculation. “Inspection” means traced through code or history. “Open” identifies effects still needing a target system, measurements or a proof. All examples here are synthetic. Commands, dependencies and future gates are in [VALIDATION.md](VALIDATION.md).

## Geometry and clearance

### A1. Ellipse penalty and Case 05 — run, confirmed with a narrower interpretation

[`bench._side` and `clearance`](https://github.com/firozkhanphy/VanePlan/blob/f3abb65a91b88befe9c07cda50f574f3d117b2fb/bench.py#L386-L438) intentionally underestimate usable distance. Inside an aperture, the relevant quantity is **minus** `_side`. The quadratic bound encloses a disk guaranteed to fit. The signed value inside is less negative than exact signed distance. Calling it a signed lower bound everywhere is misleading. Outside the box, maximum coordinate excess also underestimates Euclidean distance near corners.

For the 10 × 5 mm semi-axes, measured interior distances at (8,0) and (5,0) were 1.605551 and 3.256939 mm versus 2 and 4.082483 mm. The (20,2) ellipse at (18,0) gave 0.710169 versus 0.852803 mm. The difference is real even in exact arithmetic.

`python bench_study.py study` reproduced 93/171 passing the released check and the published receiver powers. For the same finite plates, beam legs, reserve and swept spheres, the reference below evaluates the actual distance to the material at each station. Values in mm, evaluated over both legs, with the return limiting these rows.

| Fixed geometry, azimuth / scale | Released default | Released formula, precision 1e−8 mm | Euclidean reference |
| --- | ---: | ---: | ---: |
| 01 · 0° / 1 | +0.500760 | +0.502746 | +1.114860 |
| 02 · +20° / 1 | +0.250088 | +0.252074 | +0.961108 |
| 03 · −25° / 1 | +0.139226 | +0.141212 | +0.884710 |
| 04 · −35° / 1.05 | +0.068557 | +0.070543 | +0.897254 |
| **05 · −35° / 1** | **−0.195478** | **−0.193492** | **+0.600776** |
| −40° / 1 | −0.442835 | −0.440849 | +0.320487 |
| −45° / 1.05 | −0.504994 | −0.503008 | +0.146645 |

The middle column is a tighter run of the existing bound. Antigravity's local grid approximates this quantity. The approximately 0.001986 mm difference from the default is consistent with subdivision. The much larger Case 05 gap of about 0.79427 mm remains after refining. The independent outbound value is +0.749871 mm. A second check minimizing over world X, ellipse angle and slab coordinate found the return minimum near X = 122.803431 mm, on the +1 mm face.

| Opening | Released clear / 57 | Reference positive / 57 | Additional positive rows |
| --- | ---: | ---: | --- |
| Ellipse | 33 | 51 | At 0.95, ±20°, ±25°, ±30°, ±35°. At 1, ±30°, ±35°, ±40°. At 1.05, ±40°, ±45°. |
| Circle | 17 | 17 | None |
| Box | 43 | 43 | None |
| **All** | **93 / 171** | **111 / 171** | **18, all ellipses** |

No released clear result in this grid became negative. The closest reference to zero is about −0.002292 mm for the −15° circle at scale 1. The reference does not prove a global safety property for arbitrary scenes.

**Significance.** The GUI labels a negative bound “Review” and disallows applying that row. The [worked guide](https://github.com/firozkhanphy/VanePlan/blob/f3abb65a91b88befe9c07cda50f574f3d117b2fb/BENCH.md) also labels 05 for review, but its discussion of an unsafe opening overstates what follows. A lower bound below zero fails to certify clearance. It cannot prove overlap. Even an exact negative swept-sphere margin need not imply transverse clipping. Neither sign predicts diffraction, mechanical tolerances or readout noise.

**What changes in the study.** Retaining the released order-16, seed-17 power estimates and re-ranking the positive reference set selects −40° for the unit-scale ellipse and −45° / 1.05 for the best ellipse across scales. The latter also has the smallest sampled power overall (0.2025 nW). At scale 1 the box still wins. The effect on feasibility is specific to the shapes and beam positions. Changing distance alone does not change ray power at fixed geometry.

| Ellipse | Order 18 mean, seeds 17, 21, 59, 86 | Order 18 mean ± replicate SE, fresh seeds 100–107 |
| --- | ---: | ---: |
| −35° / 1 | 8.62448 nW | 8.62154 ± 0.00568 nW |
| −40° / 1 | 1.45369 nW | 1.44012 ± 0.00879 nW |
| −45° / 1.05 | 0.20840 nW | 0.20365 ± 0.00232 nW |

These are direct-transfer estimates for three fixed candidates. The fresh runs do not establish a simultaneous confidence level for all 171 choices. In [`bench_study.study`](bench_study.py), 03, 04, 06 and 07 depend on ranking and 05 inherits 04's angle. A rerun could silently turn 05 into −45° / 1. **Keep the historical −35° / 1 fixture by parameters**, then report newly selected optima separately.

### Reproduce the independent comparison

Run the following Python block from the root after producing a fresh `study/sweep.csv` at the pinned revision. The calculation reads dimensions and old decisions from the grid. It calls no VanePlan distance, envelope or intersection function. World X spans the whole 260 mm leg. Local V is zero throughout this particular experiment. For a point inside the ellipse, minimize `(t−u)² + b²(1−t²/a²)` on [0,a] with u the absolute local horizontal coordinate. For a circle or rectangle use the corresponding analytic edge distance. Beyond the bore, material continues to the 31 mm outer half-width. Axial distance beyond the slab combines in quadrature.

Distance to the closed material set is 1-Lipschitz. Adding the maximum radius slope gives L below. A midpoint sample is an upper bound on the minimum for this exact distance calculation. Discard an interval only if its lower bound exceeds the best sample. At termination the discretization gap is below 1e−7 mm in real arithmetic. The small comparison guard is empirical. This is a double-precision cross-check, without formal roundoff certification.

```python
import csv
from math import cos, sin, radians, pi, sqrt, log, tan
import numpy as np

def margin(row, y):
    alpha = radians(float(row["degrees"]))
    a, b = float(row["half_u_mm"]), float(row["half_v_mm"])
    k, zr = sqrt(-log(1e-6)/2), pi*1.15**2/0.001064
    walk = tan(0.00045)
    L = 1 + walk + k*1.15/zr
    x, h = np.array([130.0]), 130.0
    while True:
        u = abs(-(x-118)*sin(alpha) + y*cos(alpha))
        n = (x-118)*cos(alpha) + y*sin(alpha)
        along = x if y < 0 else 284 + (260-x)
        radius = 0.35 + along*walk + k*1.15*np.hypot(1, (along-95)/zr)
        if row["shape"] == "ellipse":
            t = np.minimum(a, u/(1-(b/a)**2))
            edge = np.hypot(t-u, b*np.sqrt(np.maximum(0, 1-(t/a)**2)))
        elif row["shape"] == "circle":
            edge = a-u
        else:
            edge = np.minimum(a-u, b)
        gap = np.where(u < a, edge, np.maximum(0, u-31))
        f = np.hypot(gap, np.maximum(0, abs(n)-1)) - radius
        best = f.min()
        if L*h < 1e-7:
            return float(best)
        x = x[f <= best + L*h + 1e-11]
        h /= 2
        x = np.concatenate((x-h, x+h))

with open("study/sweep.csv", newline="") as src:
    rows = list(csv.DictReader(src))
assert len(rows) == 171
for r in rows:
    r["ref"] = min(margin(r, y) for y in (-3, 3))
    assert abs(r["ref"]) > 1e-7
    assert float(r["margin_mm"]) <= r["ref"] + 1e-10
for kind in ("ellipse", "circle", "box"):
    group = [r for r in rows if r["shape"] == kind]
    print(kind, len(group), sum(r["clear"] == "True" for r in group),
          sum(r["ref"] > 0 for r in group))
    print([(int(r["degrees"]), float(r["scale"])) for r in group
           if (r["clear"] == "True") != (r["ref"] > 0)])
    winner = min((r for r in group if r["ref"] > 0),
                 key=lambda r: (float(r["remaining_mw"]), -r["ref"]))
    print("best by sampled power", winner["degrees"], winner["scale"])
case05 = next(r for r in rows if r["shape"] == "ellipse"
              and float(r["degrees"]) == -35 and float(r["scale"]) == 1)
print("05 outbound, return (mm)", margin(case05, -3), margin(case05, 3))
```

**Resolution.** Use a safeguarded point-to-ellipse method with explicit centre, axis, circle, near-boundary and eccentric cases. Unconstrained Newton iteration can choose the wrong stationary point. See [Eberly's derivation](https://www.geometrictools.com/Documentation/DistancePointEllipseEllipsoid.pdf). The elliptical branch of the formula above assumes V = 0 and a > b. It cannot handle a general rolled plate. Preserve lower bounds through all remaining approximations, including the exterior outline. Publish a bracket or an explicit inconclusive state.

### A2. Subdivision cap — run, confirmed precision limitation

Use a solid plate at the origin with default normal, outer half sizes (600,10) mm and thickness 2 mm. Run a beam from (27.44,−512,0) to (27.44,512,0) mm, waist 10 mm, waist station 512 mm, other defaults. Exact separation is constant at 26.44 mm before subtracting the envelope. Its maximum occurs at either endpoint, giving **+0.007351636 mm** margin. `clearance` returns **−0.008274752 mm** at both 0.002 and 0.000001 mm requested precision. The almost-flat problem reaches 32,768 intervals with half-width 0.015625 mm. The code also has a 45-iteration cap.

The Lipschitz argument applies to true distance. A midpoint lower estimate is sufficient for a lower floor. The running minimum of loose estimates need not be an attainable upper bound. Retaining the cutoff when discarding intervals is essential. The observed failure loses tightness. There is no demonstrated false clearance here. Expose termination reason, unresolved gap and bound type. Distinguish subdivision tolerance from shape error and floating-point uncertainty. Test conservative comparisons near tangency. The audit's roundoff concern is plausible, with no supplied counterexample for the pruning comparison itself.

## Other scientific and numerical findings

### A3. Geometry transfer and beam model — run and inspection

- **Fragmentation confirmed, isolation overstated.** [PR 1](https://github.com/firozkhanphy/VanePlan/pull/1) retained the weighted-path solver. [PR 2](https://github.com/firozkhanphy/VanePlan/pull/2) explicitly retained both earlier tools. Tube bores can feed the ray API and `bench.from_tube` validates via `beamtube.run_case`. There is no common scene, tolerance or geometry contract. The two tube implementations have a parity test. Preserve these independent checks while unifying inputs and results.
- **Lossy import confirmed.** The GUI's `Window.open` warns and avoids saving back to the original path. [BENCH.md](BENCH.md) documents the projection. The CLI/API do not surface a loss report. Nominal positions, radii, thickness and beam parameters survive. Wall, visibility ports, radial and axial tolerances, decentre, web, keep-outs, spacing, end gaps, search settings and the original pivot are absent as live constraints. For `{"design": {}, "layout": [[160, 6.8]]}` the tube reports +0.058019 mm **before** a required 0.15 mm reserve, hence failure. The imported bench reports +0.056916 mm **after** reserve without manufacturing errors. A positive nominal result can hide a failed check. Retain the source and its results, return structured losses, and require explicit requalification.
- **Pivot inflation confirmed.** Only change `pivot_z=160` and `pointing_mrad=1`. For z ≥ 0 the walk changes from `0.25 + abs(z−160) tan(0.001)` to `0.25 + (160+z) tan(0.001)` mm. At z = 0, 160, 320 the pairs are 0.410/0.410, 0.250/0.570 and 0.410/0.730 mm. The triangle inequality explains the conservative walk. It does not compensate for omitted tolerances.
- **Model boundary.** Pointing is a radial allowance around a prescribed straight leg. `sec(0.1)−1 = 0.0050209184` is the relative travel change for an actual 100 mrad oblique ray spanning a fixed axial interval. It is not a universal radius error. Transverse projection, waist reference and pivot also matter. The current model assumes ideal vacuum propagation with M² = 1, swept spherical endcaps and a free-space translated return. An extra distance advances both divergence and walk. There is no refractive component to which a glass correction can simply be applied. Separate geometric length, phase optical path and paraxial propagation in future components.
- **No general optomechanics or field transport.** Inspection confirms no collision or tolerance engine for assemblies. Offset, pointing and reserve do exist. Tilted straight slabs cannot model a slanted bore or beveled edge. Bench surfaces only occlude prescribed source-to-probe paths. `illuminate` integrates radiometric weights in addition to binary visibility. The earlier cylinder includes specular bounce geometry. The missing general optics, BSDF, induced scatter, polarization, diffraction, mode and noise models are product gaps explicitly outside the released bench's scope.

### A4. Intersection conditioning — run, real failure with a different example

The audit's original normalized `x=(1e11,1)` and `d=(−2e11,1e−8)` give `disc/a ≈ −1e−8`. This segment moves slightly **outside** the tangent. The large raw discriminant change is expected from the geometry. The cross-product form avoids a different cancellation in `b²−ac`. Its own cross product can still cancel when both terms are large.

A reproducible **false miss** in [`first_hit`](bench.py) uses the following input in mm.

```python
from bench import Plate, first_hit

p = Plate("p", (0, 0, 0), outline="ellipse", opening="solid",
          outer=(0.0001, 0.0001))
a = (0, 10000000., -9999999.999858579)
b = (0, -10000000., 10000000.000141421)
print(first_hit(p, a, b), first_hit(p, b, a))  # v0.3.0 gives [inf] twice
```

Both endpoints are in the midplane. For the actual binary64 coordinates, y + z is constant. The closest point is internal to the segment, at radial distance `abs(a[1]+a[2])/sqrt(2) = 0.0000999999835372` mm, inside the solid. The exact normalized discriminant ratio is about +3.29e−7. The computed ratio is about −1.26e−6. This is intentionally extreme, within accepted dimensions and far below practical machining scales. Establish a supported conditioning range. Re-centre calculations, bound predicate error and retry uncertain cases at higher precision or flag ambiguity. A stable quadratic root pair with explicit tangent and zero cases helps a separate cancellation. Switching roots alone cannot fix this example.

`EPS` acts on different quantities in slab and normalized ellipse tests. The discriminant comparison already scales by `a`. Parallel and rim tests use further constants. Derive separate length, direction and dimensionless policies. In `analyse` two identical solid plates at X = 5 mm between a 1 mW point at the origin and a facing radius-1 receiver at X = 10 gave all 0.009901 mW blocked credit to the first in list order, reversing with the list. Total power stayed unchanged. Flag coincident solids or report a deterministic tie set.

### A5. Radiometry and sampling — run, mixed verdict

- The finite-area formula and cancellation of π are correct for the declared Lambertian law. Independent finite and tilted disk checks are in [VALIDATION.md](VALIDATION.md). Bounding spheres of radii 20 mm with coaxial facing disks 10 mm apart trigger `ValueError` despite disjoint parallel planes. This is a documented conservative restriction on integration. A closer-range solver needs true intersection detection and an accuracy check for sharply peaked kernels.
- `analyse` reuses its seed across pairs. Callers can override the default of 17. A point source ignores the first two Sobol coordinates. Shared points create dependence but do **not** imply identical integration error. For `bench_study.corner()`, order 12 and seeds 0–63, Pearson correlation of the two `remaining_mw` series was **0.24624**. Subtracting a constant reference per series leaves correlation unchanged. The sums gave 2155.943 nW mean and 1.186 nW replicate standard error. This example refutes universal perfect correlation. It does not establish independence.
- Production reports lack sampling error. `bench_study` already repeats four scrambles and reports ranges for selected designs. Keep paired points across alternatives. Compute uncertainty from independent whole-study replicates or explicitly partition streams. The blanket failure threshold of 1e−5 is unsupported. Weak absolute power from small solid angle can be smooth. Rare visible regions are a different problem. Benchmark visibility, weight variance and bias before adopting importance sampling.
- `vaneplan.tube` uses uniform polar angle, a prescribed 0.6 default reflection factor and symmetry. The implied direction density per solid angle is proportional to `1/sin(θ)`. Radiance also involves projected area. This is an explicitly illustrative prior in [README.md](README.md), valid for conditional ranking. Require a source distribution, angle/wavelength response and normalization for physical inference.

### A6. Input, optimization and interchange

| Finding | Evidence and consequence | Resolution |
| --- | --- | --- |
| Radius rounding | **Run.** Both engines returned 0.08 mm for a 0.07 mm envelope on a 0.01 mm grid. At z = 80 set `waist=0.07`, `clip_ppm=135335.2832366127`, `radius_step=0.01` and set `offset`, `pointing_mrad`, `reserve`, `thickness`, `radial_tol`, `axial_tol` and `decenter` to zero. k = 1 and the quotient is 7.000000000000001. Extra opening weakens screening. | Define grid ticks and a comparison/error policy. Check exact multiples and genuine values on both sides. A blanket epsilon subtraction can undersize a bore. Test both languages. |
| NumPy and mutable vectors | **Run/inspection.** `bench.numbers` rejects `np.float64(3)` and `np.int64(3)`. `beamtube._numbers` accepts real scalars with exclusions. JSON and `return_leg` can put mutable lists in frozen objects. | Normalize supported real scalars and vectors at input, retain strict counts, reject booleans and non-finite values. Freeze owned data for jobs. |
| Euler poles | **Inspection/tests.** Frames are right-handed even at elevation 90°. Azimuth and roll cease to be independent there. A forward transform still works. | Persist rigid poses. Treat Euler angles as an editing convention. |
| Sweep costs and skipping | **Inspection.** Fixed shadows are reused but zero-weight segments still undergo candidate intersections. Invalid shapes are skipped, the GUI shows the valid count. One plate, one axis and uniform scale per candidate are deliberate limits. The two denominators are documented. | Report attempted, invalid and evaluated counts with reasons and denominator IDs. Benchmark filtering and allocation at several shadow fractions. No evidence supports a universal 5–20× gain. |
| CSV path identity | **Inspection/run.** `convert_paths` joins vertices by ID in arrival order. Interleaving distinct IDs is harmless if each path stays ordered. Reusing an ID for different branches can create a fictitious segment, contrary to the documented unique-branch convention. A coplanar path at `0.1+0.2` with radii 3 and 5 gives 0 at station `0.3`. | Add branch and vertex order to a versioned adapter, reject ambiguity and define a scale-aware plane rule. Preserve ordered legacy input. |
| Enumeration | **Inspection.** The 100,000 subset cap precedes spacing checks in `vaneplan.optimize`. The 150,000 tube cap is separate. JS prunes during traversal but also prechecks the potential count. | Retain exact small-grid references. Benchmark pruning first. A weighted maximum-coverage MILP can model fixed crossings. Require optimality gap, tie and spacing checks. It does not directly solve the tube visibility or continuous bench problem. |
| DXF | **Run/inspection.** The HTML handler emits AC1015, HEADER and ENTITIES, without layer definitions. Running its handler in Node for the default four-vane layout and reading with ezdxf 1.4.5 yielded units code 4, 34 LINEs on WALL/VANE, no audit errors or fixes, and no corresponding named layer records. | Treat compatibility as open. [Autodesk](https://help.autodesk.com/cloudhelp/2023/ENU/AutoCAD-DXF/files/GUID-5D1DFE5C-94FC-43B7-B535-43001D1662C1.htm) permits omissions in some cases. [ezdxf's R2000 guidance](https://ezdxf.readthedocs.io/en/stable/dxfinternals/filestructure.html) is stricter. Neither universal rejection nor conformance was established. Test units, layers, geometry and target CAD round trips. No AutoCAD or SolidWorks run here. |

## Desktop, tests and packaging

### A7. Viewport — inspection and vector check

End sets azimuth and elevation to zero. For +X, the cross product with the camera normal is exactly zero and the beam polygon collapses. Show end-on cross sections and test finite projected area. The renderer is an intentional transparent overlay with fixed drawing order and no depth buffer. The GUI requests the first 28 positive-weight rays per pair. That prefix can miss rare outcomes. It has no effect on the estimate. Add labelled stratified display samples and depth-aware selection. The scale formula would fail at tiny sizes, but the normal widget minimum of 360 × 250 guards the stated thresholds. No reachable crash was shown. Use fallback fonts and guard resize calculations.

### A8. Editor — inspection

Analysis and search block the main thread. The product of the two sweep limits is 524,288,000 candidate segment tests before other work, a theoretical bound without a timing measurement. Export repeats analysis without display rays. Use immutable result snapshots, cancellation and progress. The GUI has a smaller order menu and no seed control or per-baffle table. The report includes the blocked contributions. A dash for transmitted fraction is ambiguous alone, but other cells say “No hits” and the status bar warns. Distinguish zero samples, zero reference and absent receiver. Hide inactive dimensions for solids and make file replacement atomic. `apply_row` reads current selection, yet `currentItemChanged → focus → invalidate` normally clears stale rows. No wrong-plate application was reproduced. Bind future asynchronous results to scene revision and stable component ID.

### A9. Packaging and coverage — inspection and execution

The launcher checks imports, with no lock or environment-version comparison. Python 3.12 is the tested Windows recommendation. Metadata allows 3.10+. Source-only study, plotting and HTML tools are absent from the module list. Define which must ship and exercise an offline install before claiming standalone operation. A flat tree alone does not require an immediate rewrite.

The report's 19 bench, 11 tube, 9 path, 4 desktop and 1 workspace tests and four successful CI jobs match the [run logs](https://github.com/firozkhanphy/VanePlan/actions/runs/52532269899). Linux skips Qt. There is no lint, typing or coverage job. Existing checks cover rigid transforms, ray reversal and bore-wall hits, Gaussian loss quadrature, tube projections, perturbations, equal-area scaling, nearest-hit accounting, Python/JS parity and desktop workflows. The exact displaced-stop helper is available separately. Its absence from tolerance screening is appropriate since a known translation differs from a worst-case stack.

The GUI smoke test renders an End view without checking its geometry. There is nominal migration coverage, with no check for lost constraints. Add the counterexamples above, rolled boxes, eccentric and off-axis ellipses, endpoint-limited beams, picking, zoom, empty scenes, dialog cancellation and failed saves. Automate study and CLI round trips, DXF and CSV checks, browser example paths and pointing headroom. The independent manual runs here do not close those test gaps. See [ROADMAP.md](ROADMAP.md) for sequencing.

## Replay selected diagnostics

Run this block from the pinned source root. The first two outputs compare quantities with the same reserve convention. The remaining probes use the original `analyse` without modifying the solver. They reproduce the sample correlation and the fresh-seed column in A1.

```python
from dataclasses import replace
import numpy as np
from bench import Beam, Plate, analyse, clearance, demo, from_tube
from bench_study import corner
from beamtube import run_case

wall = Plate("wall", (0, 0, 0), outer=(600, 10), opening="solid")
leg = Beam("leg", (27.44, -512, 0), (27.44, 512, 0), waist=10, waist_s=512)
print("cap, reference and returned", 26.44-leg.envelope(0), clearance(leg, wall))

data = {"design": {}, "layout": [[160, 6.8]]}
tube = run_case(data)
post_reserve = tube["result"]["vanes"][0]["margin"] - tube["design"]["reserve"]
print("tube and nominal bench", post_reserve, analyse(from_tube(data))["min_margin_mm"])

def received(scene, order, seeds):
    return np.array([[p["remaining_mw"]*1e6
                      for p in analyse(scene, order, seed)["pairs"]]
                     for seed in seeds])

fold = received(corner(), 12, range(64))
print("correlation", np.corrcoef(fold.T)[0, 1])
base = demo()
for angle, scale in [(-35, 1), (-40, 1), (-45, 1.05)]:
    plate = replace(base.plates[0], az=angle, hole=(10*scale, 5*scale))
    nw = received(replace(base, plates=(plate,)), 18, range(100, 108))[:, 0]
    print(angle, scale, nw.mean(), nw.std(ddof=1)/np.sqrt(len(nw)))
```
