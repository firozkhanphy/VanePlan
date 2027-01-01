# Drawing workspace handoff

1 January 2027 · Opt-in desktop follow-up on [PR #12](https://github.com/firozkhanphy/VanePlan/pull/12) at `6d3e76c9f65182adcacda4e776ad01051c4fa965`. [Drawing implementation](https://github.com/firozkhanphy/VanePlan/tree/da09964186292365b56bd69df4a9e78a2a2f2055) on `feature/technical-drawing`. The [original mockup](references/01-original-layout.webp) is the sole design reference. Everything shown by the app comes from code, editable project data or completed reports.

## Try it

In the source checkout with the desktop dependencies installed, run `python -m technical_view`. Keep the checkout intact including `docs/design/theme-tokens.json`. The default desktop entry point, wheel, numerical engines and legacy workflows are unchanged.

1. The horizontal example opens in geometry mode. Select M1 or click its label. Orbit with left drag, pan with Shift + left drag or right drag, zoom with the wheel and fit with a double click. On the focused view, arrows rotate and F fits. Use View for reference angles. Toggle annotations, mounts and normals independently. View → Hide selected drawing only leaves the simulation unchanged. An amber note identifies hidden objects.
2. Run Trace (F5). Select D2 for its sensor map and hit count. Click pixels to filter the Paths table. Click a family row to isolate a retained example. If none matches the pixel, the table still reports its contribution. Ray data lists retained histories, event coordinates, directions and branch powers. Overview below the drawing or Ctrl+L restores the retained paths. The detailed map supports pixel inspection. In Overview, the detector chooser filters its own map and detected families. Ctrl+R toggles results.
3. For a populated horizontal comparison, uncheck S1 in the Trace column, trace and capture the baseline. Check S1, select M1, trace again and inspect Overview and Compare. The horizontal example is synthetic and built for legibility. Its normal-incidence conventions and results come from the same model as other user projects.
4. For the existing regression use Experiment → Folded mirror. Trace, capture a baseline, add the default black stop, trace again and select Compare. See the [desktop walkthrough](../desktop-trace.md). Orbit to separate projected parts or disable mounts to inspect the ray endpoints. Edit the aperture or mirror pose and check that stale rays, map and table disappear before the next run.

## Horizontal bench regression · 1 January 2027

PR #13 at `9873017` had a visibility checkbox that left a hidden stop in the calculation. A hidden stop could still terminate visible paths, and the renderer emphasized one example per family. The new Trace checkbox only applies to stops. It removes the stop from the worker input, invalidates the run and supports undo. The stop stays editable. This is a temporary experiment. Save keeps the full assembly and asks for confirmation during exclusions. Reopening a saved project includes all stops. Export run preserves the exact active trace inputs. The underlying project schema is unchanged.

At 1 W, 2 mm waist, 1064 nm, order 15, seed 17 and eight scrambles the horizontal example gives these full-run checks. Errors are estimated standard errors across scrambles, excluding model uncertainty.

| Active geometry | D2 hits | D2 mean ± SE (µW) | D1 total (W) |
| --- | ---: | ---: | ---: |
| S1 included or only hidden | 119 | 0.45395 ± 0.02965 | 0.98517050 |
| S1 excluded | 425 | 1.62125 ± 0.03384 | 0.98517050 |
| S1 included, M1 front diffuse set to zero | 0 | No sampled hits | 0.98516979 |

The matched reduction is 1.16730 ± 0.04383 µW. D1 is outside this stop's affected sampled paths. A separate direct integration of this specific Gaussian illumination and Lambertian transfer over the D2 disk gave 0.43871 µW with the stop and 1.59562 µW without it. It sampled 16 independent scrambled Sobol sets of 2¹⁷ points, weighting the diffuse fraction times the projected source and detector cosines times detector area divided by π times squared separation. Check both faces of the open bore and possible bypass of the outer wall.

The retained sample in scramble 1, launch 1563 reaches D2 at U13 V4 after 282.26 mm. On this bench each diffuse hit contributes 1 W × 0.001 / (32768 × 8) = 3.8147 nW to the averaged map. The peak in the included run is only three hits. No inference about speckle, coating scatter, coherent coupling or detector noise is warranted. Use full reports for statistics. The overview keeps up to eight examples per family in this fixture and omits the unbounded portions of escaped rays.

## Boundaries

- The workspace extends the existing TraceWindow and reuses its project format, editor validation, job isolation, cancellation, stale checks, comparison rules, pixel filtering and export. The alternative window is source-only pending integration. No change to the format or simulation contracts.
- The display uses the current world frame in mm and local U, V and normal. Orthographic projection, depth-tested NumPy tiles, graphite outlines and a lower resolution during navigation use the existing Qt and scientific dependencies. Sampling is capped at 4.2 million display samples. Fine details, subpixel openings and hidden lines are illustrative. The display has no role in intersection, optical clearance or metrology. Mounts are schematic and may obscure a ray. Local normals identify the front. Sensor faces show W/pixel scaled to each detector peak, with a quantitative scale in Overview. The detailed detector tab has its own palette and unit switch.
- Red marks the path through specular reflections up to the first Lambertian event. Green marks subsequent legs. Gray dashed dimensions and axes are construction lines. Only recorded finite legs are drawn. The overview draws the incoming parent of each retained scatter and deduplicates shared legs. Escapes have no finite endpoint. No family gets extra emphasis by index. Line counts, widths and the drawn launch marker do not measure beam intensity. One scatter generation, no coherent fields. Zero sampled hits leave extinction unresolved.
- Editable catalog follows #12, including only circular Plate stops. No profile editing, imported optics, new materials or solver changes. Long values can scroll in narrow fields. Hover for full transform values. Crowded views prioritize selected annotations. Large-scene and GPU performance have yet to be evaluated.

## Evidence and next owner

Linux offscreen, Python 3.12.16, NumPy 2.3.5, SciPy 1.17.0, PySide6 Essentials 6.12.1. Use `QT_QPA_PLATFORM=offscreen` for headless checks. Run `python -m unittest -v test_technical_view`, `python -m unittest -v` and `python bench_desktop.py --smoke-test` (existing launcher). The added tests cover path colors by event, open bore picking and resizing, map area integration and immutability, transform edits and undo, cancellation, stale results and incomplete projects.

Captured geometry, selected mirror, scattered example and comparison at 1580 × 965 logical pixels and 100%. Checked smaller 1280 × 760 views with Qt scale factors 1.25 and 1.5. Both experiments used Gaussian order 15, eight scrambles, seed 17 and a four-reflection cap. Folded D2 scatter was 9.8381 to 1.5526 µW with the stop, and D1 unscattered stayed at 0.990 W. These are geometric estimates. Use Compare for paired sampling errors. Nominal token contrast ratios were 15.32 for text on panel, 8.66 for selection and 7.07 for Run Trace.

The maintainer should check real Windows input, scaling and orbit speed before promoting the view. The desktop owner can then retarget the follow-up after #12 and decide the default launcher and packaging separately. Preserve the existing editor and job contracts. Keep Antigravity's profile work independent.
