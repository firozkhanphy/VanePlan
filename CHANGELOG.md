# VanePlan development history

## 0.3.0 · 2026-12-28

- Added a native Qt bench editor, a Windows launcher, an orthographic 3D view and a headless `vaneplan-bench` command.
- Added user-defined Gaussian legs, ideal displaced return generation, and continuous clearance bounds around finite tilted plates.
- Added circular, elliptical and rectangular openings, solids, local orientation controls and equal-area shape comparisons.
- Added direct Lambertian transfer from specified patches to finite receivers with nearest-obstruction accounting.
- Added editable scene JSON, fixed tube layout import, report export, sweep CSV and a reproducible eight-scene study.
- Added Linux numerical checks for the new model and a Windows job for the launcher, desktop tests and installed CLI. Existing tube and path workflows remain available.

## 0.2.0 · 2026-12-27

- Added beam-tube sizing for a circular Gaussian, including beam walk, radius rounding, finite vane thickness and tolerances.
- Added analytical common-wall intervals, a conservative visibility bound and a discrete position search with keep-outs and spacing.
- Added a standalone offline workspace, fixed-layout checks, an example scatter path, pointing headroom, local JSON interchange, CSV, DXF and print output.
- Added the vaneplan-beam command and numerical regression tests. The original vaneplan command and ray CSV formats remain available.

## 0.1.0 · 2026-12-25

- Introduced weighted ray interception, a specular cylinder benchmark, path conversion and independent validation.

## Development priorities

1. Add finite plane mirrors and automatic folded paths, then model illumination of the baffle surfaces themselves. Include mechanical tolerance scenarios, housing intersections, bevels and conical profiles.
2. Add material-dependent scatter and specular reflections, compare with measured BRDF and publish independent validation cases.
3. Propagate sampled complex fields through apertures. Check sampling convergence and receiver mode overlap before estimating coherent leakage.
4. Package a self-contained Windows distribution after checking dependencies, licensing and release integrity.

The desktop bench in 0.3 covers free-space clearance and direct diffuse transfer from prescribed sources. These further capabilities remain proposed.
