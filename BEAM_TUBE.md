# Beam tube design notes

VanePlan 0.2 screens an unobstructed cylindrical segment. The two calculations answer different questions.

- **Beam clearance** estimates how large the holes must be, given an alignment budget and a clipping threshold.
- **Wall visibility** finds the axial portions of the cylindrical wall that can see both end regions through those holes.

The second result has units of length. There is no conversion from millimetres of exposed wall to watts, suppression in dB or interferometric phase without a source, scatter model and receiver response.

## 1. Set up a segment

Use a straight, homogeneous, free-space run. Start at disk A, z = 0, and measure toward disk B, z = L. Use separate models across powered optics, folds, retroreflectors or changes in tube axis. Record absolute positions in a single frame, even when a beam propagates from B to A. The model uses radial bounds and does not infer a return trajectory.

| Input | Convention |
| --- | --- |
| Length, inner radius | Clear cylinder in mm. The assumed wall radius is fixed. Check other tube radii separately when toleranced. |
| Disk A, disk B | Centred radii of the two regions whose mutual coupling via the wall matters. These are visibility targets. The beam can extend beyond them. If a port is also a physical stop, check its clipping separately. |
| Wavelength, waist, waist z | Wavelength in nm, 1/e² **intensity radius** in mm, waist location in mm. Negative z and external waists are allowed. |
| Pivot offset, pivot z, pointing | Maximum transverse displacement at the pivot, pivot location, and maximum radial beam inclination in mrad. Include nominal off-axis displacement in the bounds. Use beam angle after accounting for steering optics. |
| Clip per plane | Tail power in ppm of the undisturbed Gaussian at an individual plane. Use a project-specific allocation. |
| Thickness, axial ± | Constant axial bore length and bounded centre placement error in mm. The latter is limited to half the thickness. |
| Bore radius ±, decentre | Absolute radius error and radial centre error of each hole relative to the tube axis in mm. Convert diameter tolerance to radius first. |
| Extra reserve, radius step, min. web | Additional radial clearance, manufacturing increment on radius, minimum remaining radial width on the narrow side. |
| Min. pitch, end clearance | Minimum nominal centre spacing and minimum end distance from the outer tolerance envelope of each vane. Physical overlap is excluded even if pitch is small. |
| Grid, max. vanes, keep-outs | N candidates at i L/(N+1), i = 1…N. Enter excluded z intervals such as `50:70, 116:125`. Vane tolerance bands cannot touch them. |

All angular and positional bounds can act together. Do not mix RMS jitter and worst-case errors without deciding their coverage. For independent x/y bounds, a conservative radial bound is their hypotenuse. The model assumes full annuli sealed to the wall with parallel bore axes. It excludes holes at the rim, bevels, edge roll, chamfers, taper, uncertain thickness and tilted vane faces.

## 2. Size the bores

For a circular paraxial TEM₀₀ beam with wavelength expressed in mm,

$$z_R = \pi w_0^2 / \lambda,\qquad w(z)=w_0\sqrt{1+((z-z_0)/z_R)^2}.$$

A centred stop of radius a clips the fraction $\exp(-2a^2/w^2)$. Given a fractional limit $f$, protect a disk of radius $k w(z)$ around the beam axis, with $k=\sqrt{-\ln(f)/2}$. The factor converts a power fraction, not a field amplitude. For a pivot offset bound $b$ and pointing bound $\alpha$, the radial envelope in the tube frame is

$$E(z) = b + |z-z_p|\tan\alpha + k w(z).$$

The nominal bore must exceed the maximum E over the vane thickness and its entire axial placement range, plus the bore radius error, decentre and extra reserve. Round up on the radius grid. E is convex, so checking the two extreme faces suffices. The same convexity argument checks the tube at both ends. The model neglects beam ellipticity from oblique incidence and any pointing-induced change in propagation distance.

For a fixed layout the reported clearance is what remains between the tolerance-reduced bore and E. Compare it with the requested reserve. The clipping bound uses the smallest available inscribed radius divided by the beam radius, minimized over the two extreme planes. If the beam centre can lie outside the aperture, the upper bound is one. The pointing limit in the workspace solves the same inequalities for angle with all other inputs fixed, capped at 100 mrad.

Python also provides an exact displaced-stop integral within this beam model. With normalized Cartesian intensity deviations of standard deviation w/2, the squared radial distance has a scaled noncentral chi-squared distribution with two degrees of freedom. Its survival function is numerically stable for small tail powers.

```python
from beamtube import aperture_loss_ppm
print(aperture_loss_ppm(width=2.2, bore=6.9, shift=0.4))
```

This last calculation is for a known shift and a single plane. A sequence of illuminated edges changes the complex field. Adding these numbers does not simulate sequential diffraction.

## 3. Find shared wall intervals

A cylindrical wall location can scatter light from one end region toward the other only when it has a clear path to both. Test the direct segments independently. By projection into the meridional plane containing the wall point, every valid 3D segment gives a valid 2D segment for coaxial disks, and vice versa.

Consider the left end. Let the wall point be (u,R), with R the tube radius. Write the signed transverse position of a ray as $x(z)=R-s(u-z)$. At a prior aperture face i at $z_i$ of radius $a_i$, the allowed slope interval is

$$\frac{R-a_i}{u-z_i}\le s\le\frac{R+a_i}{u-z_i}.$$

Include the end disk as the first aperture. The intervals intersect when every lower bound is no larger than every upper bound. For each later face i and earlier face j this requires

$$u\ge z_i+\frac{(R-a_i)(z_i-z_j)}{a_i+a_j}.$$

The reverse pair is automatic for a point beyond both faces. Keep the largest threshold as faces are added. Repeat in reversed coordinates from B. In each gap, intersect the two visible portions and sum the positive lengths. Both faces of a finite cylindrical bore are sufficient because the segment between them remains in the convex opening. Grazing tangencies have zero length. A signed gap near zero deserves special attention even if no finite interval remains.

**Tolerance bound.** Replace every hole with a larger concentric disk of radius a + radius tolerance + decentre. Replace its thickness t with the guaranteed material core of thickness t − 2 × axial tolerance. Any path passing the real apertures must also pass this relaxed geometry. The resulting shared length is an upper bound and may combine extremes that cannot occur together. This bound applies only to the stated fixed tube, end disks and translation tolerances.

**Example path.** For the largest nominal shared interval, the workspace projects all intervening bores onto each end disk from the midpoint of the wall interval. It draws rays to the midpoints of the allowed end intervals. The path assumes arbitrary scattering direction and contains no BRDF or specular condition.

## 4. Search, inspect and reproduce

For each count, VanePlan evaluates every feasible subset of grid stations, capped at 150,000 potential subsets before pairwise spacing. The smallest rounded bores optimize geometric occlusion at fixed positions. The objective minimizes the bounded shared length, then the largest signed gap within a numerical tie of 1e-9 mm. A negative signed gap is a shadow overlap. The initial selection favours fewer vanes when their total lengths tie. The result is a discrete optimum. Vary the grid before committing to a mechanical layout.

The synthetic example uses 19 stations and 2,673 feasible subsets including the bare tube. Values below are rounded.

| Vanes | Centres in mm | Nominal shared length | Upper bound |
| ---: | --- | ---: | ---: |
| 0 | — | 320.00 mm | 320.00 mm |
| 1 | 160 | 231.54 mm | 237.36 mm |
| 2 | 160, 240 | 143.01 mm | 154.73 mm |
| 3 | 80, 160, 240 | 54.71 mm | 72.16 mm |
| 4 | 64, 128, 192, 256 | 0 mm | 0 mm |

**Try a design change.** Reset the example and increase pointing from 0.6 to 1.0 mrad. Choose **Check fixed layout**. The original holes still bound the per-plane tail below 0.1 ppm but the minimum clearance drops to 0.04736 mm, below the requested 0.15 mm. Choose **Optimise layout**. The larger bores restore clearance and permit up to 2.15 mm of shared wall on this grid. Try a fifth vane or a different tube radius and check again. Neither zero shared length nor additional vanes guarantees better optical performance.

## 5. Work locally

Open [VanePlan.html](VanePlan.html) from disk. No installation, remote libraries, telemetry or network service is needed. The design is in memory until **Save design** writes a local JSON file. Reopening it checks the saved dimensions. Optimise again to regenerate the count comparison. Move a vane by dragging its number or changing the table. The radius stays fixed until you choose **Resize bores**. Orange intervals are the conservative bound. The dashed example path uses nominal dimensions.

- **Vane CSV** exports positions, nominal radii and diameters, thickness, beam radius, clearance, clipping bound and pass/fail for each vane.
- **Section DXF** gives an unscaled axial section in mm, with z along drawing X, using WALL and VANE line layers. It is disabled if beam clearance fails. Vanes of zero thickness appear as lines. It is an interchange sketch, without wall thickness, attachments or manufacturing detail.
- **Print** includes the selected design and its inputs. Keep project files on approved local storage.

The Python program accepts the same version-1 JSON. Omitting `layout` requests a search. Including it checks the sorted pairs `[z_mm, nominal_radius_mm]`. Empty layout means a bare tube. Missing design keys take example defaults. For traceable work start with the full template. Use UTF-8 for files.

```sh
python -m pip install .
vaneplan-beam --demo
vaneplan-beam --template > design.json
vaneplan-beam --case design.json > comparison.json
vaneplan-beam --case vaneplan-case.json > check.json
python -m unittest -v
```

The Python solver also supplies bores for the original ray engine. The example below takes the unbaffled ray crossings in the small bundled CSV and asks a **different question** about intercepted ray weight.

```python
from beamtube import Design
from vaneplan import read_rays, optimize
d = Design()
z, r, w = read_rays("rays.csv")
bores = [d.bore(t) for t in z]
assert all(d.usable(t) for t in z)
print(optimize(z, r, w, bores, max_vanes=2, spacing_mm=d.spacing))
```

The ray engine treats vanes as thin stops at their centre planes. Use compatible ray histories, enforce mechanical constraints independently and re-trace shortlisted designs.

## Validation and further work

Tests check a closed-form single-stop case, reversal symmetry, independent projection onto the end disks at 7,000 random wall coordinates, perturbed geometries, a direct integral of Gaussian loss, full slab clearance and cross-language agreement. Node.js 18+ runs the optional parity test. The browser and Python engines are separate implementations of the same model. Keep the parity test passing when changing either one.

Before relying on a layout, check actual beam profiles, return paths, angular source distributions, scattering from every illuminated face and edge, multiple reflections, diffracted fields and the receiver's mode overlap. Compare with independent optical modelling and measurements. No flight hardware or experimental dataset is represented here.

**Background reading.** [Gaussian beams](https://www.rp-photonics.com/gaussian_beams.html) covers beam conventions. [NASA NTRS, corrected recursive equations for vane aperture sizes and locations](https://ntrs.nasa.gov/citations/20230011280) discusses common visibility in front-end baffles. The finite end-disk interval construction above is specific to this tool.
