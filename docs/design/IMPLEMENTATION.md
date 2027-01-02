# Technical optical workstation

**2 January 2027 · [PR #13](https://github.com/firozkhanphy/VanePlan/pull/13) under review.** Codex continued the coordinator's [drawing and trace controls at d3a9ae2](https://github.com/firozkhanphy/VanePlan/tree/d3a9ae25f1fcc80a5cb588a79c990ad2e86e2c64) on the same branch. The branch first incorporated [main at fc54b75](https://github.com/firozkhanphy/VanePlan/tree/fc54b75a40eaec2f3b41435237c6db6a1fc1f28e), including the editor from #15. [Integration checkpoint 571f355](https://github.com/firozkhanphy/VanePlan/tree/571f35597767bff1c940195c2da91d55bc8b9a92) includes the workstation and acceptance tests. The branch then incorporated [main at 48d2f4b](https://github.com/firozkhanphy/VanePlan/tree/48d2f4b98f03fb40a37f87b3037a50dfd3d5ab70) with #17, #18 and #14. The [combined CI runs](https://github.com/firozkhanphy/VanePlan/pull/13/checks) also exercise those upstream additions. The original [visual reference](references/01-original-layout.webp) is unchanged. No release has been made.

## Try it

Run `Start-VanePlan.cmd` from source on Windows or install `python -m pip install ".[desktop]"` and run `vaneplan-desktop`. The module command `python -m technical_view` uses the same launcher. Append `--classic` for the previous optical window. The technical workstation opens on a synthetic horizontal experiment with an existing Plate S1. Both windows retain the prescribed and clearance tools.

1. Press F5, select D2 and inspect the map. In **Paths**, select a family to isolate a retained history. **Ray data…** gives coordinates, directions and branch weights. **All rays** (Ctrl+L) restores the retained histories. **Ctrl+R** toggles the results. Only finite legs of retained records appear. An unrepresented pixel has no matching example to isolate.
2. Select S1. **View → Hide selected drawing only** leaves the worker scene and results unchanged. Show it again and uncheck **Trace** to remove S1 from the calculation. Run and capture the baseline. Recheck S1, run, choose **Overview** and set its detector selector to D2. **Compare** gives the paired result and uncertainty. Save writes the complete assembly with confirmation for exclusions. Export records the actual active inputs.
3. Choose **Experiment → Folded mirror**. Run and capture the baseline. **+ Add → Design baffle…** opens the default cylinder. Apply it, trace again, then edit B through **Inspector → Edit baffle…**. Test a cone in both directions, a bevel with a finite land and a custom profile. See the [complete recipe](../desktop-trace.md#folded-mirror-verification).
4. Left drag orbits, Shift + left drag or right drag pans and the wheel zooms. **View → Frame selection** (Ctrl+F) centers a part, keeping other objects available for depth inspection. Double-click or F fits the bench. Switch off mounts to inspect occluded endpoints. Toggle normals, dimensions, annotations and values in View.

### Running application

Qt offscreen captures on Linux, 1580 × 965 logical pixels at 100%, editor 1140 × 665. Repeated the populated workflow at 1280 × 760 with Qt scale factors 1.25 and 1.5. The links show actual traced measurements, editable geometry and procedural drawings.

[Horizontal comparison](screenshots/workstation.png) · [Editor and section](screenshots/editor.png) · [Cone close-up](screenshots/cone.png) · [Custom profile comparison](screenshots/custom.png) · [Isolated recorded path and D2 map](screenshots/detector-path.png)

## Folded mirror acceptance

1 W Gaussian launch, waist radius 2 mm at launch, 1064 nm, order 15, eight scrambles of 32,768 launches, seed 17, four reflections maximum, 16 × 16 sensors. Use the same settings for each run. Profile B is a perfectly absorbing R20 mm body at (75, 0, 25) mm with azimuth 180°, elevation 45° and roll 0°. Local z spans −2 to +2 mm. All D2 detections in this experiment followed one scatter. Uncertainties are one standard error across scrambles.

| Active B | Scene SHA-256 prefix | D2 hits | D2 scatter (µW) |
| --- | --- | ---: | ---: |
| Absent, excluded or deleted | c5e35d7d | 2,579 | 9.838104 ± 0.033598 |
| Cylinder R2, visible or hidden | 14a1e95b | 364 | 1.388550 ± 0.039957 |
| Same cylinder, X = 175 mm | c29bff91 | 2,579 | 9.838104 ± 0.033598 |
| Expanding cone R2 → R4 | df142494 | 455 | 1.735687 ± 0.038876 |
| Reversed cone R4 → R2 | 7d572b9c | 364 | 1.388550 ± 0.039957 |
| Double bevel R4 → R2 → R4, land 0.5 mm | 50079461 | 398 | 1.518250 ± 0.033505 |
| Custom four-station bore | a4b8b204 | 213 | 0.812531 ± 0.028800 |

D1 unscattered power stayed at 0.990000 W with 262,144 hits and zero observed replicate spread. The cylinder absorbed 130.955 ± 0.096 µW across 34,329 branches. Moving it clear left the detector records and ledger equal to the absent case. The [full digests and custom station coordinates](../desktop-trace.md#check-physical-participation) make these cases reproducible. Zero observed hits do not prove extinction. These geometric powers do not predict diffraction, coherent coupling or noise.

`test_technical_view.DrawingBaffles` drives the real modal editor and worker. It compares submitted scenes and complete reports with separately constructed headless inputs, checks the recorded segment endpoints against the worker events, rejects late replies and reopens the custom project and report. It also checks occlusion and picking through the bore. An independent test projects a grid of sightlines at seven profiles from four directions and compares the rendering depth samples against analytical first contact. The production renderer never calls that solver.

## Horizontal bench regression · 1 January 2027

PR #13 at `9873017` had a visibility checkbox that left a hidden stop in the calculation. A hidden stop could still terminate visible paths, and the renderer emphasized one example per family. The new Trace checkbox only applies to stops. It removes the stop from the worker input, invalidates the run and supports undo. The stop stays editable. The exclusion lasts for the current session. Save keeps the full assembly and asks for confirmation during exclusions. Reopening a saved project includes all stops. Export run preserves the exact active trace inputs. The underlying project schema is unchanged.

At 1 W, 2 mm waist, 1064 nm, order 15, seed 17 and eight scrambles the horizontal example gives these full-run checks. Errors are estimated standard errors across scrambles, excluding model uncertainty.

| Active geometry | D2 hits | D2 mean ± SE (µW) | D1 total (W) |
| --- | ---: | ---: | ---: |
| S1 included or only hidden | 119 | 0.45395 ± 0.02965 | 0.98517050 |
| S1 excluded | 425 | 1.62125 ± 0.03384 | 0.98517050 |
| S1 included, M1 front diffuse set to zero | 0 | No sampled hits | 0.98516979 |

The matched reduction is 1.16730 ± 0.04383 µW. D1 is outside this stop's affected sampled paths. A separate direct integration of this specific Gaussian illumination and Lambertian transfer over the D2 disk gave 0.43871 µW with the stop and 1.59562 µW without it. It sampled 16 independent scrambled Sobol sets of 2¹⁷ points, weighting the diffuse fraction times the projected source and detector cosines times detector area divided by π times squared separation. Check both faces of the open bore and possible bypass of the outer wall.

The retained sample in scramble 1, launch 1563 reaches D2 at U13 V4 after 282.26 mm. On this bench each diffuse hit contributes 1 W × 0.001 / (32768 × 8) = 3.8147 nW to the averaged map. The peak in the included run is only three hits. No inference about speckle, coating scatter, coherent coupling or detector noise is warranted. Use full reports for statistics. The overview keeps up to eight examples per family in this fixture and omits the unbounded portions of escaped rays.

## Implementation boundaries

- `Workbench` subclasses the existing optical window. `BaffleEditor`, `TraceProject`, worker, map, comparison and history remain shared. `StopTrial.job()` omits excluded absorbers. Visibility, pan, framing, mounts and other layers are drawing state only. The optional profile preset label never reaches the worker.
- The annular face is placed at the actual near station. Along each sightline the projected position and bore radius vary linearly between stations. A segment inside both disks stays in their convex frustum. The first disk the sightline leaves identifies the visible wall. Depth and object ID buffers handle occlusion. Small apertures and thin lands can be subpixel. Use the section and station values for inspection. Labels and optional mounts anchor to the placed body. Measurement and axis origins remain at local z = 0, including for off-centre profiles.
- Red lines follow unscattered and specular legs. Green starts at the recorded Lambertian event. Shared legs are deduplicated. Drawing widths do not measure beam intensity. Detector faces show W/pixel scaled to each detector peak, with a quantitative scale in Overview. The detailed sensor tab offers density and pixel filtering.
- Qt uses the original CPU renderer with a 4.2 million display sample cap. The profile identified repeated path preparation, depth comparisons and grid drawing as significant costs. The viewport caches the active retained segment set, projects the visible grid in batches and tests line depths in bounded groups. It detects silhouettes on neighboring pixels without wrapping opposite edges. During motion the coarser view omits fine construction details and arrows on the multi-path overview. Selected paths retain arrows. The 110 ms settle timer requests the detailed view after motion.

## Navigation measurements

Run `python -m tools.drawing_performance` with `QT_QPA_PLATFORM=offscreen`, `OPENBLAS_NUM_THREADS=1` and `OMP_NUM_THREADS=1`. For the earlier implementation, point `PYTHONPATH` at a separate checkout of d3a9ae2 and invoke this same script by absolute path from outside either checkout. Check the printed implementation path. Use `--save samples.json` for raw times or `--profile` for a separate instrumented run.

The benchmark traces the horizontal experiment, keeps all 56 retained histories, selects M1 and paints at 1000 × 540 logical pixels and 100% scale. Each gesture uses 12 warm-up frames followed by 360 synchronous Qt events and paints. Orbit follows a sinusoidal drag, pan follows the same right-drag and wheel zoom alternates six steps each way. A separate 12-paint series measures detailed redraw after navigation, excluding the settle delay. Values in the table are **median / 95th percentile in ms**. They measure CPU-side event dispatch through paint, excluding trace time, OS input queuing, physical display refresh and Windows compositor latency.

| Platform and revision | Orbit | Pan | Zoom | Detailed redraw |
| --- | ---: | ---: | ---: | ---: |
| Linux d3a9ae2 | 42.95 / 96.96 | 46.98 / 67.84 | 40.97 / 57.63 | 240.67 / 276.41 |
| Linux integrated | 20.69 / 33.72 | 18.19 / 32.85 | 19.73 / 34.92 | 159.22 / 196.06 |
| Windows d3a9ae2 | 25.25 / 52.52 | 28.61 / 30.99 | 27.88 / 30.70 | 178.66 / 184.23 |
| Windows integrated | 9.02 / 13.21 | 10.93 / 12.29 | 11.25 / 12.70 | 114.89 / 116.67 |

## Verification and next owner

Checkpoint 571f355 on Linux x86-64, AMD EPYC 9V74, Python 3.12.14, NumPy 2.3.5, SciPy 1.17.0, PySide6 Essentials 6.12.1. With Qt offscreen, `python -m unittest -v` passed 146 tests without skips. Both launch modes passed `python bench_desktop.py --smoke-test` and the installed equivalent outside the checkout. Use `python -m unittest -v test_technical_view test_desktop_trace test_baffle_editor` for focused checks.

[Windows CI at 571f355](https://github.com/firozkhanphy/VanePlan/actions/runs/53285809774/job/165018880187) ran both camera tracks on the same AMD EPYC 9V74 runner with Python 3.12.10, NumPy 2.6.0, SciPy 1.18.1 and PySide6 6.12.1. The log identifies the loaded viewport for each run. All 146 tests passed at 100% and all four `test_technical_view.DrawingBaffles` tests passed again at each of `QT_SCALE_FACTOR=1.25` and `1.5`. All three used Qt offscreen. The timing comparison was a one-time CI experiment. The reproducible script remains in `tools/` and routine Windows checks cover both installed launch modes.

The maintainer should orbit, pan, zoom and select a small bore on the target Windows hardware, inspect high-DPI labels and verify the full folded example before accepting the branch. Crowded views prioritize selected annotations. Offscreen checks cannot establish hands-on usability. Keep the classic window available during evaluation. The workstation adds no transport or material changes. The upstream [illumination](../baffle-illumination.md) and [coherent return](../coherent-return.md) APIs remain headless.
