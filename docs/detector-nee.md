# Detector-directed scattered-light estimation (NEE)

`optical_trace.estimate_direct_scatter()` provides an opt-in, headless next-event estimator (NEE) for direct single-scatter Lambertian transfer onto finite circular detectors. It complements—and never modifies or replaces—the forward tracer [`optical_trace.trace()`](../optical_trace/__init__.py).

## Separation from the physical ledger

Every result is tagged `"estimator_schema": "vaneplan.detector-nee/1"` and `"counts_as_physical_ledger": false`:

- **No double-counting:** estimator contributions are statistical expectations for direct single-scatter paths only. They are never added to `trace()` detected powers, physical ray branches, `families`, or energy-ledger sinks.
- **No fabricated ancestry:** `trace()` remains the authoritative source for unscattered (`scatter_order == 0`) power, physical ray trajectories, and closed energy conservation.
- **Supported path class:** `L -> [<= max_specular specular reflections]* -> lambertian -> Detector (direct line of sight)`.
- **Explicitly unsupported paths:**
  - Unscattered / purely specular paths (`scatter_order == 0`); read from `trace()`.
  - Specular reflections after scattering (e.g. `L -> diffuse -> specular -> D`).
  - Multi-scatter paths (`scatter_order >= 2`).
  - Scattering from `Absorber` / `Plate` / `ProfileBaffle` faces (currently perfectly absorbing).

## Method and sampling

At each illuminated `Mirror` face with `face.diffuse > 0` (reached before any diffuse scatter, up to `settings.max_specular` specular bounces), the estimator samples `M = samples_per_hit` (power of two in `[1, 64]`) uniform-area points on each circular `Detector` disk:

```text
r = R * sqrt(u1),  theta = 2*pi * u2,  pdf_A = 1 / A_det,  A_det = pi * R^2
```

For scattering point `p_s`, outward face normal `n_s`, detector point `p_d`, detector front normal `n_d`, displacement `v = p_d - p_s`, distance `L = ||v||`, unit direction `w = v / L`, `cos_s = n_s · w`, and `cos_d = -n_d · w`:

```text
W = (P_inc * diffuse / M) * (1 / pi) * cos_s * cos_d * A_det / L^2 * V(p_s, p_d)
  = (P_inc * diffuse / M) * R^2 * cos_s * cos_d / L^2 * V(p_s, p_d)
```

where `BRDF = diffuse / pi` (sr⁻¹), contributions with `cos_s <= 0` or `cos_d <= 0` are zero, and `V(p_s, p_d)` tests the finite segment `[p_s, p_d]` against all other scene surfaces:

- `Absorber` (`Plate` or `ProfileBaffle`): exact `bench.first_hit(occ.plate, p_s, p_d)` on the finite closed segment `[p_s, p_d]`, respecting finite thickness, aperture rims, conical/beveled bores, and start/end-in-material rules.
- `Mirror` or other `Detector`: zero-thickness disk check (`_disk`); other detectors block from either side. Unresolved coincident contacts raise `ValueError`.

### Independent, decorrelated random streams

- Forward launch draws use `SeedSequence(settings.seed).spawn(replicates)` (matching `trace()` for paired comparisons).
- Detector-area draws use a separate domain-tagged `SeedSequence([est_seed, 0x4E4545, detector_id])` spawned per replicate and scattering face (`(detector_id, mirror_id, side, specular_depth)`), so even setting `estimator.seed == settings.seed` keeps streams statistically independent.
- **Block-permuted scrambled Sobol:** an initial prototype using two separate `Sobol` generators indexed by the same `launch_ids` exhibited `even-odd` half correlation `1.0` between launch coordinate `0` and detector radius `u1`, freezing per-replicate bias as `N` grew. Permuting the `samples_per_hit` dyadic blocks with an independent PCG64 seed from the same `SeedSequence` breaks that index correlation (observed `0.039`) while preserving full 2D Sobol stratification over the detector disk.

## Usage

```python
from baffle_profile import AxisymmetricProfile, ProfileBaffle
from optical_trace import (
    Absorber,
    DetectorEstimatorSettings,
    Scene,
    Settings,
    compare_estimators,
    estimate_direct_scatter,
)
from optical_trace.example import experiment

base = experiment(stop=False, pixels=16)
cyl = ProfileBaffle("Cyl", (75, 0, 25), AxisymmetricProfile.cylinder(20, 2, 4), az=180, el=45)
scene = Scene(base.laser, base.surfaces + (Absorber("B", cyl),))
settings = Settings(order=14, replicates=8, seed=17, launch="gaussian")
nee_cfg = DetectorEstimatorSettings(samples_per_hit=1, seed=2027)

est = estimate_direct_scatter(scene, settings, estimator=nee_cfg)
print(est["detectors"]["D2"]["power_w"] * 1e6, est["detectors"]["D2"]["standard_error_w"] * 1e6)

cmp = compare_estimators(scene, settings, estimator=nee_cfg)
print(cmp["comparison"]["D2"]["fom_ratio_vs_forward"])
```

## Validation and benchmarks

Environment: Linux x86-64 · Python 3.12.16 · NumPy 2.6.0 · SciPy 1.18.1.

### Point-source (`chief`) analytical references (`order=14`, `replicates=8`, `seed=17`, `D2`)

| Case | Reference (µW) | NEE (µW) | Diff (µW) | Visible conn. |
| --- | ---: | ---: | ---: | ---: |
| No baffle | `9.803922` | `9.803922 ± 0.000001` | `+0.000000` | `131,072` |
| Thin `Plate` (`t=0, r=2`) | `1.594896` | `1.594784 ± 0.000102` | `-0.000112` | `20,970` |
| Cylinder `ProfileBaffle` (`t=4, r=2`) | `1.429162` | `1.429258 ± 0.000114` | `+0.000096` | `18,787` |

### Extended Gaussian convergence & efficiency (`replicates=8`, `seed=17`, `D2`)

Variance reduction factor `VRF = (SE_fwd / SE_nee)²`. Efficiency figure of merit `FOM = (SE_fwd² · t_fwd) / (SE_nee² · t_nee)` measures variance reduction per unit wall-clock runtime.

| Case (ref) | Order | Forward (µW, hits, ms) | NEE (µW, vis, ms) | VRF | FOM | Paired `z` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| No baffle (`9.807610 µW`) | `10` | `10.2539 ± 0.4883` (`84`, `49.3`) | `9.8065 ± 0.0004` (`8,192`, `70.1`) | `1.40e6` | `9.83e5` | `-0.92` |
| No baffle (`9.807610 µW`) | `12` | `10.1318 ± 0.1459` (`332`, `96.1`) | `9.8075 ± 0.0004` (`32,768`, `122.0`) | `1.62e5` | `1.28e5` | `-2.22` |
| No baffle (`9.807610 µW`) | `14` | `9.9106 ± 0.0944` (`1,299`, `276.5`) | `9.8074 ± 0.0001` (`131,072`, `364.7`) | `4.16e5` | `3.15e5` | `-1.09` |
| No baffle (`9.807610 µW`) | `15` | `9.8381 ± 0.0336` (`2,579`, `614.7`) | `9.8075 ± 0.0001` (`262,144`, `990.0`) | `7.19e4` | `4.46e4` | `-0.91` |
| Thin `Plate` (`1.597408 µW`) | `10` | `1.3428 ± 0.4101` (`11`, `79.2`) | `1.6189 ± 0.0180` (`1,326`, `106.2`) | `517` | `385` | `+0.67` |
| Thin `Plate` (`1.597408 µW`) | `12` | `1.3733 ± 0.1379` (`45`, `173.5`) | `1.5944 ± 0.0106` (`5,237`, `230.5`) | `170` | `128` | `+1.56` |
| Thin `Plate` (`1.597408 µW`) | `14` | `1.5793 ± 0.0243` (`207`, `718.4`) | `1.5990 ± 0.0059` (`21,020`, `919.3`) | `16.8` | `13.1` | `+0.94` |
| Thin `Plate` (`1.597408 µW`) | `15` | `1.5526 ± 0.0406` (`407`, `1510.5`) | `1.5956 ± 0.0057` (`41,921`, `2020.6`) | `50.8` | `38.0` | `+1.03` |
| Cylinder `t=4` (`~1.4288 µW`) | `10` | `1.3428 ± 0.4101` (`11`, `139.2`) | `1.4460 ± 0.0128` (`1,186`, `161.2`) | `1,030` | `889` | `+0.25` |
| Cylinder `t=4` (`~1.4288 µW`) | `12` | `1.1597 ± 0.1284` (`38`, `225.7`) | `1.4351 ± 0.0088` (`4,712`, `334.3`) | `213` | `144` | `+2.14` |
| Cylinder `t=4` (`~1.4288 µW`) | `14` | `1.4114 ± 0.0468` (`185`, `1013.2`) | `1.4303 ± 0.0056` (`18,796`, `1641.5`) | `69.5` | `42.9` | `+0.39` |
| Cylinder `t=4` (`~1.4288 µW`) | `15` | `1.3885 ± 0.0400` (`364`, `2659.8`) | `1.4243 ± 0.0034` (`37,408`, `2466.4`) | `135` | `146` | `+0.89` |

Fresh-seed verification (`seed=91`, `estimator.seed=2027`, `order=15`, `replicates=8`):
- No baffle: `9.807792 ± 0.000133 µW` (ref `9.807610 µW`)
- Thin `Plate`: `1.598631 ± 0.002918 µW` (ref `1.597408 µW`)
- Cylinder `t=4`: `1.430766 ± 0.001878 µW` (ref `~1.4288 µW`; `seed=17, samples_per_hit=4` gave `1.430190 ± 0.001756 µW`)

Additional scenarios covered in [`test_detector_nee.py`](../test_detector_nee.py):
- **Weak transmission** (`R = 0.2 mm` at `500 mm`, exact `159.999974 pW`): forward sampled `0` hits (`0.0 pW`), NEE recovered `159.999974 ± 0.000000 pW` (`65,536` visible connections at `order=13`).
- **Partially obscured half-plane detector** (`y >= 0` blocked, exact `29.411765 µW`): NEE recovered `29.411765 ± 0.000000 µW` with zero power in blocked pixel columns `4..7` and all power in columns `0..3`.
- **Fully blocked, back-facing, intervening `Mirror`, intervening `Detector`, coincident surface, multi-specular-before-scatter, `max_specular=0`, `laser.power_w=0`, reorder invariance, and `Plate`/`ProfileBaffle` equivalence.**

## Limitations

- Single-scatter direct line-of-sight only; excludes `diffuse -> specular -> D`, multi-scatter (`scatter_order >= 2`), and scattering from baffle material.
- Uniform detector-area sampling can still be inefficient when a very small aperture blocks most of the detector face (no aperture importance sampling yet). Zero sampled visible connections never establish physical extinction.
- Spatial pixel maps do not carry per-pixel replicate standard errors.
- Not yet wired into the desktop workbench UI; `optical_trace.trace()` remains the default forward reference.
