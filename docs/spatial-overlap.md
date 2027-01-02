# Spatial overlap scattered power (`vaneplan.spatial-overlap/1`)

[`optical_trace/overlap.py`](../optical_trace/overlap.py) implements the opt-in headless measurement for [spatially overlapping scattered power](../ARCHITECTURE.md#spatial-overlap-power). It partitions detected scattered power on a circular footprint `R` in one detector's local `(U, V)` plane (in mm, rim included) without modifying propagation, seeds, pixel binning, physical energy accounting, or the detector geometry.

## Public API and exact signatures

Exported from [`optical_trace`](../optical_trace/__init__.py):

```python
OVERLAP_SCHEMA = "vaneplan.spatial-overlap/1"

@dataclass(frozen=True)
class SpatialOverlap:
    detector_id: str   # nonempty ID matching a Detector in scene.surfaces
    u_mm: float        # footprint center U in detector local frame (mm, finite, |u| <= 1e8)
    v_mm: float        # footprint center V in detector local frame (mm, finite, |v| <= 1e8)
    radius_mm: float   # footprint radius (mm, finite, 0 < r <= 1e8; rim included)

    def to_dict(self) -> dict[str, Any]: ...
    @classmethod
    def from_dict(cls, data: Any) -> SpatialOverlap: ...

def trace(
    scene: Scene,
    settings: Settings = Settings(),
    *,
    baffle_diagnostics: bool | BaffleDiagnostics | None = False,
    overlap: SpatialOverlap | None = None,
) -> dict: ...

def compare_spatial_overlap(
    baseline: dict[str, Any],
    candidate: dict[str, Any],
    *,
    science_detector_id: str,
) -> dict[str, Any]: ...
```

- Booleans (`bool`, `np.bool_`), nonfinite floats, nonpositive radii, empty IDs, and unknown region keys raise `ValueError`; non-`SpatialOverlap` values passed to `trace(..., overlap=...)` raise `TypeError`.
- Calling `trace()` with `overlap=None` (default) omits `"spatial_overlap"` and preserves existing reports and scene serialization.
- `optical_trace._revision()` hashes `overlap.py` alongside the existing solver modules so `engine_sha256` tracks changes to the overlap calculation.
- Callable headlessly without Qt.

## Measurement semantics and units

- **Eligible events:** front-facing terminal `detect` events on `overlap.detector_id` whose path contains at least one `lambertian` scattering event (`scatter_order >= 1`), including subsequent `specular` legs (`L -> diffuse -> specular -> D`). Pure launch and specular paths (`scatter_order == 0`) and back-face absorptions are excluded.
- **Coordinates:** continuous terminal hit coordinates projected into the detector's own `(U, V)` frame in mm (`local = (point_mm - center_mm) @ [u, v].T`), tested with `hypot(u - u_mm, v - v_mm) <= radius_mm` **before** pixel binning. Pixel count (`Detector.pixels`) and `examples_per_family` never affect the overlap result. No individual hits are stored.
- **Clipping (never alters the detector):** reports exact geometric relation between the requested disk `R` and the active detector disk `D` (`radius_mm`), using Sterbenz-safe gaps, exact chord sagittae, and a small-angle series for `theta < 0.4 rad` to avoid cancellation near internal and external tangency:
  - `contained` (`d + r <= R_d`, `clipped=False`)
  - `partial` (`|R_d - r| < d < R_d + r`, `clipped=True`, symmetric two-disk intersection area)
  - `covers_detector` (`d + R_d <= r`, `clipped=True`, `intersection_area_m2 = pi * R_d^2 * 1e-6`)
  - `tangential_external` (`d == R_d + r`, `clipped=True`, `intersection_area_m2 = 0.0`)
  - `disjoint` (`d > R_d + r`, `clipped=True`, `intersection_area_m2 = 0.0`)
- **Uncertainty:** `power_w` is the mean across independent scrambled replicates (`W`). `standard_error_w` is `std(ddof=1) / sqrt(replicates)` when `replicates > 1` and at least one replicate is nonzero; otherwise `None`. Zero sampled hits or power never establish physical extinction.

## Result schemas

### `run["spatial_overlap"]`

| Key | Units / type | Meaning |
| --- | --- | --- |
| `schema` | `"vaneplan.spatial-overlap/1"` | Versioned record tag |
| `analysis_authoritative` | `bool` (`True`) | Derived from continuous terminal hits, not display buffers |
| `observable` | `str` | `"scattered_power_in_spatial_region"` |
| `units` | `dict` | `{"position": "mm", "radius": "mm", "area": "m^2", "power": "W"}` |
| `region` | `dict` | `SpatialOverlap.to_dict()` (`shape`, `detector_id`, `u_mm`, `v_mm`, `radius_mm`, `frame`, `units`) |
| `detector` | `dict` | Physical `id`, `frame` (`center_mm`, `normal`, `u`), and `radius_mm` (never modified) |
| `clipping` | `dict` | `clipped`, `status`, `center_offset_mm`, `overhang_mm`, `region_area_m2`, `detector_area_m2`, `intersection_area_m2`, `coverage_fraction` |
| `inside` / `outside` / `total_scattered` | `dict` | `power_w`, `replicate_w`, `standard_error_w`, `hits`, `replicate_hits` (`inside + outside == total_scattered` per replicate) |
| `post_scatter_specular` | `dict` | `hits`, `inside_power_w`, `inside_replicate_w`, `outside_power_w`, `outside_replicate_w` |
| `sampling` | `dict` | `replicates`, `samples_per_replicate`, `*_positive_replicates`, `uncertainty_note` |
| `diagnostics` | `list[str]` | Clipping, zero-hit, post-scatter specular, and single-replicate notices |

### `compare_spatial_overlap(baseline, candidate, *, science_detector_id)`

Accepts two forward `trace()` dicts produced with `overlap=...`. Rejects mismatched `model`, `engine_sha256`, `settings` (including `examples_per_family`), `scramble_seeds`, `samples_per_replicate`, `region`, `detector`, `clipping`, `laser`, any non-`Absorber` surface (`Mirror` or `Detector`, including `Detector.pixels`), or missing `science_detector_id`. Only `Absorber` entries may change.

| Key | Units / type | Meaning |
| --- | --- | --- |
| `automatic_winner_selected` / `coherent_power_claim` | `bool` (`False`) | Never picks a winner or extrapolates to coherent power |
| `difference_definition` | `"baseline_minus_candidate_w"` | Positive `decrease_w` / `loss_w` means candidate is lower |
| `overlap_scattered` | `dict` | `baseline`, `candidate`, `decrease_w`, `ratio_candidate_over_baseline`, `reduction_fraction`, `reduction_standard_error` (ratios suppressed to `None` when either mean is zero) |
| `outside_scattered` / `total_scattered` | `dict` | `baseline`, `candidate`, `decrease_w` |
| `science_unscattered` | `dict` | `detector_id`, `baseline`, `candidate` (`by_scatter_order[0]`), `loss_w`, `transmission_ratio` (`None` if baseline mean is zero; `0.0` if candidate is zero and baseline is positive), `transmission_standard_error` |
| `flags` | `dict[str, bool]` | `clipped_region`, `disjoint_region`, `zero_baseline_overlap`, `zero_hit_candidate_overlap`, `weak_baseline_overlap` (heuristic: `< 100` hits or `SE > 20%` of mean), `zero_baseline_science`, `zero_hit_candidate_science`, `science_loss_sampled`, `post_scatter_specular_present`, `single_replicate`, `truncated_interaction_limit`, `same_scene_digest`, `ratio_defined` |
| `diagnostics` | `list[str]` | Plain-language caveat for every active flag |

## Reproducible example, save, and replay

```python
import json
from pathlib import Path
from optical_trace import Settings, SpatialOverlap, compare_spatial_overlap, scene_from_snapshot, trace
from optical_trace.example import experiment

settings = Settings(order=12, replicates=8, seed=17, launch="chief")
region = SpatialOverlap("D2", u_mm=0.0, v_mm=0.0, radius_mm=5.0)

unbaffled = trace(experiment(stop=False), settings, overlap=region)
baffled = trace(experiment(stop=True), settings, overlap=region)
comparison = compare_spatial_overlap(unbaffled, baffled, science_detector_id="D1")

# Save and replay configuration + result (no Qt required).
Path("overlap_run.json").write_text(json.dumps(baffled, allow_nan=False), encoding="utf-8")
loaded = json.loads(Path("overlap_run.json").read_text(encoding="utf-8"))
replayed = trace(
    scene_from_snapshot(loaded["scene"]),
    Settings(**loaded["settings"]),
    overlap=SpatialOverlap.from_dict(loaded["spatial_overlap"]["region"]),
)
assert replayed["spatial_overlap"] == loaded["spatial_overlap"]
print(comparison["overlap_scattered"]["decrease_w"], comparison["science_unscattered"]["loss_w"])
```

## Limitations

- Single circular footprint (`shape: "disk"`) per `trace()` call; run separate traces for multiple masks or non-circular regions.
- Forward Monte Carlo has high relative variance on tiny footprints (e.g., 28 hits at `r = 3 mm`, `order = 12`, `replicates = 8` on the folded point-launch fixture). Detector-directed NEE (`estimate_direct_scatter`) is **not** combined with `spatial_overlap` and excludes post-scatter specular legs.
- Radiometric scattered watts only: no coherent phase, interference, modal coupling, polarization evolution, diffraction, or interferometer displacement noise.
- Weak-baseline detection (`< 100` hits or `SE > 20%` of mean) is a diagnostic heuristic, not a statistical acceptance proof.
