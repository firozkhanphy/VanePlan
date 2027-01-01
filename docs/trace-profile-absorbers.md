# Tracing absorbing profile baffles

`optical_trace.model.Absorber` now accepts an enabled `baffle_profile.ProfileBaffle` alongside an enabled `bench.Plate`. Profile baffles act as perfectly absorbing solid obstacles using the analytic `bench.first_hit` dispatch (`baffle_profile.profile_first_hit`), preserving closed-material, open-bore, rim, tangent and start-in-material semantics without duplicating intersection code or reading display meshes.

No reflection, BRDF scattering, secondary rays or desktop editing are included in this integration.

## Snapshot format and compatibility

- **Existing `Plate` scenes** serialize identically to PR #10 (`{"kind": "Absorber", "id": "...", "plate": {...}}`) with no extra keys, unchanged `scene_sha256`, and full replay compatibility.
- **Opt-in `ProfileBaffle` scenes** use an explicit geometry discriminator and reuse `ProfileBaffle.to_dict()` / `ProfileBaffle.from_dict()` verbatim:

  ```json
  {
    "kind": "Absorber",
    "id": "B",
    "geometry": "profile",
    "baffle": {
      "name": "Stop",
      "center": [75.0, 0.0, 25.0],
      "az": 180.0,
      "el": 45.0,
      "roll": 0.0,
      "enabled": true,
      "profile": {
        "schema": "vaneplan.profile/1",
        "outer_radius": 20.0,
        "stations": [[-2.0, 2.0], [2.0, 4.0]]
      }
    }
  }
  ```

- Legacy PR #10 readers fail visibly on profile absorbers because the `"plate"` field is absent; `vaneplan.bench/2` files remain rejected by `scene_from_snapshot()` and are never reinterpreted as optical trace projects.
- `optical_trace._revision()` now hashes `baffle_profile.py` alongside `bench.py` and the `optical_trace` modules. `scene_sha256` depends solely on the scene snapshot, so a `Plate` scene and an equivalent `ProfileBaffle` cylinder have distinct `scene_sha256` digests while sharing the same `engine_sha256`.

## Bounding segment convention

For any `ProfileBaffle`, `Absorber.distance_mm(origins, directions)` computes a bounding sphere radius around the component origin:

```text
bound_r = hypot(profile.outer_radius, max(abs(profile.z_min), abs(profile.z_max)))
reach   = ||origins - center|| + 2 * bound_r
```

Using `max(|z_min|, |z_max|)` rather than `thickness / 2` guarantees that off-center profiles (for example stations at `z ∈ [50, 54]` mm) are completely covered by the finite closed segment passed to `bench.first_hit`. Hits return physical travel in mm and terminate the branch once at `("B", "material", "absorb")`.

## Reproducible comparison

Folded-mirror scene from [`optical_trace.example.experiment`](../optical_trace/example.py) with the stop centered at `(75, 0, 25)` mm, `az=180°`, `el=45°` (local `+z` points away from mirror `M` toward `D2`, so `z = -2` is closer to `M` and `z = +2` is closer to `D2`). All designs share identical Sobol launch scrambles (`order=15`, `32,768` launches per replicate, `replicates=8`, `seed=17`, `pixels=16`, Gaussian launch).

```sh
python -c "
import math, numpy as np
from baffle_profile import AxisymmetricProfile, ProfileBaffle
from optical_trace import Absorber, Scene, Settings, trace
from optical_trace.example import experiment

base = experiment(False, pixels=16)
settings = Settings(order=15, replicates=8, seed=17, launch='gaussian')
for label, prof in [
    ('Cylinder (t=4, r=2)', AxisymmetricProfile.cylinder(20, 2, 4)),
    ('Cone [(-2,2),(2,4)]', AxisymmetricProfile.cone(20, 2, 4, 4)),
    ('Cone [(-2,4),(2,2)]', AxisymmetricProfile.cone(20, 4, 2, 4)),
    ('Double bevel (0.5 land)', AxisymmetricProfile.double_bevel(20, 2, 4, 4, 4, land_thickness=0.5)),
]:
    baf = ProfileBaffle('Stop', (75, 0, 25), prof, az=180, el=45)
    r = trace(Scene(base.laser, base.surfaces + (Absorber('B', baf),)), settings)
    d2 = r['detectors']['D2']['by_scatter_order'][1]
    print(f'{label:24s} D2={d2[\"power_w\"]*1e6:.4f} +/- {d2[\"standard_error_w\"]*1e6:.4f} uW ({d2[\"hits\"]} hits)')
"
```

Observed results (Linux x86-64, Python 3.12.16, NumPy 2.6.0, SciPy 1.18.1):

| Design | `D1` unscattered (W) | `D2` scattered (µW) | `D2` hits | Absorbed (mW) | Reduction vs no stop | Paired Δ`D2` vs Cylinder (µW) | Point limit (µW) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| No stop | `0.990000` | `9.8381 ± 0.0336` | `2579` | `9.000000` | — | — | `9.803922` |
| Thin `Plate` (`t=0, r=2`) | `0.990000` | `1.5526 ± 0.0406` | `407` | `9.119755` | `84.219% ± 0.425%` | — | `1.594896` |
| Finite `Plate` (`t=4, r=2`) | `0.990000` | `1.3885 ± 0.0400` | `364` | `9.130955` | `85.886% ± 0.419%` | `0.0000` | `1.429162` |
| `Cylinder(20, 2, 4)` | `0.990000` | `1.3885 ± 0.0400` | `364` | `9.130955` | `85.886% ± 0.419%` | `0.0000` | `1.429162` |
| `Cone [(-2,2),(2,4)]` | `0.990000` | `1.7357 ± 0.0389` | `455` | `9.130608` | `82.358% ± 0.423%` | `+0.3471 ± 0.0373` | `1.791186` |
| `Cone [(-2,4),(2,2)]` | `0.990000` | `1.3885 ± 0.0400` | `364` | `9.130955` | `85.886% ± 0.419%` | `+0.0000 ± 0.0000` | `1.429162` |
| `Double bevel (0.5 land)` | `0.990000` | `1.5182 ± 0.0335` | `398` | `9.130825` | `84.568% ± 0.349%` | `+0.1297 ± 0.0281` | `1.572648` |

The point limit column evaluates `500 µW × R_eff² / (L² + R_eff²)` with `L = 50√2` mm and limiting radius `r = 2` mm at axial station `z_lim`: `z_lim = 0` (thin stop), `+0.25` (back rim of the double-bevel land), `-2.0` (front rim of the expanding cone, closer to `M`), and `+2.0` (back rim of the cylinder and contracting cone, closer to `D2`). All sampled means fall within ~`1–1.6 SE` of their corresponding point limits, and paired differences against `Cylinder` are well resolved (`+9.3 σ` for `Cone [(-2,2),(2,4)]`, `+4.6 σ` for `Double bevel`).

## Adapter contract for desktop integration (Codex)

- Construct: `Absorber(id, profile_baffle)` where `profile_baffle` is an enabled `baffle_profile.ProfileBaffle` (existing `Absorber(id, plate)` is unchanged).
- Serialize / reload: `trace()` emits `{"kind": "Absorber", "id": id, "geometry": "profile", "baffle": profile_baffle.to_dict()}` inside `vaneplan.optical-trace/1`; `scene_from_snapshot()` reconstructs `Absorber(id, ProfileBaffle.from_dict(data["baffle"]))`.
- Preview: consume `profile_baffle.profile.tessellate(radial_segments)` (display-only, `analysis_authoritative: False`) and `profile_baffle.axes` / `center` without feeding mesh vertices back into tracing.
- Future scattering: when surface-specific BRDF/reflection is added later, `optical_trace/transport.py` can call `baffle_profile.intersect_profile()` to receive `region_id`, `segment_index`, `normal_kind` and `normal_world`.
