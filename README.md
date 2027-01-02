# VanePlan

**Design baffles for precision optical benches.** In the development source, trace a Gaussian laser through a finite mirror, inspect detector maps and compare absorbing plates or shaped bores while protecting the science beam.

[Current handoff](STATUS.md#current-handoff) · [Next design objective](ROADMAP.md#near-term-plan) · [Optical workbench guide](docs/desktop-trace.md)

The downloadable v0.3.0 release covers the earlier tube and bench workflows, including prescribed diffuse sources. The laser-driven workbench requires the development source.

Created by **Firoz Khan** with development assistance from OpenAI Codex. Version 0.3.0 · MIT

[Download the Windows desktop project](https://github.com/firozkhanphy/VanePlan/releases/download/v0.3.0/VanePlan-0.3.0-desktop.zip) · [Bench guide](BENCH.md) · [Tube guide](BEAM_TUBE.md) · [Development history](CHANGELOG.md)

![Native VanePlan desktop workspace comparing area-matched openings and baffle tilts](bench.png)

## Trace from laser to detector

The [headless optical example](docs/optical-trace.md) on the development branch follows an actual 1 W Gaussian launch through a finite mirror to science and stray-light detectors. Compare the powers and pixel maps before and after adding an absorbing stop. From a fresh checkout with Python 3.10 or later, run

```sh
python -m pip install .
python -m optical_trace --output comparison.json
```

The example is synthetic. The installed command is `vaneplan-trace`. In the [technical workstation](docs/desktop-trace.md) choose **Experiment → Folded mirror**, run the trace and capture a baseline. Use **+ Add → Design baffle…** to compare a cylinder, cone, bevel, finite knife edge or custom bore. The Trace column controls physical participation. Hiding a drawing leaves the simulation unchanged.

![Desktop technical drawing with actual paths, two detectors and a matched stop comparison](docs/design/screenshots/workstation.png)

For the previous optical window run `vaneplan-desktop --classic`. Prescribed diffuse transfer and beam clearance are available under **Experiment**. The v0.3.0 download predates these optical workspaces.

## Start with the optical bench

**Windows** — Extract the desktop ZIP and run **Start-VanePlan.cmd**. Install 64-bit Python 3.12 first if needed. The first run downloads Qt and numerical dependencies into a local virtual environment. The editor then runs locally. This is a Python desktop application.

**From source** — In the repository root, use a Python virtual environment and run

```sh
python -m pip install ".[desktop]"
vaneplan-desktop
```

For the sweep below, choose **Experiment → Prescribed diffuse transfer** in the current source build. The v0.3.0 desktop opens directly on that bench.

1. Select **Aperture 1**. Open **Baffle sweep**, tick **Match area** and choose **Sweep**. The initial grid tests 171 combinations of angle, shape and size.
2. In the [interactive baffle explorer](docs/baffle-explorer.md) on the source branch, select a point or row, inspect **Preview in 3D** and choose **Apply design** for a clear candidate. The v0.3.0 download uses **Apply row**. Check **Beam clearance** for both legs and **Light transfer** for receiver power. Increase **Samples** before comparing weak signals.
3. Choose **New** to build a different layout. Add components in any orientation, or import a saved 0.2 tube layout to start with its nominal annular plates.
4. Run `python bench_study.py results` to generate the [eight worked examples](BENCH.md) and comparison tables from source.

The editor evaluates direct transfer from user-defined Lambertian sources through opaque geometry. The beam legs define clearance. They do not generate the scatter automatically. Reflections, baffle scatter, diffraction and coherent coupling require separate analysis. All examples are synthetic.

## Earlier tools


![Straight tube workspace](workspace.png)

### Straight tube design

Download [VanePlan.html](VanePlan.html) and open the saved file in a modern browser. It works offline without Python or external services. Use approved local storage for sensitive designs. All bundled numbers are synthetic.

1. Select **3** in **Compare counts**, then **Show example path**. The dashed line connects the two end regions through a patch of visible wall.
2. Choose **4**. The common wall interval disappears. The limiting bore has almost no extra pointing headroom beyond the specified reserve.
3. Change **Pointing** to 1.0 mrad and use **Check fixed layout**. Then choose **Optimise layout** to see how restoring beam clearance changes wall visibility.
4. Save the design as JSON for a repeatable check. Export the vane schedule or a DXF axial section for mechanical review.

The two end disks define visibility regions, not physical beam stops. The result is a geometric screen. A zero shared length does not quantify scattered power, diffraction or phase noise.

| Design question | Tool | Result |
| --- | --- | --- |
| What minimum holes protect the laser beam? | Offline workspace or `vaneplan-beam` | Bore schedule and clipping bounds |
| Can a single wall scatter link two regions? | Offline workspace or `vaneplan-beam` | Axial intervals and tolerance bound |
| Which stops intercept exported unwanted rays? | `vaneplan` or the ray API | Fraction of baseline ray weight surviving |

## Python installation

From a local copy of this repository, with Python 3.10 or later, run

```sh
python -m pip install .
vaneplan-beam --demo
vaneplan --demo
python -m unittest -v
```

See the [beam tube guide](BEAM_TUBE.md) for formulas, parameter definitions, fixed-layout JSON, model limitations and a connection to the ray engine. The independent Python and offline calculations are compared in the test suite when Node.js is available.

## Weighted ray paths

**Where should I place a limited number of baffle vanes?** VanePlan selects circular stops that intercept the largest combined weight of unwanted ray paths while keeping a specified field clear. It counts a ray only once, even when several vanes intercept it.

![A three-vane baffle with its protected beam and independent validation results.](benchmark.png)

### Ray example

The example uses a 200 mm long specular cylinder of radius 30 mm, a 12 mm radius pupil, ±2° science field and 0.5 mm radial clearance. Candidate planes are spaced every 10 mm from 10 to 190 mm. Selected vanes must be at least 25 mm apart.

| Count | Distance from pupil (mm) | Bore radii (mm) | Residual on 4,096 design rays | Residual on 32,768 fresh rays |
| ---: | --- | --- | ---: | ---: |
| 0 | — | — | 100% | 100% |
| 1 | 60 | 14.60 | 21.69% | 22.80% |
| 2 | 50, 110 | 14.25, 16.34 | 1.96% | 1.89% |
| 3 | 30, 70, 140 | 13.55, 14.94, 17.39 | 0% | 0.126% |

The best pair leaves out the best single vane. Selecting the strongest individual stations can waste space on redundant ray interception. The three-vane result also shows why a zero in a finite ray set needs independent verification. Values in the table are rounded. Use the full-precision output for further simulation.

### Reproduce and inspect

```sh
python -m pip install ".[plot]"
vaneplan --demo
vaneplan --csv rays.csv --pupil 12 --field 2 --clearance 0.5 --spacing 25 --max-vanes 2
python benchmark.py
python -m unittest -v
```

The demo uses design seed 13 and validation seed 91. The small CSV examples illustrate file conversion and overlap on four toy paths. They are separate from the simulated cylinder.

### Bring ray histories from a non-sequential trace

1. Trace the unbaffled system. Filter unwanted paths that reach your detector and express every segment in the same Cartesian frame with the pupil at z = 0. The baffle tube runs along +z. Export each complete path in travel order, separating split branches into unique IDs. Repeat the final detected power or statistical weight on every vertex of a path.
2. Convert your export to the header `ray_id,weight,x_mm,y_mm,z_mm` shown in [paths.csv](paths.csv). The adapter expects straight segments between vertices. It finds interpolated radial crossings, keeping the outermost crossing on a return path. Use a fresh output filename.
3. Set candidate positions, field envelope and mechanical spacing. Reuse the selected indices on independent rays at the same stations. For powered optics use a validated envelope from the actual science rays, including assembly and alignment margins, in place of the simple cone.

```python
from vaneplan import convert_paths, read_rays, clear_radii, optimize, residual

convert_paths("paths.csv", "converted.csv", [20, 60, 100, 140])
z, r, w = read_rays("converted.csv")
bores = clear_radii(z, pupil_mm=12, field_deg=2, clearance_mm=.5)
plans = optimize(z, r, w, bores, max_vanes=2, spacing_mm=25)
print(plans[-1])
print(residual(r, w, bores, plans[-1]["indices"]))  # 0.1 for this toy case
```

Already have plane crossings? Supply a CSV like [rays.csv](rays.csv). The first header cell is `weight`, followed by increasing station coordinates in mm. Each row gives the detected ray weight and its maximum radial coordinate at each plane. A missed plane uses zero. All bores are radii. Confirm that each vane extends radially to the housing and that paths lie within it.

### What is optimized

An ideal thin, opaque vane blocks a path when its crossing radius is at least the bore radius. In a straight unpowered tube the geometric clear radius is pupil radius + z tan(field half-angle) + margin. Choose a positive margin to pass edge rays. Given fixed bores, enumerate every allowed station subset at each count and minimize the surviving weight divided by the unbaffled weight. This is exact for the supplied finite ray table and candidate grid. Ties use the first lexicographic subset. The default cap is 100,000 subsets before spacing exclusions.

The demonstration traces rays in reverse from a uniformly sampled pupil. Axisymmetry allows fixing the transverse direction. Polar angles are uniformly sampled from 11° to 42°. A circular cylinder conserves transverse chord length under specular reflection. Folding each ray along this chord gives its station radii and bounce count. The baseline weight is 0.6 raised to that count divided by sample size. Tests compare against independent vector reflections for skew rays and check field clearance, return paths, overlap and spacing.

**Interpretation.** The residual is conditional on the supplied path weights and angular distribution. It is not absolute point-source transmittance. Replace the illustrative prior with weights from your source radiance and geometry. Re-trace shortlisted designs with real edge thickness, diffraction, surface scatter, tolerances and new reflection paths. Inspect leakage by angle as well as over the full distribution.

[Example of stray-light path filtering in non-sequential simulation](https://optics.ansys.com/hc/en-us/articles/42661806479763-Stray-light-analysis-for-Head-up-Display-Part-3). CSV import is vendor-neutral and requires a prepared export.
