# From laser to detector

**What changes when an absorbing stop is added to the mirror's stray path?** In this synthetic power trace, D2 drops from **9.798 to 1.600 µW**. D1 receives the same sampled **0.990 W** of unscattered power. The mirror also scatters about **7.01 µW** onto D1. Separating those components matters when judging science throughput.

## Run the experiment

From the repository root in a Python 3.10+ environment, use a fresh output filename for each report.

```sh
python -m pip install .
python -m optical_trace --output comparison.json
```

The quick run uses eight scrambles of 32,768 launches per design. The installed command is `vaneplan-trace`. To reproduce the higher-resolution results below, run

```sh
python -m optical_trace --order 18 --replicates 32 --seed 17 --pixels 16 --output gaussian.json
python -m optical_trace --chief --order 18 --replicates 8 --seed 17 --output chief.json
python optical_reference.py
```

`--chief` launches all power on the central ray while still sampling scatter directions. `optical_reference.py` is a separate, fixed-experiment integration in the source checkout. Neither requires Qt.

## Geometry

All positions and radii are in mm. Directions below are normalized by the model.

| ID | Center | Normal | Role |
| --- | --- | --- | --- |
| L | (0, 0, 0) | (1, 0, 0) | 1 W TEM₀₀ laser at 1064 nm, 2 mm 1/e² intensity waist at launch, linear +Z reference |
| M | (100, 0, 0) | (−1, 1, 0) | Radius 15 mirror. Front fractions 0.990 specular, 0.001 Lambertian, 0.009 absorbed. Black back |
| D1 | (100, 100, 0) | (0, −1, 0) | Radius 10 science detector |
| D2 | (50, 0, 50) | (1, 0, −1) | Radius 10 stray detector |
| B | (75, 0, 25) | (−1, 0, 1) | Optional black zero-thickness plate, outer radius 20, open radius 2 |

The chief ray turns from +X to +Y at M and reaches D1's center after 200 mm. The path follows the nearest surface at each step. The example contains no prescribed return leg. A detector terminates a ray on either side and measures only the front.

## Short result report

[Engine revision 4981353](https://github.com/firozkhanphy/VanePlan/tree/49813534e552078e547c4b430b7445ebac0269c7) · Linux x86-64 · Python 3.12.14 · NumPy 2.3.5 · SciPy 1.17.0. The Gaussian run used 8,388,608 launches in each design. The ± values give one standard error across scrambles.

| Quantity | No stop | With B |
| --- | ---: | ---: |
| D2 scattered power (µW) | 9.79769 ± 0.00580 | 1.60027 ± 0.00729 |
| D2 detected branches | 82,189 | 13,424 |
| D1 unscattered power (W) | 0.990000 | 0.990000 |
| D1 total power (W) | 0.990007008 | 0.990007008 |
| Both detectors (W) | 0.990016806 | 0.990008608 |
| Absorbed at M and B (W) | 0.009000000 | 0.009119708 |
| Escaped (W) | 0.000983194 | 0.000871684 |
| Truncated (W) | 0 | 0 |

B reduced D2 by **8.19743 ± 0.00894 µW**, or **83.667% ± 0.074 percentage points** relative to the unbaffled mean. The stop absorbed 119.71 µW overall, including light that would have escaped. The largest absolute energy residual in any replicate was 1.12 × 10⁻¹⁶ W or less.

No additional finite-beam loss was sampled on the science path. A separate [tail bound and quadrature](../VALIDATION.md#laser-to-detector) apply to this ideal geometry. Zero hits cannot prove extinction. Sampling error excludes model error, and closely spaced weak estimates need fresh scrambles. The model omits diffraction at edges, polarization evolution, complex amplitude, mode overlap, interference and readout noise.

## Inspect or change a run

```python
import json
from dataclasses import replace
from pathlib import Path
from optical_trace import Settings, scene_from_snapshot, trace

report = json.loads(Path("comparison.json").read_text(encoding="utf-8"))
run = report["baffled"]
scene = scene_from_snapshot(run["scene"])
settings = Settings(**run["settings"])
repeat = trace(scene, settings)
assert repeat["scene_sha256"] == run["scene_sha256"]
print(repeat["detectors"]["D2"]["by_scatter_order"][1]["power_w"])

for family in run["families"]:
    if family["path"][-1]["component"] == "D2":
        print(family["path"], family["power_w"], family["examples"][0]["steps"])

brighter = replace(scene, laser=replace(scene.laser, power_w=2.0))
print(trace(brighter, settings)["detectors"]["D2"]["power_w"])
```

- **Trace inputs.** [The example](../optical_trace/example.py) constructs frozen inputs. The launch plane has a center, normal, U and V = normal × U. Positive waist position is downstream. Set power to zero to switch L off. Settings choose sample order, scramble count and seed, specular cap, launch mode and retained examples per family. An explicit `Absorber(id, plate)` wraps an enabled legacy Plate.
- **Histories.** Each family's ordered component, face and interaction sequence includes the source and termination. Inspect a representative branch's parent IDs, world vertices, segment lengths and outgoing directions. Its weight is W within one replicate. Family and detector powers average entire replicates. The capture limit never sets integrated power. Escape length ends at the last known vertex.
- **Pixels.** `pixel_w[v][u]` holds mean W in a cell. Rows and columns run from negative to positive V and U respectively. `area_m2` clips each square to the circular sensor. `irradiance_w_m2` divides by that active area and is null outside. The outer rim belongs to the disk. In `pixel_w_by_index` look up the string form of `v * pixels + u` to identify contributing families. Missing entries mean zero sampled contribution. Integrated standard errors do not describe individual pixels.
- **Accounting.** Sum physical sinks once. Both detector maps describe the same detected power already in the ledger. Scatter order counts Lambertian events only. The specular count is separate. A second scatter or a reflection above the cap deposits that branch weight into the corresponding limit. Examine diagnostics and residuals before using the comparison.

This model uses its own `vaneplan.optical-trace/1` snapshot. [Prescribed diffuse transfer and beam clearance](../BENCH.md) remain available for independent emitters and protected legs. Their scene files are never silently converted. Desktop integration follows scientific review.
