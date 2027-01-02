# Build and trace a folded optical bench

**Can an absorbing stop reduce stray power at D2 while preserving the unscattered science beam at D1?** Build the synthetic experiment below, then compare two traces. The desktop uses the [same radiometric model](optical-trace.md) as the headless engine. Its observable is incident optical power, in watts.

## Start

On Windows, run `Start-VanePlan.cmd` from the source checkout. Alternatively, in a Python environment with the repository as the current directory, run

```sh
python -m pip install ".[desktop]"
vaneplan-desktop
```

The technical workstation opens on **Horizontal bench + stop**. To run the folded experiment below, choose **Experiment → Folded mirror**. Press **F5**, inspect D2, then choose **Capture baseline → + Add → Black circular stop → Run Trace**. Compare D2 scatter reduction with D1 unscattered throughput. Use **File → New** for a blank bench.

![Horizontal experiment after tracing with and without S1, showing the selected mirror, both detector maps and recorded paths](design/screenshots/workstation.png)

**Fallback.** Run `Start-VanePlan.cmd --classic` on Windows or `vaneplan-desktop --classic` for the previous optical window. It opens the folded mirror and includes every stop. Both windows accept the same saved projects. Run one window per project to avoid competing edits.

For a finite bore, choose **+ Add → Design baffle…**. The [baffle walkthrough](#design-a-baffle) starts with the same folded mirror. **Open** accepts optical projects, single run reports and [optical snapshots with profile absorbers](trace-profile-absorbers.md). Noncircular Plates remain unsupported. An invalid or unsupported import leaves your experiment in place.

For existing bench JSON, use the **Experiment** menu to open **Beam clearance** or **Prescribed diffuse transfer** in a separate window. These workflows retain their prescribed beams, emitters, receivers and units. Legacy `vaneplan.bench/2` files containing baffles still require the bench CLI. Optical trace requires its own laser.

## Rebuild it from blank

Choose **File → New** (Ctrl+N). Use **+ Add** in the order below. Select the name beside the fixed ID to rename a component. Confirm entries with **Apply changes** or Enter. Selecting another component, saving or running also commits valid edits. **Reset** discards the pending edit. **Undo** restores earlier committed objects or settings.

| Add | Name | Center X, Y, Z (mm) | Azimuth, elevation, roll (°) | Properties |
| --- | --- | --- | --- | --- |
| TEM₀₀ laser L | Laser | 0, 0, 0 | 0, 0, 0 | 1 W, 1064 nm, 2 mm waist, waist position 0 mm, linear reference 90° |
| Plane mirror M | Fold mirror | 100, 0, 0 | 135, 0, 180 | Radius 15 mm. Front specular 0.990 and Lambertian 0.001. Both back fractions 0 |
| Detector D1 | Science | 100, 100, 0 | −90, 0, 0 | Radius 10 mm, 16 pixels per side |
| Duplicate D1 to make D2 | Stray | 50, 0, 50 | 0, −45, 0 | Keep the radius and pixels. Move the copy before tracing |

Save (Ctrl+S) and reopen (Ctrl+O). The project stores stable IDs, display names, inputs and settings. A draft can be saved before adding the single laser. **Delete** removes the selected component. Duplicate copies the committed properties to a new ID at the same position. Separate coincident surfaces to avoid an ambiguous hit.

### Aim and inspect

- XYZ locates a surface center, a Plate midplane center or a profile's local origin at z = 0. At zero rotation, local U, V and N point along world +Y, +Z and +X. Rotate first about world +Z (azimuth), then about the resulting −U (elevation), then about N (roll, U toward V). At a vertical normal, several angle triples describe the same frame. Check U, V and N in **Inspector**. Roll sets the map axes.
- N is the laser launch direction and points out of a mirror or detector front. The mirror absorbs each face's remainder. Each face requires nonnegative fractions with sum at most one. A detector terminates both sides and records only front incidence. The waist is a 1/e² intensity radius. Positive waist position is downstream of launch. The displayed Gaussian radius is computed at launch. Linear polarization is metadata only.
- Click material or a label to select. Drag to orbit, Shift + left drag or right drag to pan, and use the wheel to zoom. **View → Frame selection** (Ctrl+F) centers the chosen part. Double-click or press **F** in the viewport to fit the bench. Use **View** for reference angles, dimensions, normals and layers. **Measure from selection** gives the distance between origins and the angle between normals. L to M and M to D1 each measure 100 mm.
- Switch off **Mounts and housings** to inspect obscured endpoints. The supports, housings, floor and guides are illustrative. The blue outline indicates selection. Red marks recorded unscattered legs and green follows a diffuse event. Gray dashed axes and dimensions are construction guides.
- Drag the splitters to resize the object list, drawing, inspector and results. **Ctrl+R** toggles the results area. For more drawing space on a compact screen, hide the results and disable **Component values**.

### Visibility and inclusion

| Action | Worker scene | Effect on current run |
| --- | --- | --- |
| **View → Hide selected drawing only** | Unchanged, including the hidden component | Keeps results. A hidden stop can still absorb. An amber notice lists hidden IDs. |
| Uncheck a stop in **Trace** | Omits that Plate or profile from the job | Clears results. The part stays editable in the list and is omitted from the drawing. Recheck or undo to restore it. |
| **Delete** | Removes the part from the project | Clears results. Undo restores the previous project. |
| Edit geometry or placement | Uses updated component data | Invalidates the earlier job, recorded paths, ledger and maps. Run again. |

Exclusions last for the current session. **Save** asks before writing the complete assembly when stops are excluded. Reopening includes every stop. **Export run** preserves the actual traced inputs. Drawing visibility and construction layers never exclude a surface from a trace.

## Trace and inspect the light

1. Choose **Settings → Chief ray**. Select D1 and press **Run Trace** (F5). The axial point launch still samples diffuse directions. The unscattered path runs L → M → D1, turns from +X to +Y at M and measures 200 mm. Select **Paths** to switch between the specular and Lambertian families.
2. Switch back to **Gaussian TEM₀₀**. Use order 15 (32,768 launches per scramble), 8 scrambles, seed 17, reflection cap 4 and 1 example per family. Run again. The isolated process reports elapsed time. **Cancel** discards the job. **Retry** resubmits the current inputs. Editing invalidates the run and its overlays. Navigation and measurement do not retrace.
3. **Overview** shows detector totals and the selected overview sensor. Choose D2 in its selector to inspect the small map and detected families. For the larger interactive map, select **D2** in the object list or the **Detectors** table. Total power is the sum of unscattered and first-scattered contributions. Hits count terminal branches across scrambles. The error bars give one standard error of the mean across independent scrambles. One scramble or no observations gives no SE. Zero spread does not exclude missed paths. Increase order and repeat with fresh scramble seeds before using a weak result.
4. **Detector map** faces the sensor with +U right and +V up. The linear color scale runs from zero to the displayed maximum for this detector and run. Switch between W per pixel and W/m². Hover for zero-based U, V, power and active area. Irradiance uses the portion of the pixel inside the disk. Changing pixels per side does not change the launch count.
5. Click a pixel to restrict **Paths** to families with detected power there. **Family power** covers the entire detector. **In pixel** gives that family's contribution to this cell. Select a row to see a retained example with event types, direction arrows and geometric length. The example's landing pixel appears under the viewport. If no example lands in the chosen cell, selecting the family suppresses the path and explains why. Setting examples to zero hides sample paths without changing any totals.
6. Choose **Ray data…** to inspect a retained branch by scramble and launch, including event coordinates, outgoing directions and branch powers. **Isolate this example** focuses on its finite segments. Escaped paths have no finite endpoint beyond their last interaction. **All rays** (Ctrl+L) restores all retained examples. It does not show all simulated branches. Selection never changes detector totals.

![Recorded L to M to D2 path through the expanding cone, the D2 sensor map and the contributing family](design/screenshots/detector-path.png)

## Compare a physical footprint

Use the technical workstation for [spatial overlap](spatial-overlap.md). Existing projects open with this measurement disabled. The receiving disk sets the physical active area. The footprint sets a separate circular region in the receiver's local plane. Choose its size and center once for the study. The science detector supplies unscattered throughput and can be the same detector.

### Windows test recipe

1. Launch the horizontal example. Open **Analysis → Footprint…** or select D2 and click **Set detector footprint…**. Enable the measurement, choose receiver D2, center U = V = 0 mm, radius 3 mm and science D1. Apply. In **Settings** choose Gaussian, order 15, eight scrambles, seed 17, reflection cap 4 and **one** example per family for the fixed regression.
2. Uncheck S1 under **Trace**, press F5, export this excluded run and choose **Capture baseline**. Recheck S1 and press F5. **Footprint** replaces the whole-detector **Compare** tab while enabled. The highlighted row gives scatter inside the footprint. Expect 32 → 15 hits and 122.07 → 57.22 nW. The paired decrease is 64.85 ± 13.45 nW with a weak baseline warning. D1 unscattered current / baseline is 1.0.
3. Select S1 and hide only its drawing. The result stays available. Pan and orbit, change detector map units, filter a pixel and isolate a retained path. Return to **Footprint** to see the same score. The amber circle uses +U right and +V up, including after detector roll. Both detector maps show all detected power. The score uses continuous scattered hits before binning, including the rim and any later specular legs.
4. Export the pair. Try U = 8, V = 4, radius 5 mm on this R11 receiver. The preview fits both circles. Dashes mark overhang. Apply, cancel a trace and retry. Expect partial coverage (about 71.13%) and a blocked comparison. Undo and retrace to recover the original pair. Repeat at 100%, 125% and 150% scaling, checking labels, pixel picks and the visible edge.
5. Save with S1 excluded and confirm the full assembly. Reopening includes S1. Open the exported excluded run separately to trace the active inputs without S1. Use **Edit footprint…** to disable or redirect the measurement before deleting either detector.

A decrease is **baseline minus current**. A positive science decrease means lost unscattered power. Errors are one standard error across independent scrambles. SE can be unavailable for a single scramble or an all-zero series, including identical paired samples. Zero hits leave power unresolved. Review weak support, clipping and interaction limits before interpreting a difference. The UI suppresses comparisons of incompatible runs and withholds decreases for truncated traces. No automatic winner, clearance certification or noise prediction follows.

The [paired helper](spatial-overlap.md) checks the instrument, footprint, clipping, solver and sampling. Only absorbers may change. The desktop also requires the same science selection. Editing pixels per side or retained example count requires retracing and a matching baseline even though neither controls the score. The [validation cases](../VALIDATION.md#desktop-spatial-overlap) keep point illumination with a thin aperture separate from Gaussian illumination with a finite bore.

## Compare a black stop

With the Gaussian result displayed, select D2 and **Capture baseline**. Add **Black circular stop** B. Its defaults put the center at (75, 0, 25) mm with angles (180°, 45°, 0°), outer radius 20 mm, open radius 2 mm and zero thickness. The rim absorbs. Positive thickness creates a finite bore. Leave the defaults and press F5.

| Synthetic result, order 15 | Baseline | With B | Comparison |
| --- | ---: | ---: | ---: |
| D1 unscattered | 0.990 W | 0.990 W | 100.000% throughput |
| D1 first scatter | 7.019 µW | 7.019 µW | No sampled change |
| D2 first scatter | 9.8381 ± 0.0336 µW | 1.5526 ± 0.0406 µW | 84.219% reduction ± 0.425 percentage points |

These are sample estimates for the stated inputs. The [higher-order reference](optical-trace.md) uses more launches. D2 has no sampled unscattered hits here, so its unscattered ratio is unresolved. A dark cell or zero sampled power cannot establish extinction.

**Compare** shows both scene hash prefixes. It requires the same source, mirrors, detectors, engine, settings and scramble schedule, with only stop changes and no power lost to interaction caps. For baseline and current replicate powers A and B in the same detector channel, throughput is `r = mean(B) / mean(A)` and scatter reduction is `1 − r`. The first-order paired SE is `sd(B − r A) / (sqrt(n) mean(A))` using sample standard deviation. The UI withholds ratios for no hits in either run or a weak denominator (baseline mean at most twice its estimated SE, a screening heuristic). One scramble gives only a point estimate.

**Power ledger** separates detected, absorbed, escaped and interaction-limited power and shows the maximum absolute balance residual across scrambles. Check the warnings for inactive backs, undersampling and truncation. This geometric model allows one scatter generation. It does not predict coherent coupling, diffraction or interferometer noise.

## Design a baffle

Start with the folded mirror **without** a stop. Run it and capture the baseline. Choose **+ Add → Design baffle…**. Keep the default cylindrical bore for the first run. For an existing stop, select its material, label or tree entry and choose **Inspector → Edit baffle…**. The ID stays fixed when you edit the name, shape or pose.

![Double bevel with a 0.5 mm land, two 1.75 mm bevels and a rotatable bore preview](baffle-editor.png)

| Bore type | What to set, in mm |
| --- | --- |
| Circular Plate stop | Bore radius and thickness. Zero thickness gives an annular sheet. **+ Add → Black circular stop** still creates it directly. |
| Cylindrical bore | One radius and positive thickness. |
| Conical bore | Independent entrance and exit radii. Use **Reverse bore** to test the opposite taper. |
| Single bevel | Bore radius, larger mouth radius, bevel length along the axis and which face opens out. |
| Double bevel | Two mouth radii and a finite central land at the bore radius. The two bevels split the remaining length equally. |
| Knife edge | Bore and mouth radii, bevel side or both faces, and a positive edge thickness. This is the axial length of the narrowest part. |
| Custom stations | Two to 256 pairs of local z and bore radius. Use for unequal bevel lengths, multiple tapers or an offset body. |

**Reading the section.** Hatched material absorbs. The aperture is open and its rim belongs to the material. Local +z follows N from the entrance (minimum z) to the exit (maximum z). These are fixed face names, even if a ray arrives from the exit side. In this example N points from M toward D2. The section labels its axial magnification. Choose **Equal scale** to judge slopes. Drag horizontally in the local 3D preview, or select **Entrance**, **Oblique** or **Exit**. Dashed rings show hidden stations. These camera controls leave the pose unchanged.

**Editing the profile.** Changing presets proposes new dimensions. To keep the current finite bore, choose **Edit as custom profile**. Select a row to highlight its mirrored points in the section. **+ Station** inserts a point halfway to the next row. From the last row it extends the body by the preceding spacing. **Remove** deletes the selected row. Use strictly increasing z and radii strictly between zero and the constant outer radius. The solver interpolates the radius linearly between rows. Invalid input clears the drawing and disables acceptance until corrected.

![Custom profile with the station at z = −1 mm and radius 1.5 mm selected](design/screenshots/editor.png)

![Placed conical baffle framed in the drawing with its two different aperture rims visible](design/screenshots/cone.png)

**Position and reversal.** The axial origin can lie outside the material. For stations at z = 50 and 54 mm, the faces lie at XYZ + 50 N and XYZ + 54 N. **Measure from selection** uses the origins when a profile is involved. Optical snapshots open as custom stations. Centered presets are unavailable while the axial limits are asymmetric about zero. **Reverse bore** reflects the station sequence about the midpoint of the two faces, preserving their z limits, the origin and the pose. Use azimuth, elevation and roll to rotate the part in the lab.

**Committing the design.** Check [visibility and inclusion](#visibility-and-inclusion) before tracing. **Cancel** discards the dialog draft. **Add baffle** or **Apply baffle** commits a change in one undo step, invalidates the previous calculation and clears stale paths, measurements and maps. Move a duplicate before tracing. **Delete** removes the selected stop from the worker scene. **Undo** restores the geometry. Press F5 after each change. Save the project to keep names, poses and stations.

The viewport projects the placed geometry and overlays a retained path in red up to the first diffuse event and green thereafter. A projected overlap does not determine contact. Only the analytical solid is used for tracing. Path width and the number of examples do not measure power.

## Folded mirror verification

Use the 1 W, 1064 nm, 2 mm waist laser and mirror above, both 16 × 16 detectors, Gaussian order 15, eight scrambles of 32,768 launches, seed 17 and a four-reflection cap. Set outer radius 20 mm, XYZ = (75, 0, 25) mm and angles (180°, 45°, 0°). Finite bodies span local z = −2 to +2 mm. Keep the same samples for all runs. For the last row, move only X to 175 mm on the cylindrical profile. The table gives means ± one sampling standard error across scrambles. All observed D2 hits were first scatter.

| Active geometry, dimensions in mm | D2 hits | D2 scattered (µW) | Total absorbed (mW) |
| --- | ---: | ---: | ---: |
| No stop | 2,579 | 9.838104 ± 0.033598 | 9.000000 |
| Plate, R2, thickness 0 | 407 | 1.552582 ± 0.040551 | 9.119755 |
| Plate, R2, thickness 4 | 364 | 1.388550 ± 0.039957 | 9.130955 |
| Cylinder, R2 | 364 | 1.388550 ± 0.039957 | 9.130955 |
| Cone, R2 → R4 | 455 | 1.735687 ± 0.038876 | 9.130608 |
| Cone, R4 → R2 | 364 | 1.388550 ± 0.039957 | 9.130955 |
| Double bevel, R4 → R2 → R4, land 0.5 | 398 | 1.518250 ± 0.033505 | 9.130825 |
| Custom (−2, 6), (−1, 1.5), (0.75, 1.5), (2, 3) | 213 | 0.812531 ± 0.028800 | 9.131531 |
| Cylinder, R2, moved to X = 175 | 2,579 | 9.838104 ± 0.033598 | 9.000000 |

Across all rows D1 unscattered power was 0.990000 W with 262,144 hits and zero observed scramble spread. D1 total was 0.990007019 W ± 28.254 nW with 263,984 hits. The 4 mm Plate and cylinder produced identical detector records. The screenshot compares the custom design to the unobstructed baseline.

![Custom stop in the folded experiment, a recorded path to D2, the measured pixel powers and paired comparison](design/screenshots/custom.png)

### Check physical participation

For the following three traces, save each project, export the run, reopen the project and run again. Compare `scene.surfaces`, `scene_sha256`, `detectors` and `accounting` in the exports. Uncheck **Trace** for B at X = 75 mm and retrace to reproduce the absent report. Recheck, trace and hide only the drawing to retain the intercepting report. The scene digest identifies serialized inputs, including IDs and the geometry representation. It does not identify sampling settings. These digests use the default example and baffle ID B.

| Worker scene | Scene SHA-256 |
| --- | --- |
| B absent from surfaces | `c5e35d7db2548a3b3519dfeed30806d47ff3fe38928bef65daf19a9b723aabae` |
| B present, cylindrical profile at X = 75 mm | `14a1e95bde4a20d059c3cabf892045f286d1d24702749c272d9c671a0f63f2cd` |
| B still present at X = 175 mm | `c29bff917026985cdf30c2b996b01fad92ccad00fba02398b2ac9877d2136956` |

At X = 75 mm the terminal family ending at B with event `absorb` carried 130.955 ± 0.096 µW over 34,329 branches. Total absorption was 9.130955 ± 0.000096 mW including the mirror. B also absorbed rays that would have missed D2. Use **Compare** for the paired D2 reduction of 85.886% ± 0.419 percentage points. At X = 175 mm no sampled branch ended at B, so there is no B family SE. The detector maps and energy ledger matched the absent run, including 9 mW total absorption with zero observed spread. This does not rule out unsampled events.

With the desktop dependencies installed, run `python -m unittest -v test_technical_view test_baffle_editor test_desktop_trace`. The tests inspect the actual queued input, compare complete reports with separately constructed headless scenes and check save, reopen and retrace for the three configurations. This checks desktop parity with the [existing absorption model](trace-profile-absorbers.md). It does not establish hardware performance.

## Save a result and replay

Use **Export run** before editing or closing. The JSON contains the solver's actual snapshot, settings, seeds, software and engine identity, maps, families, ledger and any captured baseline. **Save** stores the editable project separately. A baseline survives edits and undo in the current session until replaced or another project opens. Opening a single exported run imports its current inputs and settings only. Run again to produce fresh results. A raw scene opens with default settings.

Enabled projects add `overlap` (the public region dictionary) and `science_detector_id` together to `vaneplan.desktop-trace/1`. Disabled projects keep their original fields. Earlier strict readers reject enabled projects. The classic launcher can preserve the new inputs but its tables still describe whole detectors. Use the technical workstation for editing and spatial readout.

Each enabled export carries the unmodified forward result including `spatial_overlap` and default baffle illumination diagnostics, plus `science_detector_id`. The baseline retains its own selection. A matched pair adds `spatial_overlap_comparison` with all flags and paired replicates. An incompatible pair carries `spatial_overlap_issue` instead. A standalone headless overlap report needs the science ID added before desktop import. No detector is inferred from its name.

For an exact replay of an exported pair in the same software environment, save it as `trace-result.json` and run

```python
import json
from pathlib import Path
from optical_trace import (
    Settings, SpatialOverlap, compare_spatial_overlap, scene_from_snapshot, trace,
)

report = json.loads(Path("trace-result.json").read_text(encoding="utf-8"))
baseline = report.pop("baseline", None)
comparison = report.pop("spatial_overlap_comparison", None)
issue = report.pop("spatial_overlap_issue", None)
science = report.get("science_detector_id")
for run in (baseline, report):
    if run is None:
        continue
    channel = run.pop("science_detector_id", None)
    region = None
    if "spatial_overlap" in run:
        region = SpatialOverlap.from_dict(run["spatial_overlap"]["region"])
    replay = trace(
        scene_from_snapshot(run["scene"]), Settings(**run["settings"]),
        overlap=region, baffle_diagnostics=region is not None,
    )
    assert replay == run
    if comparison:
        assert channel == science
if comparison:
    assert compare_spatial_overlap(baseline, report, science_detector_id=science) == comparison
if issue:
    print("Comparison blocked.", issue)
```

Exact equality includes platform, engine fingerprint and dependency versions. Compare observables with suitable numerical tolerances when changing environments.
