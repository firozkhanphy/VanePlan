# Build and trace a folded optical bench

**Can an absorbing stop reduce stray power at D2 while preserving the unscattered science beam at D1?** Build the synthetic experiment below, then compare two traces. The desktop uses the [same radiometric model](optical-trace.md) as the headless engine. Its observable is incident optical power, in watts.

## Start

On Windows, run `Start-VanePlan.cmd` from the source checkout. Alternatively, in a Python environment with the repository as the current directory, run

```sh
python -m pip install ".[desktop]"
vaneplan-desktop
```

**Optical trace** opens on the editable folded mirror example. For a short demonstration, press **F5**, click **D2** in **Detectors**, then choose **Capture baseline → + Add → Black circular stop → Run & Trace**. Compare D2 scatter reduction with D1 unscattered throughput. Return to the example through **Project → Folded mirror example**.

For existing bench JSON, use the **Optical trace** menu to open **Beam clearance** or **Prescribed diffuse transfer** in a separate window. These workflows retain their prescribed beams, emitters, receivers and units. Optical trace requires its own laser. Profile baffles and noncircular plates cannot be edited in this workspace. An unsupported import leaves your open experiment in place.

## Rebuild it from blank

Choose **Project → Blank project** (Ctrl+N). Use **+ Add** in the order below. Select the name beside the fixed ID to rename a component. Confirm entries with **Apply changes** or Enter. Selecting another component, saving or running also commits valid edits. **Reset** discards the pending edit. **Undo** restores earlier committed objects or settings.

| Add | Name | Center X, Y, Z (mm) | Azimuth, elevation, roll (°) | Properties |
| --- | --- | --- | --- | --- |
| TEM₀₀ laser L | Laser | 0, 0, 0 | 0, 0, 0 | 1 W, 1064 nm, 2 mm waist, waist position 0 mm, linear reference 90° |
| Plane mirror M | Fold mirror | 100, 0, 0 | 135, 0, 180 | Radius 15 mm. Front specular 0.990 and Lambertian 0.001. Both back fractions 0 |
| Detector D1 | Science | 100, 100, 0 | −90, 0, 0 | Radius 10 mm, 16 pixels per side |
| Duplicate D1 to make D2 | Stray | 50, 0, 50 | 0, −45, 0 | Keep the radius and pixels. Move the copy before tracing |

Save (Ctrl+S) and reopen (Ctrl+O). The project stores stable IDs, display names, inputs and settings. A draft can be saved before adding the single laser. **Delete** removes the selected component. Duplicate copies the committed properties to a new ID at the same position. Separate coincident surfaces to avoid an ambiguous hit.

![Folded experiment with the front and back mirror fractions and the dashed launch guide](trace-setup.png)

### Aim and inspect

- Positions refer to surface centers and the stop midplane. At zero rotation, local U, V and N point along world +Y, +Z and +X. Rotate first about world +Z (azimuth), then about the resulting −U (elevation), then about N (roll, U toward V). At a vertical normal, several angle triples describe the same frame. Check U, V and N in **Properties**. Roll sets the map axes.
- N is the laser launch direction and points out of a mirror or detector front. The mirror absorbs each face's remainder. Each face requires nonnegative fractions with sum at most one. A detector terminates both sides and records only front incidence. The waist is a 1/e² intensity radius. Positive waist position is downstream of launch. The displayed Gaussian radius is computed at launch. Linear polarization is metadata only.
- Click a component or label, drag to orbit, right-drag to pan and scroll to zoom. Double-click or press **Fit** to recenter. Use **Measure from selection** for center distance and angle between normals. L to M and M to D1 each measure 100 mm. The dashed laser axis is a construction guide. The viewport draws finite outlines, with a schematic detector grid capped at 16 divisions. The **Detector map** uses the actual pixel count.

## Trace and inspect the light

1. Choose **Trace settings → Chief ray**. Select D1 and press **Run & Trace** (F5). The axial point launch still samples diffuse directions. The unscattered path runs L → M → D1, turns from +X to +Y at M and measures 200 mm. Select **Paths** to switch between the specular and Lambertian families.
2. Switch back to **Gaussian TEM₀₀**. Use order 15 (32,768 launches per scramble), 8 scrambles, seed 17, reflection cap 4 and 1 example per family. Run again. The isolated process reports elapsed time. **Cancel** discards the job. **Retry** resubmits the current inputs. Editing invalidates the run and its overlays. Navigation and measurement do not retrace.
3. In **Detectors**, click **D2**. Total power is the sum of unscattered and first-scattered contributions. Hits count terminal branches across scrambles. The error bars give one standard error of the mean across independent scrambles. One scramble or no observations gives no SE. Zero spread does not exclude missed paths. Increase order and repeat with fresh scramble seeds before using a weak result.
4. **Detector map** faces the sensor with +U right and +V up. The linear color scale runs from zero to the displayed maximum for this detector and run. Switch between W per pixel and W/m². Hover for zero-based U, V, power and active area. Irradiance uses the portion of the pixel inside the disk. Changing pixels per side does not change the launch count.
5. Click a pixel to restrict **Paths** to families with detected power there. **Family power** covers the entire detector. **In pixel** gives that family's contribution to this cell. Select a row to see a retained example with event types, direction arrows and geometric length. The example's landing pixel appears under the viewport. If no retained example lands in the chosen cell, the caption flags the different pixel. Setting examples to zero hides sample paths without changing any totals.

![Recorded L to M to D2 scatter path, oriented detector map and contributing family](trace-path.png)

## Compare a black stop

With the Gaussian result displayed, select D2 and **Capture baseline**. Add **Black circular stop** B. Its defaults put the center at (75, 0, 25) mm with angles (180°, 45°, 0°), outer radius 20 mm, open radius 2 mm and zero thickness. The rim absorbs. Positive thickness creates a finite bore. Leave the defaults and press F5.

![Matched baseline and stopped runs with the D2 path, map, throughput and reduction](trace-compare.png)

| Synthetic result, order 15 | Baseline | With B | Comparison |
| --- | ---: | ---: | ---: |
| D1 unscattered | 0.990 W | 0.990 W | 100.000% throughput |
| D1 first scatter | 7.019 µW | 7.019 µW | No sampled change |
| D2 first scatter | 9.8381 ± 0.0336 µW | 1.5526 ± 0.0406 µW | 84.219% reduction ± 0.425 percentage points |

These are sample estimates for the stated inputs. The [higher-order reference](optical-trace.md) uses more launches. D2 has no sampled unscattered hits here, so its unscattered ratio is unresolved. A dark cell or zero sampled power cannot establish extinction.

**Compare** shows both scene hash prefixes. It requires the same source, mirrors, detectors, engine, settings and scramble schedule, with only stop changes and no power lost to interaction caps. For baseline and current replicate powers A and B in the same detector channel, throughput is `r = mean(B) / mean(A)` and scatter reduction is `1 − r`. The first-order paired SE is `sd(B − r A) / (sqrt(n) mean(A))` using sample standard deviation. The UI withholds ratios for no hits in either run or a weak denominator (baseline mean at most twice its estimated SE, a screening heuristic). One scramble gives only a point estimate.

**Power ledger** separates detected, absorbed, escaped and interaction-limited power and shows the maximum absolute balance residual across scrambles. Check the warnings for inactive backs, undersampling and truncation. This geometric model allows one scatter generation. It does not predict coherent coupling, diffraction or interferometer noise.

## Save a result and replay

Use **Export run** before editing or closing. The JSON contains the solver's actual snapshot, settings, seeds, software and engine identity, maps, families, ledger and any captured baseline. **Save** stores the editable project separately. A baseline survives edits and undo in the current session until replaced or another project opens. Opening a single exported run imports its current inputs and settings only. Run again to produce fresh results. A raw scene opens with default settings.

For a replay in the same software environment, save the export as `trace-result.json` and run

```python
import json
from pathlib import Path
from optical_trace import Settings, scene_from_snapshot, trace

report = json.loads(Path("trace-result.json").read_text(encoding="utf-8"))
baseline = report.pop("baseline", None)
for run in (baseline, report):
    if run is not None:
        replay = trace(scene_from_snapshot(run["scene"]), Settings(**run["settings"]))
        assert replay == run
```

Exact equality includes platform, engine fingerprint and dependency versions. Compare observables with suitable numerical tolerances when changing environments.
