"""Surface-resolved illumination accounting and optional spatial binning for absorbers."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np

import baffle_profile
import bench

ILLUMINATION_SCHEMA = "vaneplan.baffle-illumination/1"
_TWO_PI = 2.0 * math.pi
_MM2_TO_M2 = 1e-6
_NORMAL_KIND_NAMES = {
    baffle_profile.NORMAL_NONE: "none",
    baffle_profile.NORMAL_SMOOTH: "smooth",
    baffle_profile.NORMAL_EDGE: "edge",
    baffle_profile.NORMAL_INTERIOR: "interior",
}


@dataclass(frozen=True)
class BaffleDiagnostics:
    """Configuration for opt-in surface-resolved baffle illumination diagnostics."""

    spatial_maps: bool = False
    radial_bins: int = 8
    axial_bins: int = 8
    azimuth_bins: int = 12
    examples_per_region: int = 1

    def __post_init__(self):
        if type(self.spatial_maps) is not bool:
            raise ValueError("spatial_maps must be a boolean")
        for name, low, high in (
            ("radial_bins", 1, 256),
            ("axial_bins", 1, 256),
            ("azimuth_bins", 1, 256),
            ("examples_per_region", 0, 8),
        ):
            val = getattr(self, name)
            if type(val) is not int or not low <= val <= high:
                raise ValueError(f"{name} must be an integer in [{low}, {high}]")


@dataclass(frozen=True)
class AbsorberHitMeta:
    """Structured per-ray hit metadata returned by absorber intersection/classification."""

    region_id: np.ndarray  # (N,) int32, baffle_profile REGION_* codes
    segment_index: np.ndarray  # (N,) int32 (-1 unless bore segment)
    normal_kind: np.ndarray  # (N,) int8, baffle_profile NORMAL_* codes
    normal_local: np.ndarray  # (N, 3) float64, nan unless NORMAL_SMOOTH
    normal_world: np.ndarray  # (N, 3) float64, nan unless NORMAL_SMOOTH

    def take(self, rows: np.ndarray) -> "AbsorberHitMeta":
        return AbsorberHitMeta(
            region_id=self.region_id[rows],
            segment_index=self.segment_index[rows],
            normal_kind=self.normal_kind[rows],
            normal_local=self.normal_local[rows],
            normal_world=self.normal_world[rows],
        )


def resolve_diagnostics_config(value: bool | BaffleDiagnostics | None) -> BaffleDiagnostics | None:
    if value is None or value is False:
        return None
    if value is True:
        return BaffleDiagnostics()
    if isinstance(value, BaffleDiagnostics):
        return value
    raise TypeError("baffle_diagnostics must be a bool, None, or BaffleDiagnostics")


def _estimate(watts: np.ndarray) -> dict[str, Any]:
    mean = float(watts.mean())
    return {
        "power_w": mean,
        "replicate_w": watts.tolist(),
        "standard_error_w": (
            float(watts.std(ddof=1) / math.sqrt(len(watts)))
            if watts.any() and len(watts) > 1
            else None
        ),
    }


def _power_block(watts: np.ndarray, branches: int) -> dict[str, Any]:
    est = _estimate(watts)
    return {
        "incident_w": est["power_w"],
        "absorbed_w": est["power_w"],
        "replicate_w": est["replicate_w"],
        "standard_error_w": est["standard_error_w"],
        "branches": int(branches),
    }


def _wrap_phi(u: np.ndarray, v: np.ndarray) -> np.ndarray:
    phi = np.mod(np.arctan2(v, u), _TWO_PI)
    # Guard against rounding producing exactly 2*pi for tiny negative v.
    return np.where(phi >= _TWO_PI, 0.0, phi)


def _is_circular_plate(plate: bench.Plate) -> str | None:
    """Return geometry kind string for supported circular Plates, else None."""
    if plate.outline != "ellipse" or plate.outer[0] != plate.outer[1]:
        return None
    if plate.opening == "solid":
        return "circular_plate_thin" if plate.thickness == 0.0 else "circular_plate_solid"
    if plate.opening == "ellipse" and plate.hole[0] == plate.hole[1]:
        return "circular_plate_thin" if plate.thickness == 0.0 else "circular_plate_hollow"
    return None


def classify_plate_hits(
    plate: bench.Plate,
    origins: np.ndarray,
    directions: np.ndarray,
    distances_mm: np.ndarray,
    reach: np.ndarray,
) -> AbsorberHitMeta:
    """Classify already-selected hits on a bench.Plate without altering hit distances."""
    n = len(origins)
    region_id = np.full(n, baffle_profile.REGION_MISS, dtype=np.int32)
    seg_idx = np.full(n, -1, dtype=np.int32)
    normal_kind = np.full(n, baffle_profile.NORMAL_NONE, dtype=np.int8)
    normal_local = np.full((n, 3), np.nan, dtype=float)
    normal_world = np.full((n, 3), np.nan, dtype=float)
    if n == 0:
        return AbsorberHitMeta(region_id, seg_idx, normal_kind, normal_local, normal_world)

    geom_kind = _is_circular_plate(plate)
    if geom_kind is None:
        return AbsorberHitMeta(region_id, seg_idx, normal_kind, normal_local, normal_world)

    if geom_kind == "circular_plate_hollow":
        # Reuse baffle_profile.intersect_profile directly; do not duplicate cylinder logic.
        equiv = baffle_profile.ProfileBaffle(
            plate.name,
            plate.center,
            baffle_profile.AxisymmetricProfile.cylinder(
                plate.outer[0], plate.hole[0], plate.thickness
            ),
            az=plate.az,
            el=plate.el,
            roll=plate.roll,
        )
        ends = origins + reach[:, None] * directions
        res = baffle_profile.intersect_profile(equiv, origins, ends)
        prof_dist = res.t * reach
        scale = np.maximum(1.0, np.max(np.abs(origins - plate.center), axis=1))
        tol = 1e-9 * np.maximum(scale, np.maximum(distances_mm, 1.0))
        ok = res.hit & np.isfinite(prof_dist) & (np.abs(prof_dist - distances_mm) <= tol)
        region_id[ok] = res.region_id[ok]
        seg_idx[ok] = res.segment_index[ok]
        normal_kind[ok] = res.normal_kind[ok]
        normal_local[ok] = res.normal_local[ok]
        normal_world[ok] = res.normal_world[ok]
        return AbsorberHitMeta(region_id, seg_idx, normal_kind, normal_local, normal_world)

    # Post-hit boundary classification on authoritative bench.first_hit points for
    # zero-thickness circular disks/annuli and positive-thickness solid cylinders.
    eps = np.finfo(float).eps
    cardinal = bench._cardinal_axes(plate.az, plate.el, plate.roll)
    axes = cardinal if cardinal is not None else plate.axes
    center = np.asarray(plate.center, dtype=float)
    pts_w = origins + distances_mm[:, None] * directions
    va = pts_w - center
    pts_loc = va @ axes
    d_loc = directions @ axes
    u, v, z = pts_loc[:, 0], pts_loc[:, 1], pts_loc[:, 2]
    rho = np.hypot(u, v)
    r_out = float(plate.outer[0])
    r_in = float(plate.hole[0]) if plate.opening == "ellipse" else 0.0
    scale = np.maximum(1.0, np.maximum(r_out, np.linalg.norm(pts_loc, axis=1)))
    d_va = 2.0 * eps * (np.abs(origins) + distances_mm[:, None] * np.abs(directions) + np.abs(center))
    abs_axes = np.abs(axes)
    if cardinal is not None:
        err_loc = d_va @ abs_axes
    else:
        err_loc = d_va @ abs_axes + 16.0 * eps * np.sum(np.abs(va), axis=1, keepdims=True)
    # Match world-to-local transform rounding so translated tilted Plates stay classified.
    pad = np.maximum(64.0 * eps * scale, 4.0 * np.hypot(err_loc[:, 0], err_loc[:, 1]))

    if geom_kind == "circular_plate_thin":
        dz = d_loc[:, 2]
        coplanar = np.abs(dz) <= 64.0 * eps
        on_outer = np.abs(rho - r_out) <= pad
        on_inner = (r_in > 0.0) & (np.abs(rho - r_in) <= pad)

        edge_outer = on_outer
        edge_inner = (~edge_outer) & on_inner
        region_id[edge_outer] = baffle_profile.REGION_OUTER_WALL
        normal_kind[edge_outer] = baffle_profile.NORMAL_EDGE
        region_id[edge_inner] = baffle_profile.REGION_BORE_BASE
        seg_idx[edge_inner] = 0
        normal_kind[edge_inner] = baffle_profile.NORMAL_EDGE

        coplanar_mid = coplanar & (~edge_outer) & (~edge_inner)
        region_id[coplanar_mid] = baffle_profile.REGION_INTERIOR
        normal_kind[coplanar_mid] = baffle_profile.NORMAL_INTERIOR

        smooth = (~coplanar) & (~edge_outer) & (~edge_inner)
        front = smooth & (dz > 0.0)
        back = smooth & (dz < 0.0)
        region_id[front] = baffle_profile.REGION_FRONT_FACE
        normal_kind[front] = baffle_profile.NORMAL_SMOOTH
        normal_local[front] = (0.0, 0.0, -1.0)
        region_id[back] = baffle_profile.REGION_BACK_FACE
        normal_kind[back] = baffle_profile.NORMAL_SMOOTH
        normal_local[back] = (0.0, 0.0, 1.0)
    else:
        half_t = 0.5 * float(plate.thickness)
        pad_z = np.maximum(64.0 * eps * np.maximum(scale, half_t), 4.0 * err_loc[:, 2])
        on_front = np.abs(z + half_t) <= pad_z
        on_back = np.abs(z - half_t) <= pad_z
        on_outer = np.abs(rho - r_out) <= pad

        rim_front = on_front & on_outer
        rim_back = (~rim_front) & on_back & on_outer
        region_id[rim_front] = baffle_profile.REGION_FRONT_FACE
        normal_kind[rim_front] = baffle_profile.NORMAL_EDGE
        region_id[rim_back] = baffle_profile.REGION_BACK_FACE
        normal_kind[rim_back] = baffle_profile.NORMAL_EDGE

        smooth_front = on_front & (~on_outer) & (rho < r_out - pad)
        smooth_back = on_back & (~on_outer) & (rho < r_out - pad)
        smooth_outer = on_outer & (~on_front) & (~on_back) & (z > -half_t + pad_z) & (z < half_t - pad_z)
        interior = (
            (distances_mm == 0.0)
            & (~on_front)
            & (~on_back)
            & (~on_outer)
            & (z > -half_t + pad_z)
            & (z < half_t - pad_z)
            & (rho < r_out - pad)
        )

        region_id[smooth_front] = baffle_profile.REGION_FRONT_FACE
        normal_kind[smooth_front] = baffle_profile.NORMAL_SMOOTH
        normal_local[smooth_front] = (0.0, 0.0, -1.0)

        region_id[smooth_back] = baffle_profile.REGION_BACK_FACE
        normal_kind[smooth_back] = baffle_profile.NORMAL_SMOOTH
        normal_local[smooth_back] = (0.0, 0.0, 1.0)

        if np.any(smooth_outer):
            region_id[smooth_outer] = baffle_profile.REGION_OUTER_WALL
            normal_kind[smooth_outer] = baffle_profile.NORMAL_SMOOTH
            rho_o = np.maximum(rho[smooth_outer], 1e-300)
            normal_local[smooth_outer, 0] = u[smooth_outer] / rho_o
            normal_local[smooth_outer, 1] = v[smooth_outer] / rho_o
            normal_local[smooth_outer, 2] = 0.0

        region_id[interior] = baffle_profile.REGION_INTERIOR
        normal_kind[interior] = baffle_profile.NORMAL_INTERIOR

    smooth_any = normal_kind == baffle_profile.NORMAL_SMOOTH
    if np.any(smooth_any):
        normal_world[smooth_any] = normal_local[smooth_any] @ axes.T
    return AbsorberHitMeta(region_id, seg_idx, normal_kind, normal_local, normal_world)


@dataclass
class _RegionSpec:
    region_id: str
    kind: str
    segment_index: int | None
    has_unique_normal: bool
    surface_area_m2: float | None
    station_start_zr_mm: tuple[float, float] | None = None
    station_end_zr_mm: tuple[float, float] | None = None
    slope_dr_dz: float | None = None
    map_kind: str | None = None  # "polar" | "axial_azimuth" | None


@dataclass
class _SpatialMapAccumulator:
    spec: _RegionSpec
    n_primary: int
    n_phi: int
    primary_edges_mm: np.ndarray
    phi_edges_rad: np.ndarray
    area_m2: np.ndarray
    power_w: np.ndarray  # cumulative mean-weighted power (added as count * weight / replicates)
    branches: np.ndarray  # int64 count per bin across all replicates

    @classmethod
    def create(cls, spec: _RegionSpec, cfg: BaffleDiagnostics) -> "_SpatialMapAccumulator | None":
        if not cfg.spatial_maps or spec.map_kind is None:
            return None
        n_phi = cfg.azimuth_bins
        phi_edges = np.linspace(0.0, _TWO_PI, n_phi + 1)
        dphi = np.diff(phi_edges)
        za, ra = spec.station_start_zr_mm
        zb, rb = spec.station_end_zr_mm
        if spec.map_kind == "polar":
            n_p = cfg.radial_bins
            edges = np.linspace(ra, rb, n_p + 1)
            # Exact annular sector area: 0.5 * (r_{i+1}^2 - r_i^2) * dphi in mm^2 -> m^2.
            dr2 = edges[1:] ** 2 - edges[:-1] ** 2
            area = 0.5 * dr2[:, None] * dphi[None, :] * _MM2_TO_M2
        else:
            n_p = cfg.axial_bins
            edges = np.linspace(za, zb, n_p + 1)
            slope = 0.0 if spec.slope_dr_dz is None else spec.slope_dr_dz
            r_edges = ra + slope * (edges - za)
            dz = np.diff(edges)
            dr = np.diff(r_edges)
            slant = np.hypot(dz, dr)
            r_mid = 0.5 * (r_edges[:-1] + r_edges[1:])
            # Exact conical frustum sector area: r_mid * slant_length * dphi in mm^2 -> m^2.
            area = (r_mid * slant)[:, None] * dphi[None, :] * _MM2_TO_M2
        return cls(
            spec=spec,
            n_primary=n_p,
            n_phi=n_phi,
            primary_edges_mm=edges,
            phi_edges_rad=phi_edges,
            area_m2=area,
            power_w=np.zeros((n_p, n_phi), dtype=float),
            branches=np.zeros((n_p, n_phi), dtype=np.int64),
        )

    def add(self, pts_local: np.ndarray, weight_w: float, replicates: int):
        if len(pts_local) == 0:
            return
        u, v, z = pts_local[:, 0], pts_local[:, 1], pts_local[:, 2]
        rho = np.hypot(u, v)
        phi = _wrap_phi(u, v)
        if self.spec.map_kind == "polar":
            val = rho
            # Axis point on a solid disk face has undefined azimuth; assign to phi = 0.
            phi = np.where(rho == 0.0, 0.0, phi)
        else:
            val = z
        lo, hi = float(self.primary_edges_mm[0]), float(self.primary_edges_mm[-1])
        tol = 1e-8 * max(1.0, abs(lo), abs(hi))
        if np.any(val < lo - tol) or np.any(val > hi + tol):
            raise ArithmeticError(
                f"Hit coordinate out of bounds for region {self.spec.region_id!r}"
            )
        val_clamped = np.clip(val, lo, hi)
        i_p = np.clip(
            np.searchsorted(self.primary_edges_mm, val_clamped, side="right") - 1,
            0,
            self.n_primary - 1,
        )
        i_phi = np.clip(np.floor(phi * (self.n_phi / _TWO_PI)).astype(np.int64), 0, self.n_phi - 1)
        flat = i_p * self.n_phi + i_phi
        counts = np.bincount(flat, minlength=self.n_primary * self.n_phi)
        self.branches += counts.reshape(self.n_primary, self.n_phi)
        self.power_w += counts.reshape(self.n_primary, self.n_phi) * (weight_w / replicates)

    def to_dict(self, expected_power_w: float, expected_branches: int, emitted_w: float) -> dict[str, Any]:
        if np.any((self.area_m2 <= 0.0) & (self.power_w > 0.0)):
            raise ArithmeticError(f"Nonzero power in zero-area bin on {self.spec.region_id!r}")
        if int(self.branches.sum()) != expected_branches:
            raise ArithmeticError(f"Spatial map branch mismatch on {self.spec.region_id!r}")
        if not np.isclose(
            float(self.power_w.sum()),
            expected_power_w,
            rtol=1e-10,
            atol=1e-15 * max(emitted_w, 1.0),
        ):
            raise ArithmeticError(f"Spatial map power mismatch on {self.spec.region_id!r}")
        irradiance = np.divide(
            self.power_w, self.area_m2, out=np.zeros_like(self.power_w), where=self.area_m2 > 0.0
        )
        coord_name = (
            "local_polar" if self.spec.map_kind == "polar" else "local_axial_azimuth"
        )
        primary_key = "rho_edges_mm" if self.spec.map_kind == "polar" else "z_edges_mm"
        return {
            "coordinate_system": coord_name,
            "shape": [self.n_primary, self.n_phi],
            primary_key: self.primary_edges_mm.tolist(),
            "phi_edges_rad": self.phi_edges_rad.tolist(),
            "power_w": self.power_w.tolist(),
            "area_m2": self.area_m2.tolist(),
            "irradiance_w_m2": np.where(self.area_m2 > 0.0, irradiance, None).tolist(),
            "branches": self.branches.tolist(),
            "total_area_m2": float(self.area_m2.sum()),
            "seam_policy": (
                "phi wrapped to [0, 2*pi); phi == 2*pi wraps to bin 0; "
                "exact axis point (rho == 0) maps to phi = 0 (bin 0)."
            ),
            "zero_hit_note": "Zero sampled power in a bin does not establish physical zero irradiance.",
            "excluded_from_map": (
                "Edge/rim, interior-start, and unclassified contacts carry zero smooth surface area "
                "and are recorded under their dedicated region entries."
            ),
        }


@dataclass
class _FamilyStats:
    watts: np.ndarray
    branches: int = 0


@dataclass
class _RegionAccumulator:
    spec: _RegionSpec
    replicates: int
    order_watts: np.ndarray  # (2, replicates) for scatter_order 0 and 1
    order_branches: list[int] = field(default_factory=lambda: [0, 0])
    families: dict[tuple, _FamilyStats] = field(default_factory=dict)
    edge_breakdown: dict[str, tuple[np.ndarray, list[int]]] = field(default_factory=dict)
    angle_weighted_sum: float = 0.0
    angle_weight_total: float = 0.0
    angle_min: float | None = None
    angle_max: float | None = None
    examples: list[dict[str, Any]] = field(default_factory=list)
    spatial_map: _SpatialMapAccumulator | None = None

    @property
    def total_watts(self) -> np.ndarray:
        return self.order_watts[0] + self.order_watts[1]

    @property
    def total_branches(self) -> int:
        return self.order_branches[0] + self.order_branches[1]


def _region_specs_for_absorber(absorber) -> tuple[str, bool, str | None, list[_RegionSpec]]:
    p = absorber.plate
    if type(p) is baffle_profile.ProfileBaffle:
        prof = p.profile
        specs = []
        for reg in prof.regions():
            za, ra = reg.start_zr
            zb, rb = reg.end_zr
            if reg.kind == "annular_face":
                area_m2 = math.pi * (rb * rb - ra * ra) * _MM2_TO_M2
                map_kind = "polar"
            else:
                slant = math.hypot(zb - za, rb - ra)
                area_m2 = math.pi * (ra + rb) * slant * _MM2_TO_M2
                map_kind = "axial_azimuth"
            specs.append(
                _RegionSpec(
                    region_id=reg.name,
                    kind=reg.kind,
                    segment_index=reg.segment_index if reg.segment_index >= 0 else None,
                    has_unique_normal=True,
                    surface_area_m2=area_m2,
                    station_start_zr_mm=(za, ra),
                    station_end_zr_mm=(zb, rb),
                    slope_dr_dz=reg.slope,
                    map_kind=map_kind,
                )
            )
        specs.extend(
            [
                _RegionSpec("edges", "edge", None, False, 0.0),
                _RegionSpec("interior", "interior", None, False, 0.0),
                _RegionSpec("unclassified", "unclassified", None, False, None),
            ]
        )
        return "profile", True, None, specs

    geom_kind = _is_circular_plate(p)
    if geom_kind is None:
        return (
            "plate_unsupported",
            False,
            (
                "Surface-region classification is only supported for ProfileBaffle and circular "
                "Plate absorbers (outline='ellipse' with equal outer radii, and solid or circular hole)."
            ),
            [_RegionSpec("unclassified", "unclassified", None, False, None)],
        )

    r_out = float(p.outer[0])
    r_in = float(p.hole[0]) if p.opening == "ellipse" else 0.0
    face_kind = "annular_face" if r_in > 0.0 else "disk_face"
    face_area = math.pi * (r_out * r_out - r_in * r_in) * _MM2_TO_M2
    half_t = 0.5 * float(p.thickness)
    specs = [
        _RegionSpec(
            "front_face", face_kind, None, True, face_area, (-half_t, r_in), (-half_t, r_out), None, "polar"
        ),
        _RegionSpec(
            "back_face", face_kind, None, True, face_area, (half_t, r_in), (half_t, r_out), None, "polar"
        ),
    ]
    if p.thickness > 0.0:
        specs.append(
            _RegionSpec(
                "outer_wall",
                "outer_cylinder",
                None,
                True,
                2.0 * math.pi * r_out * p.thickness * _MM2_TO_M2,
                (-half_t, r_out),
                (half_t, r_out),
                0.0,
                "axial_azimuth",
            )
        )
        if r_in > 0.0:
            specs.append(
                _RegionSpec(
                    "bore_0",
                    "bore_cylinder",
                    0,
                    True,
                    2.0 * math.pi * r_in * p.thickness * _MM2_TO_M2,
                    (-half_t, r_in),
                    (half_t, r_in),
                    0.0,
                    "axial_azimuth",
                )
            )
    specs.extend(
        [
            _RegionSpec("edges", "edge", None, False, 0.0),
            _RegionSpec("interior", "interior", None, False, 0.0),
            _RegionSpec("unclassified", "unclassified", None, False, None),
        ]
    )
    return geom_kind, True, None, specs


def _edge_label(absorber, rid: int, seg_idx: int, z_local: float) -> str:
    p = absorber.plate
    if type(p) is bench.Plate and p.thickness == 0.0:
        if rid == baffle_profile.REGION_OUTER_WALL:
            return "outer_rim"
        if rid >= baffle_profile.REGION_BORE_BASE:
            return "bore_rim"
        return "edge_unspecified"
    if rid == baffle_profile.REGION_FRONT_FACE:
        return "front_face_outer_rim"
    if rid == baffle_profile.REGION_BACK_FACE:
        return "back_face_outer_rim"
    if rid >= baffle_profile.REGION_BORE_BASE:
        if type(p) is baffle_profile.ProfileBaffle:
            stations = p.profile.stations
            k = min(range(len(stations)), key=lambda idx: abs(z_local - stations[idx][0]))
            if k == 0:
                return "bore_0_front_rim"
            if k == len(stations) - 1:
                return f"bore_{p.profile.segment_count - 1}_back_rim"
            return f"station_{k}_bore_junction"
        half_t = 0.5 * float(p.thickness)
        return "bore_0_front_rim" if z_local <= 0.0 else "bore_0_back_rim"
    return "edge_unspecified"


def _revision_digest(snapshot_dict: dict[str, Any]) -> str:
    payload = json.dumps(snapshot_dict, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def _format_families(families: dict[tuple, _FamilyStats]) -> list[dict[str, Any]]:
    out = []
    for key in sorted(families):
        fs = families[key]
        out.append(
            {
                "path": [{"component": c, "face": f, "event": k} for c, f, k in key],
                "specular_count": sum(k == "specular" for _, _, k in key),
                "scatter_order": sum(k == "lambertian" for _, _, k in key),
                **_estimate(fs.watts),
                "branches": fs.branches,
            }
        )
    return out


class _AbsorberAccumulator:
    def __init__(self, absorber, snapshot_dict: dict[str, Any], replicates: int, cfg: BaffleDiagnostics):
        self.absorber = absorber
        self.replicates = replicates
        self.cfg = cfg
        self.geometry_revision_sha256 = _revision_digest(snapshot_dict)
        geom_kind, supported, unsupported_reason, specs = _region_specs_for_absorber(absorber)
        self.geometry_type = geom_kind
        self.supported = supported
        self.unsupported_reason = unsupported_reason
        self.region_order = [s.region_id for s in specs]
        self.regions = {
            s.region_id: _RegionAccumulator(
                spec=s,
                replicates=replicates,
                order_watts=np.zeros((2, replicates), dtype=float),
                spatial_map=_SpatialMapAccumulator.create(s, cfg),
            )
            for s in specs
        }
        self.order_watts = np.zeros((2, replicates), dtype=float)
        self.order_branches = [0, 0]
        self.families: dict[tuple, _FamilyStats] = {}
        p = absorber.plate
        cardinal = bench._cardinal_axes(p.az, p.el, p.roll)
        self.axes = p.axes if cardinal is None else cardinal
        self.center = np.asarray(p.center, dtype=float)
        self._smooth_names = (
            absorber.plate.profile.region_names
            if type(absorber.plate) is baffle_profile.ProfileBaffle
            else None
        )

    def _map_region_key(self, rid: int, nk: int) -> str:
        if not self.supported:
            return "unclassified"
        if nk == baffle_profile.NORMAL_INTERIOR:
            return "interior"
        if nk == baffle_profile.NORMAL_EDGE:
            return "edges"
        if nk == baffle_profile.NORMAL_SMOOTH and rid >= 0:
            if self._smooth_names is not None:
                key = self._smooth_names[rid]
            elif rid == baffle_profile.REGION_FRONT_FACE:
                key = "front_face"
            elif rid == baffle_profile.REGION_BACK_FACE:
                key = "back_face"
            elif rid == baffle_profile.REGION_OUTER_WALL:
                key = "outer_wall"
            elif rid == baffle_profile.REGION_BORE_BASE:
                key = "bore_0"
            else:
                return "unclassified"
            return key if key in self.regions else "unclassified"
        return "unclassified"

    def record(self, replicate: int, path: tuple, hit_meta: AbsorberHitMeta):
        terminal = path[-1]
        samples = terminal.samples
        n = len(samples)
        if n == 0:
            return
        weight = float(terminal.weight)
        key = tuple(e.key for e in path)
        scatter_order = sum(k == "lambertian" for _, _, k in key)
        if scatter_order not in (0, 1):
            raise AssertionError(f"Unexpected scatter order {scatter_order} on absorber hit")
        specular_count = sum(k == "specular" for _, _, k in key)

        total_power = n * weight
        self.order_watts[scatter_order, replicate] += total_power
        self.order_branches[scatter_order] += n
        if key not in self.families:
            self.families[key] = _FamilyStats(np.zeros(self.replicates, dtype=float))
        self.families[key].watts[replicate] += total_power
        self.families[key].branches += n

        pts_w = terminal.points
        pts_loc = (pts_w - self.center) @ self.axes
        prev_samples = path[-2].samples
        if prev_samples.size > 1 and np.any(prev_samples[1:] <= prev_samples[:-1]):
            raise AssertionError("Parent event samples must be strictly ascending for searchsorted.")
        pos = np.searchsorted(prev_samples, samples)
        if np.any(pos >= prev_samples.size) or not np.array_equal(prev_samples[pos], samples):
            raise AssertionError("Terminal samples do not match parent event samples.")
        incoming = path[-2].outgoing[pos]
        prefix = f"{replicate}"

        # Group indices by destination region key so each branch is accounted for exactly once.
        groups: dict[str, list[int]] = {}
        rids = hit_meta.region_id
        nks = hit_meta.normal_kind
        for row in range(n):
            rkey = self._map_region_key(int(rids[row]), int(nks[row]))
            groups.setdefault(rkey, []).append(row)

        for rkey, row_list in groups.items():
            idx = np.asarray(row_list, dtype=np.int64)
            cnt = len(idx)
            grp_power = cnt * weight
            reg = self.regions[rkey]
            reg.order_watts[scatter_order, replicate] += grp_power
            reg.order_branches[scatter_order] += cnt
            if key not in reg.families:
                reg.families[key] = _FamilyStats(np.zeros(self.replicates, dtype=float))
            reg.families[key].watts[replicate] += grp_power
            reg.families[key].branches += cnt

            sub_loc = pts_loc[idx]
            if reg.spatial_map is not None:
                reg.spatial_map.add(sub_loc, weight, self.replicates)

            if rkey == "edges":
                for local_row in idx:
                    elabel = _edge_label(
                        self.absorber,
                        int(rids[local_row]),
                        int(hit_meta.segment_index[local_row]),
                        float(pts_loc[local_row, 2]),
                    )
                    if elabel not in reg.edge_breakdown:
                        reg.edge_breakdown[elabel] = (np.zeros(self.replicates, dtype=float), [0])
                    eb_w, eb_c = reg.edge_breakdown[elabel]
                    eb_w[replicate] += weight
                    eb_c[0] += 1

            if reg.spec.has_unique_normal:
                nw = hit_meta.normal_world[idx]
                inc_sub = incoming[idx]
                cos_t = np.clip(-np.einsum("ij,ij->i", inc_sub, nw), -1.0, 1.0)
                angles = np.degrees(np.arccos(cos_t))
                reg.angle_weighted_sum += float(angles.sum()) * weight
                reg.angle_weight_total += grp_power
                amin = float(angles.min())
                amax = float(angles.max())
                reg.angle_min = amin if reg.angle_min is None else min(reg.angle_min, amin)
                reg.angle_max = amax if reg.angle_max is None else max(reg.angle_max, amax)

            left = self.cfg.examples_per_region - len(reg.examples)
            if left > 0:
                for local_row in idx[:left]:
                    sample = int(samples[local_row])
                    branch = f"{prefix}/{sample}/" + "/".join(e.kind for e in path)
                    ploc = pts_loc[local_row]
                    rho = float(math.hypot(ploc[0], ploc[1]))
                    phi_rad = (
                        float(_wrap_phi(np.array([ploc[0]]), np.array([ploc[1]]))[0])
                        if rho > 0.0
                        else None
                    )
                    nk_int = int(nks[local_row])
                    is_smooth = nk_int == baffle_profile.NORMAL_SMOOTH and reg.spec.has_unique_normal
                    inc_vec = incoming[local_row]
                    if is_smooth:
                        nloc = hit_meta.normal_local[local_row]
                        nwor = hit_meta.normal_world[local_row]
                        ct = max(-1.0, min(1.0, float(-np.dot(inc_vec, nwor))))
                        ang_deg = math.degrees(math.acos(ct))
                        nloc_out = nloc.tolist()
                        nwor_out = nwor.tolist()
                    else:
                        ang_deg = None
                        nloc_out = None
                        nwor_out = None
                    detail = (
                        _edge_label(
                            self.absorber,
                            int(rids[local_row]),
                            int(hit_meta.segment_index[local_row]),
                            float(ploc[2]),
                        )
                        if rkey == "edges"
                        else None
                    )
                    reg.examples.append(
                        {
                            "replicate": replicate,
                            "launch": sample,
                            "branch": branch,
                            "scatter_order": scatter_order,
                            "specular_count": specular_count,
                            "weight_w": weight,
                            "position_world_mm": pts_w[local_row].tolist(),
                            "position_local_mm": ploc.tolist(),
                            "local_coords": {
                                "rho_mm": rho,
                                "phi_rad": phi_rad,
                                "z_mm": float(ploc[2]),
                            },
                            "incoming_direction_world": inc_vec.tolist(),
                            "normal_kind": _NORMAL_KIND_NAMES[nk_int],
                            "normal_local": nloc_out,
                            "normal_world": nwor_out,
                            "incidence_angle_deg": ang_deg,
                            "contact_detail": detail,
                        }
                    )

    def to_dict(self, family_absorbed_watts: np.ndarray, emitted_w: float) -> dict[str, Any]:
        comp_watts = self.order_watts[0] + self.order_watts[1]
        ledger_res = family_absorbed_watts - comp_watts
        tol = 1e-10 * emitted_w if emitted_w > 0.0 else 0.0
        if float(np.max(np.abs(ledger_res))) > tol:
            raise ArithmeticError(
                f"Absorber {self.absorber.id!r} power does not match ledger families"
            )

        reg_sum = np.zeros(self.replicates, dtype=float)
        regions_out = {}
        notes = []
        for rkey in self.region_order:
            reg = self.regions[rkey]
            tw = reg.total_watts
            reg_sum += tw
            est = _estimate(tw)
            mean_ang = (
                reg.angle_weighted_sum / reg.angle_weight_total
                if reg.spec.has_unique_normal and reg.angle_weight_total > 0.0
                else None
            )
            entry: dict[str, Any] = {
                "region_id": rkey,
                "kind": reg.spec.kind,
                "segment_index": reg.spec.segment_index,
                "has_unique_normal": reg.spec.has_unique_normal,
                "material_model": "perfect_absorber",
                "surface_area_m2": reg.spec.surface_area_m2,
                "station_start_zr_mm": (
                    list(reg.spec.station_start_zr_mm)
                    if reg.spec.station_start_zr_mm is not None
                    else None
                ),
                "station_end_zr_mm": (
                    list(reg.spec.station_end_zr_mm)
                    if reg.spec.station_end_zr_mm is not None
                    else None
                ),
                "slope_dr_dz": reg.spec.slope_dr_dz,
                "incident_w": est["power_w"],
                "absorbed_w": est["power_w"],
                "replicate_w": est["replicate_w"],
                "standard_error_w": est["standard_error_w"],
                "branches": reg.total_branches,
                "unscattered": _power_block(reg.order_watts[0], reg.order_branches[0]),
                "first_scattered": _power_block(reg.order_watts[1], reg.order_branches[1]),
                "families": _format_families(reg.families),
                "incidence_angle_deg": {
                    "weighted_mean": mean_ang,
                    "min": reg.angle_min,
                    "max": reg.angle_max,
                },
                "examples": reg.examples,
                "spatial_map": (
                    reg.spatial_map.to_dict(est["power_w"], reg.total_branches, emitted_w)
                    if reg.spatial_map is not None
                    else None
                ),
            }
            if rkey == "edges":
                entry["edge_breakdown"] = {
                    elabel: {
                        **_power_block(ew, ec[0]),
                    }
                    for elabel, (ew, ec) in sorted(reg.edge_breakdown.items())
                }
            regions_out[rkey] = entry

        surf_res = comp_watts - reg_sum
        if float(np.max(np.abs(surf_res))) > tol:
            raise ArithmeticError(
                f"Region power sum mismatch on absorber {self.absorber.id!r}"
            )

        total_branches = self.order_branches[0] + self.order_branches[1]
        if total_branches == 0:
            notes.append(
                f"{self.absorber.id} has no sampled absorbed hits. "
                "This does not establish zero physical illumination."
            )
        if not self.supported and self.unsupported_reason:
            notes.append(self.unsupported_reason)
        if self.regions.get("edges") and self.regions["edges"].total_branches > 0:
            notes.append(
                f"{self.absorber.id} recorded {self.regions['edges'].total_branches} edge/rim "
                "contact(s) with no unique outward normal."
            )
        if self.regions.get("interior") and self.regions["interior"].total_branches > 0:
            notes.append(
                f"{self.absorber.id} recorded {self.regions['interior'].total_branches} "
                "interior/coplanar contact(s) with no unique outward normal."
            )
        if self.supported and self.regions["unclassified"].total_branches > 0:
            notes.append(
                f"{self.absorber.id} recorded {self.regions['unclassified'].total_branches} "
                "unclassified contact(s) where surface classification disagreed or was unresolved."
            )

        comp_est = _estimate(comp_watts)
        return {
            "component_id": self.absorber.id,
            "name": self.absorber.plate.name,
            "geometry_type": self.geometry_type,
            "geometry_revision_sha256": self.geometry_revision_sha256,
            "surface_classification_supported": self.supported,
            "unsupported_reason": self.unsupported_reason,
            "perfectly_absorbing": True,
            "observable_note": (
                "Incident and absorbed optical power on this component (W). "
                "Distinct from detector-specific removed contribution (blocked power)."
            ),
            "incident_w": comp_est["power_w"],
            "absorbed_w": comp_est["power_w"],
            "replicate_w": comp_est["replicate_w"],
            "standard_error_w": comp_est["standard_error_w"],
            "branches": total_branches,
            "unscattered": _power_block(self.order_watts[0], self.order_branches[0]),
            "first_scattered": _power_block(self.order_watts[1], self.order_branches[1]),
            "families": _format_families(self.families),
            "region_ids": list(self.region_order),
            "regions": regions_out,
            "surface_conservation_residual_w": surf_res.tolist(),
            "ledger_absorber_residual_w": ledger_res.tolist(),
            "diagnostics": notes,
        }


class IlluminationTracker:
    """Bounded-memory per-absorber surface illumination tracker for one trace run."""

    def __init__(self, scene, settings, snapshot: dict[str, Any], cfg: BaffleDiagnostics):
        from .model import Absorber

        self.cfg = cfg
        self.replicates = settings.replicates
        snap_by_id = {
            s["id"]: s for s in snapshot["surfaces"] if s.get("kind") == "Absorber"
        }
        self.absorbers = {
            s.id: _AbsorberAccumulator(s, snap_by_id[s.id], settings.replicates, cfg)
            for s in scene.surfaces
            if isinstance(s, Absorber)
        }

    def record(self, replicate: int, path: tuple, hit_meta: AbsorberHitMeta):
        self.absorbers[path[-1].component].record(replicate, path, hit_meta)

    def result(self, ledger_families: dict, emitted_w: float) -> dict[str, Any]:
        out = {}
        for aid, acc in self.absorbers.items():
            fam_watts = np.zeros(self.replicates, dtype=float)
            for key, fam in ledger_families.items():
                if key[-1] == (aid, "material", "absorb"):
                    fam_watts += fam.watts
            out[aid] = acc.to_dict(fam_watts, emitted_w)
        return {
            "baffle_illumination_schema": ILLUMINATION_SCHEMA,
            "baffle_illumination_config": asdict(self.cfg),
            "absorbers": out,
        }
