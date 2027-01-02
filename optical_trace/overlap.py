"""Opt-in circular spatial-overlap scattered-power measurement for optical_trace."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from .model import MODEL, Detector
from .result import estimate

OVERLAP_SCHEMA = "vaneplan.spatial-overlap/1"
_MM2_TO_M2 = 1e-6
_WEAK_BASELINE_MIN_HITS = 100
_WEAK_BASELINE_MAX_REL_SE = 0.2
_REGION_KEYS = frozenset(
    {"shape", "detector_id", "u_mm", "v_mm", "radius_mm", "frame", "units"}
)


def _finite_mm(value: Any, name: str, *, strict_positive: bool = False) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float, np.integer, np.floating))
    ):
        raise ValueError(f"{name} must be a real number, not {type(value).__name__}.")
    out = float(value)
    if not math.isfinite(out):
        raise ValueError(f"{name} must be finite.")
    if abs(out) > 1e8:
        raise ValueError(f"{name} must be within ±1e8 mm.")
    if strict_positive and out <= 0.0:
        raise ValueError(f"{name} must be strictly positive.")
    return 0.0 if out == 0.0 else out


def _validate_id(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a nonempty string.")
    return value


@dataclass(frozen=True)
class SpatialOverlap:
    """Circular spatial footprint in a detector's local (U, V) plane, in mm.

    The circle rim is included. The physical detector is never moved, resized,
    or clipped to implement this selection; overhang beyond the active detector
    disk is reported explicitly in the run's ``clipping`` record.
    """

    detector_id: str
    u_mm: float
    v_mm: float
    radius_mm: float

    def __post_init__(self):
        object.__setattr__(self, "detector_id", _validate_id(self.detector_id, "detector_id"))
        object.__setattr__(self, "u_mm", _finite_mm(self.u_mm, "u_mm"))
        object.__setattr__(self, "v_mm", _finite_mm(self.v_mm, "v_mm"))
        object.__setattr__(
            self, "radius_mm", _finite_mm(self.radius_mm, "radius_mm", strict_positive=True)
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "shape": "disk",
            "detector_id": self.detector_id,
            "u_mm": self.u_mm,
            "v_mm": self.v_mm,
            "radius_mm": self.radius_mm,
            "frame": "detector_local_uv",
            "units": "mm",
        }

    @classmethod
    def from_dict(cls, data: Any) -> SpatialOverlap:
        if not isinstance(data, dict) or frozenset(data) != _REGION_KEYS:
            raise ValueError(
                "Expected a disk overlap region dict with keys "
                + ", ".join(sorted(_REGION_KEYS))
                + "."
            )
        if data["shape"] != "disk":
            raise ValueError(f"Unsupported overlap shape {data['shape']!r}; expected 'disk'.")
        if data["frame"] != "detector_local_uv":
            raise ValueError(
                f"Unsupported overlap frame {data['frame']!r}; expected 'detector_local_uv'."
            )
        if data["units"] != "mm":
            raise ValueError(f"Unsupported overlap units {data['units']!r}; expected 'mm'.")
        return cls(
            detector_id=data["detector_id"],
            u_mm=data["u_mm"],
            v_mm=data["v_mm"],
            radius_mm=data["radius_mm"],
        )


def _circular_segment_area(radius: float, sagitta: float) -> float:
    """Area of a circular segment of given radius and sagitta (height), avoiding cancellation."""
    if sagitta <= 0.0:
        return 0.0
    two_r = 2.0 * radius
    if sagitta >= two_r:
        return math.pi * radius * radius
    if sagitta > radius:
        return math.pi * radius * radius - _circular_segment_area(radius, two_r - sagitta)
    # sin(theta / 4) = sqrt(sagitta / (2 * radius)) preserves full precision for tiny segments.
    s = math.sqrt(sagitta / two_r)
    theta = 4.0 * math.asin(min(1.0, s))
    if theta < 0.4:
        t = theta * theta
        # theta - sin(theta) series through theta^13 / 13! (relative remainder < 1e-16 at 0.4 rad).
        diff = (theta * t) * (
            1.0 / 6.0
            - t
            * (
                1.0 / 120.0
                - t
                * (
                    1.0 / 5040.0
                    - t * (1.0 / 362880.0 - t * (1.0 / 39916800.0 - t / 6227020800.0))
                )
            )
        )
    else:
        diff = theta - math.sin(theta)
    return 0.5 * radius * radius * diff


def _disk_gaps(r_small: float, r_big: float, d: float) -> tuple[float, float]:
    """Return Sterbenz-safe (external_gap, internal_gap) for sorted radii r_small <= r_big.

    external_gap = (r_big + r_small) - d  (<= 0 means disjoint or externally tangent).
    internal_gap = d - (r_big - r_small)  (<= 0 means smaller disk is contained in larger).
    """
    if d >= 0.5 * r_big:
        return (r_big - d) + r_small, (d - r_big) + r_small
    return r_big - (d - r_small), d - (r_big - r_small)


def _disk_intersection_area(r1: float, r2: float, d: float) -> float:
    """Symmetric, cancellation-resistant intersection area of two disks of radii r1, r2 at distance d."""
    r, big = (r1, r2) if r1 <= r2 else (r2, r1)
    p1, p2 = _disk_gaps(r, big, d)
    if p2 <= 0.0:
        return math.pi * r * r
    if p1 <= 0.0:
        return 0.0
    p3 = (big - r) + d
    p4 = (big + r) + d
    # Exact chord sagittae: a_big = p1*p2/(2d), a_r = p1*p3/(2d), 2r - a_r = p2*p4/(2d).
    half_inv_d = 0.5 / d
    a_big = p1 * (p2 * half_inv_d)
    if p1 / p2 <= p4 / p3:
        # Chord sits on or toward the exterior of the small disk's center: sum two small segments.
        a_r = p1 * (p3 * half_inv_d)
        return _circular_segment_area(r, a_r) + _circular_segment_area(big, a_big)
    # Near internal tangency: subtract the small exterior lune from the small disk area.
    a_r_out = p2 * (p4 * half_inv_d)
    return math.pi * r * r - (
        _circular_segment_area(r, a_r_out) - _circular_segment_area(big, a_big)
    )


def _disk_clipping(detector: Detector, region: SpatialOverlap) -> dict[str, Any]:
    r_det = float(detector.radius_mm)
    r_reg = float(region.radius_mm)
    d = math.hypot(region.u_mm, region.v_mm)
    area_det_mm2 = math.pi * r_det * r_det
    area_reg_mm2 = math.pi * r_reg * r_reg
    raw_overhang = (d - r_det) + r_reg if d >= 0.5 * r_det else (d + r_reg) - r_det
    overhang_mm = max(0.0, raw_overhang)

    r_small, r_big = (r_reg, r_det) if r_reg <= r_det else (r_det, r_reg)
    ext_gap, int_gap = _disk_gaps(r_small, r_big, d)

    if int_gap <= 0.0:
        if r_reg <= r_det:
            clipped = False
            status = "contained"
            inter_mm2 = area_reg_mm2
        else:
            clipped = True
            status = "covers_detector"
            inter_mm2 = area_det_mm2
    elif ext_gap < 0.0:
        clipped = True
        status = "disjoint"
        inter_mm2 = 0.0
    elif ext_gap == 0.0:
        clipped = True
        status = "tangential_external"
        inter_mm2 = 0.0
    else:
        clipped = True
        status = "partial"
        inter_mm2 = _disk_intersection_area(r_reg, r_det, d)

    return {
        "clipped": clipped,
        "status": status,
        "center_offset_mm": d,
        "overhang_mm": overhang_mm,
        "region_area_m2": area_reg_mm2 * _MM2_TO_M2,
        "detector_area_m2": area_det_mm2 * _MM2_TO_M2,
        "intersection_area_m2": inter_mm2 * _MM2_TO_M2,
        "coverage_fraction": inter_mm2 / area_reg_mm2,
    }


def _stat_with_hits(watts: np.ndarray, rep_hits: np.ndarray) -> dict[str, Any]:
    out = estimate(watts)
    out["hits"] = int(rep_hits.sum())
    out["replicate_hits"] = [int(h) for h in rep_hits]
    return out


class OverlapAccumulator:
    """Streaming accumulator using continuous detector-local (U, V) hit coordinates."""

    def __init__(self, scene: Any, settings: Any, region: SpatialOverlap):
        if not isinstance(region, SpatialOverlap):
            raise TypeError("overlap must be None or a SpatialOverlap instance.")
        detectors = {s.id: s for s in scene.surfaces if isinstance(s, Detector)}
        if region.detector_id not in detectors:
            raise ValueError(
                f"Overlap detector_id {region.detector_id!r} does not match any Detector in the scene."
            )
        self.region = region
        self.detector = detectors[region.detector_id]
        self.settings = settings
        self.clipping = _disk_clipping(self.detector, region)
        self._uv_basis = np.array([self.detector.frame.u, self.detector.frame.v], dtype=float).T
        self._center = np.asarray(self.detector.frame.center_mm, dtype=float)
        m = settings.replicates
        self.inside_w = np.zeros(m, dtype=float)
        self.outside_w = np.zeros(m, dtype=float)
        self.total_w = np.zeros(m, dtype=float)
        self.inside_hits = np.zeros(m, dtype=np.int64)
        self.outside_hits = np.zeros(m, dtype=np.int64)
        self.post_spec_in_w = np.zeros(m, dtype=float)
        self.post_spec_out_w = np.zeros(m, dtype=float)
        self.post_spec_hits = 0

    def record(self, replicate: int, path: tuple) -> None:
        terminal = path[-1]
        if (
            terminal.kind != "detect"
            or terminal.component != self.detector.id
            or terminal.face != "front"
        ):
            return
        n_hits = len(terminal.samples)
        if n_hits == 0:
            return
        scatter_order = 0
        has_post_scatter_specular = False
        for event in path:
            if event.kind == "lambertian":
                scatter_order += 1
            elif event.kind == "specular" and scatter_order > 0:
                has_post_scatter_specular = True
        if scatter_order < 1:
            return

        local = (terminal.points - self._center) @ self._uv_basis
        du = local[:, 0] - self.region.u_mm
        dv = local[:, 1] - self.region.v_mm
        inside = np.hypot(du, dv) <= self.region.radius_mm

        n_in = int(np.count_nonzero(inside))
        n_out = n_hits - n_in
        weight = float(terminal.weight)
        w_in = n_in * weight
        w_out = n_out * weight
        self.inside_w[replicate] += w_in
        self.outside_w[replicate] += w_out
        self.total_w[replicate] += n_hits * weight
        self.inside_hits[replicate] += n_in
        self.outside_hits[replicate] += n_out
        if has_post_scatter_specular:
            self.post_spec_in_w[replicate] += w_in
            self.post_spec_out_w[replicate] += w_out
            self.post_spec_hits += n_hits

    def result(self, detector_report: dict[str, Any]) -> dict[str, Any]:
        if not np.allclose(self.inside_w + self.outside_w, self.total_w, rtol=1e-12, atol=0.0):
            raise ArithmeticError("Spatial overlap inside + outside power does not match total.")
        det_scattered = np.zeros(self.settings.replicates, dtype=float)
        for bucket in detector_report["by_scatter_order"]:
            if bucket["order"] >= 1:
                det_scattered += np.asarray(bucket["replicate_w"], dtype=float)
        if not np.allclose(self.total_w, det_scattered, rtol=1e-12, atol=0.0):
            raise ArithmeticError(
                "Spatial overlap total scattered power does not match detector ledger."
            )

        notes: list[str] = []
        status = self.clipping["status"]
        if self.clipping["clipped"]:
            if status == "disjoint":
                notes.append(
                    f"Overlap region is disjoint from active detector {self.detector.id!r}; "
                    "intersection area is 0 m^2. Detector geometry was not modified."
                )
            elif status == "tangential_external":
                notes.append(
                    f"Overlap region is externally tangent to active detector {self.detector.id!r}; "
                    "the footprint lies outside the active disk except at one boundary point "
                    "(intersection area 0 m^2). Detector geometry was not modified."
                )
            elif status == "covers_detector":
                notes.append(
                    f"Overlap region covers the entire active detector {self.detector.id!r} and "
                    "extends beyond its rim (overhang "
                    f"{self.clipping['overhang_mm']:.6g} mm). Detector geometry was not modified."
                )
            else:
                notes.append(
                    f"Overlap region is truncated by active detector {self.detector.id!r} "
                    f"(coverage {self.clipping['coverage_fraction']:.6g}, overhang "
                    f"{self.clipping['overhang_mm']:.6g} mm). Detector geometry was not modified."
                )

        if self.inside_hits.sum() == 0:
            notes.append(
                f"No scattered branches fell inside the overlap region on {self.detector.id!r}. "
                "Zero sampled power does not establish physical extinction."
            )
        if self.post_spec_hits > 0:
            notes.append(
                "Post-scatter specular paths (L -> diffuse -> specular -> D) contributed "
                f"{self.post_spec_hits} hits to scattered power; direct-LOS estimators exclude these."
            )

        m = self.settings.replicates
        if m == 1:
            unc_note = (
                "Single replicate: standard_error_w is null because inter-scramble variance "
                "requires at least two independent replicates. Zero sampled power does not "
                "establish physical extinction."
            )
            notes.append(unc_note)
        else:
            unc_note = (
                "Standard error of independent replicate powers (ddof=1 / sqrt(replicates)). "
                "Null when all replicates are zero. Zero sampled power does not establish "
                "physical extinction."
            )

        f = self.detector.frame
        total_hits = self.inside_hits + self.outside_hits
        return {
            "schema": OVERLAP_SCHEMA,
            "analysis_authoritative": True,
            "observable": "scattered_power_in_spatial_region",
            "units": {"position": "mm", "radius": "mm", "area": "m^2", "power": "W"},
            "region": self.region.to_dict(),
            "detector": {
                "id": self.detector.id,
                "frame": {
                    "center_mm": list(f.center_mm),
                    "normal": list(f.normal),
                    "u": list(f.u),
                },
                "radius_mm": float(self.detector.radius_mm),
            },
            "clipping": self.clipping,
            "scatter_order_filter": "scatter_order >= 1 (includes post-scatter specular legs)",
            "excludes_unscattered": True,
            "counts_from": "continuous_detector_local_uv_before_binning",
            "inside": _stat_with_hits(self.inside_w, self.inside_hits),
            "outside": _stat_with_hits(self.outside_w, self.outside_hits),
            "total_scattered": _stat_with_hits(self.total_w, total_hits),
            "post_scatter_specular": {
                "hits": int(self.post_spec_hits),
                "inside_power_w": float(self.post_spec_in_w.mean()),
                "inside_replicate_w": self.post_spec_in_w.tolist(),
                "outside_power_w": float(self.post_spec_out_w.mean()),
                "outside_replicate_w": self.post_spec_out_w.tolist(),
            },
            "sampling": {
                "replicates": int(m),
                "samples_per_replicate": int(2**self.settings.order),
                "inside_positive_replicates": int(np.count_nonzero(self.inside_w > 0.0)),
                "outside_positive_replicates": int(np.count_nonzero(self.outside_w > 0.0)),
                "total_positive_replicates": int(np.count_nonzero(self.total_w > 0.0)),
                "uncertainty_note": unc_note,
            },
            "diagnostics": notes,
        }


def _require_trace_with_overlap(report: Any, label: str) -> dict[str, Any]:
    if not isinstance(report, dict):
        raise ValueError(f"{label} must be a trace result dict.")
    required = (
        "model",
        "engine_sha256",
        "scene",
        "scene_sha256",
        "settings",
        "scramble_seeds",
        "samples_per_replicate",
        "detectors",
        "accounting",
        "spatial_overlap",
    )
    missing = [k for k in required if k not in report]
    if missing:
        raise ValueError(f"{label} is missing required trace/overlap fields: {', '.join(missing)}.")
    if report["model"] != MODEL:
        raise ValueError(f"{label} model {report['model']!r} is not {MODEL!r}.")
    ov = report["spatial_overlap"]
    if not isinstance(ov, dict) or ov.get("schema") != OVERLAP_SCHEMA:
        raise ValueError(
            f"{label} spatial_overlap schema must be {OVERLAP_SCHEMA!r}."
        )
    # Validate region schema strictly.
    SpatialOverlap.from_dict(ov.get("region"))
    return report


def _non_absorber_surfaces(scene_dict: dict[str, Any]) -> dict[str, dict[str, Any]]:
    if not isinstance(scene_dict, dict) or not isinstance(scene_dict.get("surfaces"), list):
        raise ValueError("Invalid scene snapshot in trace result.")
    out: dict[str, dict[str, Any]] = {}
    for surf in scene_dict["surfaces"]:
        if not isinstance(surf, dict) or "kind" not in surf or "id" not in surf:
            raise ValueError("Invalid surface entry in scene snapshot.")
        if surf["kind"] == "Absorber":
            continue
        out[surf["id"]] = surf
    return out


def _replicate_array(values: Any, expected_len: int, label: str) -> np.ndarray:
    if not isinstance(values, list) or len(values) != expected_len:
        raise ValueError(f"{label} must be a list of length {expected_len}.")
    if any(
        isinstance(x, bool)
        or not isinstance(x, (int, float, np.integer, np.floating))
        or not math.isfinite(float(x))
        for x in values
    ):
        raise ValueError(f"{label} must contain finite real numbers.")
    return np.asarray(values, dtype=float)


def _ratio_with_se(
    numerator: np.ndarray, denominator: np.ndarray
) -> tuple[float | None, float | None]:
    denom_mean = float(denominator.mean())
    if denom_mean == 0.0:
        return None, None
    ratio = float(numerator.mean() / denom_mean)
    if len(denominator) > 1:
        se = float((numerator - ratio * denominator).std(ddof=1) / (math.sqrt(len(denominator)) * denom_mean))
    else:
        se = None
    return ratio, se


def compare_spatial_overlap(
    baseline: dict[str, Any],
    candidate: dict[str, Any],
    *,
    science_detector_id: str,
) -> dict[str, Any]:
    """Paired comparison of two matched forward trace() results with spatial_overlap.

    Only ``Absorber`` entries may differ between ``baseline`` and ``candidate``.
    Reports ``baseline - candidate`` in W per replicate and its paired standard
    error, keeps unscattered science throughput separate, and never selects a
    winner automatically or extrapolates radiometric power to coherent noise.
    """
    _validate_id(science_detector_id, "science_detector_id")
    base = _require_trace_with_overlap(baseline, "baseline")
    cand = _require_trace_with_overlap(candidate, "candidate")

    if base["engine_sha256"] != cand["engine_sha256"]:
        raise ValueError("Mismatched solver revision (engine_sha256).")
    if base["settings"] != cand["settings"]:
        raise ValueError("Mismatched trace settings.")
    if base["scramble_seeds"] != cand["scramble_seeds"]:
        raise ValueError("Mismatched scramble_seeds.")
    if base["samples_per_replicate"] != cand["samples_per_replicate"]:
        raise ValueError("Mismatched samples_per_replicate.")

    b_ov = base["spatial_overlap"]
    c_ov = cand["spatial_overlap"]
    if b_ov["region"] != c_ov["region"]:
        raise ValueError("Mismatched spatial_overlap region.")
    if b_ov["detector"] != c_ov["detector"]:
        raise ValueError("Mismatched overlap detector geometry.")
    if b_ov["clipping"] != c_ov["clipping"]:
        raise ValueError("Mismatched overlap clipping metadata.")

    if base["scene"].get("laser") != cand["scene"].get("laser"):
        raise ValueError("Mismatched laser definition between baseline and candidate.")
    if _non_absorber_surfaces(base["scene"]) != _non_absorber_surfaces(cand["scene"]):
        raise ValueError(
            "Mismatched non-absorber instrument surfaces; only Absorber entries may change."
        )

    if science_detector_id not in base["detectors"] or science_detector_id not in cand["detectors"]:
        raise ValueError(
            f"science_detector_id {science_detector_id!r} must exist as a Detector in both results."
        )

    m = int(base["settings"]["replicates"])
    b_in = _replicate_array(b_ov["inside"]["replicate_w"], m, "baseline.inside.replicate_w")
    c_in = _replicate_array(c_ov["inside"]["replicate_w"], m, "candidate.inside.replicate_w")
    b_out = _replicate_array(b_ov["outside"]["replicate_w"], m, "baseline.outside.replicate_w")
    c_out = _replicate_array(c_ov["outside"]["replicate_w"], m, "candidate.outside.replicate_w")
    b_tot = _replicate_array(
        b_ov["total_scattered"]["replicate_w"], m, "baseline.total_scattered.replicate_w"
    )
    c_tot = _replicate_array(
        c_ov["total_scattered"]["replicate_w"], m, "candidate.total_scattered.replicate_w"
    )

    b_sci_box = base["detectors"][science_detector_id]["by_scatter_order"][0]
    c_sci_box = cand["detectors"][science_detector_id]["by_scatter_order"][0]
    b_sci = _replicate_array(b_sci_box["replicate_w"], m, "baseline science unscattered replicate_w")
    c_sci = _replicate_array(c_sci_box["replicate_w"], m, "candidate science unscattered replicate_w")

    b_in_mean = float(b_in.mean())
    c_in_mean = float(c_in.mean())
    b_in_hits = int(b_ov["inside"]["hits"])
    c_in_hits = int(c_ov["inside"]["hits"])
    b_in_se = b_ov["inside"]["standard_error_w"]
    b_sci_mean = float(b_sci.mean())
    c_sci_mean = float(c_sci.mean())

    zero_base_ov = b_in_mean == 0.0
    zero_cand_ov = c_in_mean == 0.0
    weak_base_ov = bool(
        not zero_base_ov
        and (
            b_in_hits < _WEAK_BASELINE_MIN_HITS
            or (b_in_se is not None and b_in_se > _WEAK_BASELINE_MAX_REL_SE * b_in_mean)
        )
    )
    if zero_base_ov or zero_cand_ov:
        ov_ratio = None
        ov_reduction = None
        ov_reduction_se = None
        ratio_defined = False
    else:
        ov_ratio, ov_reduction_se = _ratio_with_se(c_in, b_in)
        ov_reduction = float(1.0 - ov_ratio)
        ratio_defined = True

    zero_base_sci = b_sci_mean == 0.0
    zero_cand_sci = c_sci_mean == 0.0
    sci_ratio, sci_ratio_se = _ratio_with_se(c_sci, b_sci)
    sci_loss_sampled = bool(c_sci_mean < b_sci_mean)

    def _has_trunc(rep: dict[str, Any]) -> bool:
        sinks = rep["accounting"]["sinks"]
        return bool(
            sinks["specular_limit"]["power_w"] > 0.0 or sinks["scatter_limit"]["power_w"] > 0.0
        )

    trunc_flag = _has_trunc(base) or _has_trunc(cand)
    clipped_flag = bool(b_ov["clipping"]["clipped"])
    disjoint_flag = bool(b_ov["clipping"]["status"] in ("disjoint", "tangential_external"))
    post_spec_flag = bool(
        b_ov["post_scatter_specular"]["hits"] > 0 or c_ov["post_scatter_specular"]["hits"] > 0
    )
    same_digest = bool(base["scene_sha256"] == cand["scene_sha256"])

    notes: list[str] = []
    if clipped_flag:
        notes.append(
            f"Overlap region is clipped ({b_ov['clipping']['status']}); "
            "comparison covers only D intersect R."
        )
    if zero_base_ov:
        notes.append(
            "Baseline has zero sampled scattered power in the overlap region; "
            "ratio and fractional reduction are undefined."
        )
    if zero_cand_ov:
        notes.append(
            "Candidate has zero sampled scattered power in the overlap region; "
            "fractional reduction is suppressed because zero samples do not establish extinction."
        )
    if weak_base_ov:
        notes.append(
            f"Baseline overlap scatter is weakly sampled (<{_WEAK_BASELINE_MIN_HITS} hits or "
            f"SE > {_WEAK_BASELINE_MAX_REL_SE:.0%} of mean); treat ratios cautiously."
        )
    if zero_base_sci:
        notes.append(
            f"Baseline science detector {science_detector_id!r} has zero sampled unscattered power; "
            "transmission ratio is undefined."
        )
    elif zero_cand_sci:
        notes.append(
            f"Candidate science detector {science_detector_id!r} has zero sampled unscattered power; "
            "verify whether the science beam is blocked."
        )
    elif sci_loss_sampled:
        notes.append(
            f"Candidate reduced sampled unscattered power on {science_detector_id!r} relative to baseline."
        )
    if post_spec_flag:
        notes.append(
            "Post-scatter specular paths (L -> diffuse -> specular -> D) contributed to scattered power; "
            "a direct-LOS estimator alone would omit these paths."
        )
    if trunc_flag:
        notes.append(
            "Interaction limits (specular_limit or scatter_limit) truncated power in at least one run; "
            "review the energy ledgers before comparing designs."
        )
    if m == 1:
        notes.append(
            "Single replicate: paired standard_error_w values are null."
        )
    if same_digest:
        notes.append(
            "Baseline and candidate share the same scene_sha256."
        )
    notes.append(
        "Radiometric scattered power in D intersect R only: no automatic winner is selected, "
        "and no coherent coupled power, phase, or displacement noise is implied."
    )

    return {
        "schema": OVERLAP_SCHEMA,
        "analysis_authoritative": True,
        "automatic_winner_selected": False,
        "coherent_power_claim": False,
        "engine_sha256": base["engine_sha256"],
        "baseline_scene_sha256": base["scene_sha256"],
        "candidate_scene_sha256": cand["scene_sha256"],
        "units": {"position": "mm", "radius": "mm", "area": "m^2", "power": "W"},
        "region": b_ov["region"],
        "detector": b_ov["detector"],
        "clipping": b_ov["clipping"],
        "difference_definition": "baseline_minus_candidate_w",
        "overlap_scattered": {
            "baseline": b_ov["inside"],
            "candidate": c_ov["inside"],
            "decrease_w": estimate(b_in - c_in),
            "ratio_candidate_over_baseline": ov_ratio,
            "reduction_fraction": ov_reduction,
            "reduction_standard_error": ov_reduction_se,
        },
        "outside_scattered": {
            "baseline": b_ov["outside"],
            "candidate": c_ov["outside"],
            "decrease_w": estimate(b_out - c_out),
        },
        "total_scattered": {
            "baseline": b_ov["total_scattered"],
            "candidate": c_ov["total_scattered"],
            "decrease_w": estimate(b_tot - c_tot),
        },
        "science_unscattered": {
            "detector_id": science_detector_id,
            "baseline": {
                "power_w": float(b_sci_box["power_w"]),
                "replicate_w": b_sci.tolist(),
                "standard_error_w": b_sci_box["standard_error_w"],
                "hits": int(b_sci_box["hits"]),
            },
            "candidate": {
                "power_w": float(c_sci_box["power_w"]),
                "replicate_w": c_sci.tolist(),
                "standard_error_w": c_sci_box["standard_error_w"],
                "hits": int(c_sci_box["hits"]),
            },
            "loss_w": estimate(b_sci - c_sci),
            "transmission_ratio": sci_ratio,
            "transmission_standard_error": sci_ratio_se,
        },
        "flags": {
            "clipped_region": clipped_flag,
            "disjoint_region": disjoint_flag,
            "zero_baseline_overlap": zero_base_ov,
            "zero_hit_candidate_overlap": zero_cand_ov,
            "weak_baseline_overlap": weak_base_ov,
            "zero_baseline_science": zero_base_sci,
            "zero_hit_candidate_science": zero_cand_sci,
            "science_loss_sampled": sci_loss_sampled,
            "post_scatter_specular_present": post_spec_flag,
            "single_replicate": m == 1,
            "truncated_interaction_limit": trunc_flag,
            "same_scene_digest": same_digest,
            "ratio_defined": ratio_defined,
        },
        "diagnostics": notes,
    }
