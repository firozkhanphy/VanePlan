# VanePlan development history

## 0.2.0 · 2026-12-27

- Added beam-tube sizing for a circular Gaussian, including beam walk, radius rounding, finite vane thickness and tolerances.
- Added analytical common-wall intervals, a conservative visibility bound and a discrete position search with keep-outs and spacing.
- Added a standalone offline workspace, fixed-layout checks, an example scatter path, pointing headroom, local JSON interchange, CSV, DXF and print output.
- Added the vaneplan-beam command and numerical regression tests. The original vaneplan command and ray CSV formats remain available.

## 0.1.0 · 2026-12-25

- Introduced weighted ray interception, a specular cylinder benchmark, path conversion and independent validation.

## Development priorities

1. Compare two or more beam paths and alignment states in a single mechanical layout. Add decentered visibility regions and station-specific mechanical constraints.
2. Propagate a sampled complex field through the selected apertures. Check free propagation, sampling convergence and mode overlap against analytical limits before reporting coherent leakage.
3. Add weighted sources, edge geometry, measured BRDF and multiple reflections. Compare results with a second optical code and published or authorized laboratory data.

These are proposed directions. Version 0.2 covers clearance and geometric screening.
