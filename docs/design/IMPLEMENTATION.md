# Drawing workspace handoff

1 January 2027 · Opt-in desktop follow-up on [PR #12](https://github.com/firozkhanphy/VanePlan/pull/12) at `6d3e76c9f65182adcacda4e776ad01051c4fa965`. [Drawing implementation](https://github.com/firozkhanphy/VanePlan/tree/da09964186292365b56bd69df4a9e78a2a2f2055) on `feature/technical-drawing`. The [original mockup](references/01-original-layout.webp) is the sole design reference. Everything shown by the app comes from code, editable project data or completed reports.

## Try it

In the source checkout with the desktop dependencies installed, run `python -m technical_view`. Keep the checkout intact including `docs/design/theme-tokens.json`. The default desktop entry point, wheel, numerical engines and legacy workflows are unchanged.

1. The horizontal example opens in geometry mode. Select M1 or click its label. Orbit with left drag, pan with right drag, zoom with the wheel and fit with a double click. On the focused view, arrows rotate and F fits. Use View for reference angles. Toggle annotations, mounts and normals independently. The object checks affect visibility only. Hidden stops still absorb.
2. Run Trace (F5). Select D2 to inspect an actual scattered example and the sensor. Click pixels to filter the Paths table. All paths restores the retained overview. The detailed map supports pixel inspection. In Overview, the detector chooser filters its own map and detected families. Ctrl+R toggles results.
3. For a populated horizontal comparison, select S1, delete it, trace and capture the baseline. Undo the deletion, select M1, trace again and inspect Overview and Compare. The horizontal example is synthetic and built for legibility. Its normal-incidence conventions and results come from the same model as other user projects.
4. For the existing regression use Experiment → Folded mirror. Trace, capture a baseline, add the default black stop, trace again and select Compare. See the [desktop walkthrough](../desktop-trace.md). Orbit to separate projected parts or disable mounts to inspect the ray endpoints. Edit the aperture or mirror pose and check that stale rays, map and table disappear before the next run.

## Boundaries

- The workspace extends the existing TraceWindow and reuses its project format, editor validation, job isolation, cancellation, stale checks, comparison rules, pixel filtering and export. The alternative window is source-only pending integration. No change to the format or simulation contracts.
- The display uses the current world frame in mm and local U, V and normal. Orthographic projection, depth-tested NumPy tiles, graphite outlines and a lower resolution during navigation use the existing Qt and scientific dependencies. Sampling is capped at 4.2 million display samples. Fine details, subpixel openings and hidden lines are illustrative. The display has no role in intersection, optical clearance or metrology. Mounts are schematic and may obscure a ray. Local normals identify the front. Sensor faces show W/pixel scaled to each detector peak, with a quantitative scale in Overview. The detailed detector tab has its own palette and unit switch.
- Red marks the path through specular reflections up to the first Lambertian event. Green marks subsequent legs. Gray dashed dimensions and axes are construction lines. Only recorded finite legs are drawn. The overview samples launch legs to limit overdraw. Inspect one family for its individual path. Line counts, widths and the drawn launch marker do not measure beam intensity. One scatter generation, no coherent fields. Zero sampled hits leave extinction unresolved.
- Editable catalog follows #12, including only circular Plate stops. No profile editing, imported optics, new materials or solver changes. Long values can scroll in narrow fields. Hover for full transform values. Crowded views prioritize selected annotations. Large-scene and GPU performance have yet to be evaluated.

## Evidence and next owner

Linux offscreen, Python 3.12.16, NumPy 2.3.5, SciPy 1.17.0, PySide6 Essentials 6.12.1. Use `QT_QPA_PLATFORM=offscreen` for headless checks. Run `python -m unittest -v test_technical_view` (six tests), `python -m unittest -v` (126 passed locally) and `python bench_desktop.py --smoke-test` (existing launcher). The added tests cover path colors by event, open bore picking and resizing, map area integration and immutability, transform edits and undo, cancellation, stale results and incomplete projects.

Captured geometry, selected mirror, scattered example and comparison at 1580 × 965 logical pixels and 100%. Checked smaller 1280 × 760 views with Qt scale factors 1.25 and 1.5. Both experiments used Gaussian order 15, eight scrambles, seed 17 and a four-reflection cap. Folded D2 scatter was 9.8381 to 1.5526 µW with the stop, and D1 unscattered stayed at 0.990 W. These are geometric estimates. Use Compare for paired sampling errors. Nominal token contrast ratios were 15.32 for text on panel, 8.66 for selection and 7.07 for Run Trace.

The maintainer should check real Windows input, scaling and orbit speed before promoting the view. The desktop owner can then retarget the follow-up after #12 and decide the default launcher and packaging separately. Preserve the existing editor and job contracts. Keep Antigravity's profile work independent.
