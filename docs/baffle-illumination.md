# Surface-resolved baffle illumination diagnostics

`optical_trace.trace()` accepts an opt-in `baffle_diagnostics` argument that attributes absorbed power on each `Absorber` to its physical surface regions without altering ray transport, sampling order, detector maps, path families, or existing energy accounting.

Baffles remain **perfectly absorbing** in this milestone (`incident_w == absorbed_w`). Separate `incident_w` and `absorbed_w` fields, stable region IDs, and `material_model="perfect_absorber"` prepare the schema for future per-region material properties and scattering.

## Usage

```python
from baffle_profile import AxisymmetricProfile, ProfileBaffle
from optical_trace import Absorber, BaffleDiagnostics, Scene, Settings, trace
from optical_trace.example import experiment

base = experiment(stop=False, pixels=16)
prof = AxisymmetricProfile.double_bevel(20, 2, 4, 4, 4, land_thickness=0.5)
scene = Scene(
    base.laser,
    base.surfaces + (Absorber("B", ProfileBaffle("Stop", (75, 0, 25), prof, az=180, el=45)),),
)
settings = Settings(order=15, replicates=8, seed=17, launch="gaussian")

# Region-level accounting only (no spatial maps).
region_run = trace(scene, settings, baffle_diagnostics=True)

# Region-level accounting + optional spatial irradiance maps.
cfg = BaffleDiagnostics(
    spatial_maps=True,
    radial_bins=8,
    axial_bins=8,
    azimuth_bins=12,
    examples_per_region=1,
)
mapped_run = trace(scene, settings, baffle_diagnostics=cfg)
```

When `baffle_diagnostics` is `False` (default) or `None`, `trace()` executes the existing code path unchanged and omits all new keys. When enabled, `optical_trace.model.Settings` and `vaneplan.optical-trace/1` snapshots stay backward-compatible with existing callers and replays.

## Result schema (`vaneplan.baffle-illumination/1`)

Enabling diagnostics adds three top-level keys alongside the existing trace output:

- `baffle_illumination_schema`: `"vaneplan.baffle-illumination/1"`
- `baffle_illumination_config`: serialized `BaffleDiagnostics` (`spatial_maps`, `radial_bins`, `axial_bins`, `azimuth_bins`, `examples_per_region`)
- `absorbers`: mapping from component ID to per-absorber summary:

| Field | Meaning and units |
| --- | --- |
| `geometry_type` | `"profile"`, `"circular_plate_hollow"`, `"circular_plate_solid"`, `"circular_plate_thin"`, or `"plate_unsupported"` |
| `geometry_revision_sha256` | SHA-256 of the absorber's canonical snapshot dict, binding `region_ids` to that geometry revision |
| `surface_classification_supported` | `True` for `ProfileBaffle` and circular `Plate`s; `False` otherwise, with `unsupported_reason` |
| `incident_w`, `absorbed_w` | Mean intercepted and absorbed optical power in W across replicates (distinct from detector-specific removed contribution) |
| `replicate_w`, `standard_error_w` | Per-scramble powers (W) and `std(ddof=1) / sqrt(replicates)`, or `null` for zero power or one replicate |
| `branches` | Total intercepted branches summed over all replicates |
| `unscattered`, `first_scattered` | Sub-ledgers split by `scatter_order == 0` and `scatter_order == 1` |
| `families` | Path-family attribution terminating on `(id, "material", "absorb")` |
| `region_ids`, `regions` | Ordered stable region keys and per-region records |
| `surface_conservation_residual_w` | Per-replicate `component_replicate_w - sum(region_replicate_w)` (W) |
| `ledger_absorber_residual_w` | Per-replicate `family_absorbed_replicate_w - component_replicate_w` (W) |
| `diagnostics` | Zero-hit warning, edge/interior counts, and unsupported-geometry notes |

Each entry in `regions` records `region_id`, `kind`, `segment_index`, `has_unique_normal`, `material_model`, `surface_area_m2` (analytical m² for smooth surfaces, `0.0` for `edges`/`interior`, `null` for `unclassified`), station coordinates and `slope_dr_dz`, power blocks (`incident_w`, `absorbed_w`, `replicate_w`, `standard_error_w`, `branches`, `unscattered`, `first_scattered`, `families`), power-weighted `incidence_angle_deg` (`weighted_mean`, `min`, `max`), up to `examples_per_region` representative hits, and `spatial_map` (or `null`).

### Surface classification and normals

- **`ProfileBaffle`:** single-pass call to `baffle_profile.intersect_profile()` (zero duplicate intersection engine). Smooth hits (`NORMAL_SMOOTH`) land in `front_face`, `back_face`, `outer_wall`, or `bore_i` and retain `normal_local`, `normal_world`, and incidence angle `acos(clip(-d · n_world, -1, 1))` in degrees.
- **Circular hollow positive-thickness `Plate`:** authoritative hit distance comes from `bench.first_hit()`, while region and normal classification reuse `baffle_profile.intersect_profile()` on the matching `AxisymmetricProfile.cylinder(...)` (marking any rare grazing disagreement as `unclassified`).
- **Circular zero-thickness and solid positive-thickness `Plate`s:** post-hit boundary classification on the authoritative `bench.first_hit()` coordinates using cardinal-aware world-space transform error bounds so translated, tilted solid cylinders stay classified instead of falling into `unclassified`. Zero-thickness plates define `front_face`, `back_face`, `edges` (`outer_rim`, `bore_rim`), `interior` (coplanar hits), and `unclassified`. Solid cylinders add `outer_wall` and `front_face_outer_rim`/`back_face_outer_rim`.
- **Non-circular `Plate`s (box or elliptical unequal axes):** flagged `surface_classification_supported=False` with an explicit `unsupported_reason`. All absorbed power is accounted under `unclassified` so component and scene ledgers still close cleanly.
- **Edges and interior starts:** `NORMAL_EDGE` contacts go exclusively to `edges` (with `edge_breakdown` naming the rim or junction such as `bore_0_front_rim`, `station_1_bore_junction`, `front_face_outer_rim`, or `back_face_outer_rim`). `NORMAL_INTERIOR` contacts (starting strictly inside material, or coplanar within a thin disk) go exclusively to `interior`. Normals and incidence angles are strictly `null` when unavailable—never fabricated.
- **Representative hits and `t = 0` starts:** `examples` keeps the first `examples_per_region` encountered hits deterministically (not a random sample). For smooth contacts, `incidence_angle_deg = acos(clip(-d · n_world, -1, 1))`; a ray starting exactly on a smooth face and pointing outward (`d · n_world > 0`) still terminates at `t = 0` by the contact policy and reports an angle above `90°` (up to `180°` along the outward normal).

### Spatial illumination maps

Enabled with `BaffleDiagnostics(spatial_maps=True, ...)`. Coordinates are expressed in the component's actual local frame `p_local = (p_world - center) @ axes` (including `roll`):

- **Annular / disk faces (`local_polar`):** `(rho_mm, phi_rad)` with uniform radial edges `[r_min, r_max]` and uniform azimuthal edges `[0, 2π)`. Exact sector area is `0.5 * (r_{i+1}² - r_i²) * Δφ * 1e-6` m².
- **Cylindrical / conical walls (`local_axial_azimuth`):** `(z_mm, phi_rad)` with uniform axial edges `[z_a, z_b]` and uniform azimuthal edges `[0, 2π)`. Exact conical frustum sector area accounts for slant length `Δs = hypot(Δz, Δr)`: `0.5 * (r_lo + r_hi) * Δs * Δφ * 1e-6` m².
- **Seam and zero-area policy:** `phi` is wrapped to `[0, 2π)`; values rounding to `2π` wrap to bin `0`; an exact axis point (`rho == 0` on a solid disk face) records `phi_rad = null` in examples and maps to bin `0`. `irradiance_w_m2` is `power_w / area_m2` where `area_m2 > 0`, else `null`. Nonzero power in a zero-area bin raises `ArithmeticError`.
- **Exclusions and zero hits:** `edges`, `interior`, and `unclassified` carry zero smooth surface area and are excluded from irradiance maps (`spatial_map: null`) while remaining fully accounted in `regions`. Zero sampled power in a bin or region yields `0.0` with an explicit reminder that zero hits do not establish physical extinction.

Memory stays bounded: maps accumulate into fixed `(N_p, N_φ)` arrays via `np.bincount`, and only `examples_per_region` (0–8) hit records are retained per region.

## Verification summary

Environment: Linux x86-64 · Python 3.12.16 · NumPy 2.6.0 · SciPy 1.18.1.

### Analytical and traceability checks (`test_baffle_illumination.py`)

- **4-ray contracting-cone fixture** (`cone(10, 4, 2, 4)` at `(10, 0, 0)`, `+X` normal, `order=2`, `replicates=2`, `chief` launch, `0.25 W`/branch):
  1. Open bore (`y=0`): `D = 1.0 W`, `B = 0.0 W` (`standard_error_w=null`, zero-hit diagnostic).
  2. Front face (`y=6`): `front_face = 1.0 W` (`8` branches), hit `(8, 6, 0)`, `normal_world=(-1, 0, 0)`, incidence `0.0°`.
  3. Internal conical wall (`y=3`): enters bore (`3 < 4` at `x=8`), strikes `bore_0 = 1.0 W` at `(10, 3, 0)`, `normal_world=(-0.5, -1, 0)/√1.25`, incidence `acos(1/√5) ≈ 63.4349°`, frustum area `12π√5 × 1e-6` m².
  4. Outer miss (`y=12`): `escape = 1.0 W`, `B = 0.0 W`.
- **Additional checks:** reverse back-face hit, outer cylindrical wall hit, front bore rim, double-bevel station junctions (`station_1_bore_junction`, `station_2_bore_junction`), front and back outer rims, interior start (`t=0`), solid circular `Plate` axis hit (`rho=0`), translated/tilted solid circular `Plate` (`10³`, `10⁴`, `10⁶ mm`), thin-plate rims/back face/coplanar rays, off-center `ProfileBaffle` spatial map (`z ∈ [10, 14] mm`), rolled cardinal frame (`normal_local == normal_world @ baffle.axes`), translated/rotated baffle invariance, centered Gaussian beam on a finite annular face at one Rayleigh range (`exp(-2 r_in²/w²) - exp(-2 r_out²/w²)`), seam wrapping (`-1e-12` in last bin, `-1e-16` wrapped to bin `0`), and non-circular `box` `Plate` rejection with intact power accounting.
- **Invariance:** enabling region-only or spatial-map diagnostics produces bit-identical `detectors`, `families`, `accounting`, `diagnostics`, `scramble_seeds`, and `scene_sha256` against `baffle_diagnostics=False`.

### Folded-mirror surface power distribution

Scene from [`optical_trace.example.experiment`](../optical_trace/example.py) with stop at `(75, 0, 25)` mm, `az=180°`, `el=45°` (`order=15`, `replicates=8`, `seed=17`, `pixels=16`, Gaussian launch). Detector results match the published table in [`docs/trace-profile-absorbers.md`](trace-profile-absorbers.md) to every printed digit.

| Profile | `D2` scattered (µW) | `B` total (µW) | `front_face` (µW, mean inc.) | `bore_0` (µW, mean inc.) | `bore_1` (µW, mean inc.) | `max \|surf_res\|` (W) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Cylinder `(t=4, r=2)` | `1.3885 ± 0.0400` (`364`) | `130.9547 ± 0.0962` (`34,329`) | `130.6076 ± 0.0949` (`20.53°`) | `0.3471 ± 0.0373` (`86.11°`, `91` br) | — | `2.71e-20` |
| Expanding cone `[(-2,2),(2,4)]` | `1.7357 ± 0.0389` (`455`) | `130.6076 ± 0.0949` (`34,238`) | `130.6076 ± 0.0949` (`20.53°`) | `0.0000` (`0` br) | — | `0.0` |
| Contracting cone `[(-2,4),(2,2)]` | `1.3885 ± 0.0400` (`364`) | `130.9547 ± 0.0962` (`34,329`) | `125.2594 ± 0.0789` (`21.17°`) | `5.6953 ± 0.0769` (`58.20°`, `1,493` br) | — | `2.71e-20` |
| Double bevel (`0.5` land) | `1.5182 ± 0.0335` (`398`) | `130.8250 ± 0.1005` (`34,295`) | `125.2594 ± 0.0789` (`21.17°`) | `5.5161 ± 0.0667` (`35.94°`, `1,446` br) | `0.0496 ± 0.0141` (`85.76°`, `13` br) | `2.71e-20` |

`back_face`, `outer_wall`, and `bore_2` (double bevel) received zero sampled hits, and `max |ledger_res|` was `0.0 W` across all four runs. Note the physical distinction between **intercepted power** and **detector-specific blocked power**: flaring the bore away from mirror `M` (`Expanding cone`) moves the `0.3471 µW` (`91` grazing rays) off `bore_0` straight onto `D2`, whereas contracting the bore toward `D2` (`Contracting cone`) leaves `D2` unchanged while shifting `5.3482 µW` from `front_face` onto the conical `bore_0` at a steeper `58.20°` mean incidence angle.

**Double-bevel convergence (`replicates=8`, `seed=17`, Gaussian launch):**

| Order | `front_face` (µW) | `bore_0` (µW) | `bore_1` (µW, branches) |
| ---: | ---: | ---: | ---: |
| `12` | `124.3896 ± 0.5117` | `6.4697 ± 0.2260` | `0.0610 ± 0.0400` (`2`) |
| `14` | `125.1373 ± 0.1467` | `5.5084 ± 0.1068` | `0.0381 ± 0.0161` (`5`) |
| `15` | `125.2594 ± 0.0789` | `5.5161 ± 0.0667` | `0.0496 ± 0.0141` (`13`) |

### Runtime and memory overhead

Measured on the Double-bevel folded-mirror scene above (`order=15`, `replicates=8`, `seed=17`; 1 warm-up + 7 timed repetitions, plus `tracemalloc` peak Python allocation):

| Mode | Median (ms) | Min–Max (ms) | Peak Python alloc (MiB) |
| --- | ---: | ---: | ---: |
| `baffle_diagnostics=False` | `1969.48` | `1817.12–2083.27` | `48.32` |
| `baffle_diagnostics=True` (region only) | `2090.01` | `1948.90–2160.55` | `50.24` |
| `spatial_maps=True` (`8 × 8 × 12`) | `2059.78` | `1974.78–2088.16` | `50.26` |
| `spatial_maps=True` (`32 × 32 × 36`) | `1982.98` | `1916.50–2044.71` | `50.40` |

Observed overhead is ~`1–6%` within run-to-run variance and ~`2 MiB` peak Python memory for the double-bevel profile.

## Limitations

- Baffles remain perfectly absorbing; no per-region BRDF, reflection, or secondary ray generation is modelled yet.
- Non-circular `Plate`s (`outline="box"` or unequal ellipse/hole semi-axes) report component-level power under `unclassified` only.
- `baffle_diagnostics` is an opt-in Python API parameter on `trace()` and is not yet persisted inside `Settings` or exposed in the desktop UI.
- Spatial map bins do not compute per-bin replicate standard errors; only region- and component-level totals carry `standard_error_w`. Zero sampled hits never prove zero physical illumination.
- `optical_trace` tracks geometric power transport only (no diffraction, polarization evolution, coherent mode coupling, or readout noise).
