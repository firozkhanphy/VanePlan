"""Parametric rotationally symmetric baffles with piecewise-linear internal bores.

Coordinates are in mm, orientation angles in degrees. Uses the same local frame
convention as ``bench.py``: columns of ``axes`` are (u, v, z) where z is along
the component normal (at az=el=roll=0, local (u, v, z) aligns with world (+Y, +Z, +X)).

Solid definition for radial coordinate rho = sqrt(u**2 + v**2):
    z_0 <= z <= z_n   and   r_inner(z) <= rho <= outer_radius

where r_inner(z) linearly interpolates ordered stations (z_0, r_0), ..., (z_n, r_n)
with strictly increasing z_i and 0 < r_i < outer_radius.

Excluded in this increment (rejected explicitly at validation time):
  - Variable outer profiles (constant circular outer radius only).
  - Non-monotonic or duplicate axial stations (e.g. vertical internal steps/undercuts).
  - Zero or negative bore radii, zero overall thickness, or zero radial wall thickness.
  - Arbitrary CAD/B-rep solids, non-axisymmetric bevels, reflections, BRDF scattering.
"""

from __future__ import annotations

import functools
import math
from dataclasses import dataclass
from decimal import Decimal, localcontext
from fractions import Fraction

import numpy as np

Vec = tuple[float, float, float]
Station = tuple[float, float]
PROFILE_SCHEMA = "vaneplan.profile/1"
_MAX_COORD = 1e8
_EXACT_PREC = 140

NORMAL_NONE = 0
NORMAL_SMOOTH = 1
NORMAL_EDGE = 2
NORMAL_INTERIOR = 3

REGION_INTERIOR = -2
REGION_MISS = -1
REGION_FRONT_FACE = 0
REGION_BACK_FACE = 1
REGION_OUTER_WALL = 2
REGION_BORE_BASE = 3


def _check_numbers(values, label="value"):
    for x in values:
        if type(x) not in (int, float) or not math.isfinite(x) or abs(x) > _MAX_COORD:
            raise ValueError(f"Expected finite numeric {label} within ±100 million.")


def _check_vec3(v, label="vector"):
    if not isinstance(v, (tuple, list)) or len(v) != 3:
        raise ValueError(f"Expected 3 coordinates for {label}.")
    _check_numbers(v, label)
    return (float(v[0]), float(v[1]), float(v[2]))


def _frame(az: float, el: float, roll: float = 0.0) -> np.ndarray:
    a, e, r = np.radians([az, el, roll])
    ca, ce, cr = np.cos([a, e, r])
    sa, se, sr = np.sin([a, e, r])
    u = np.array([-sa, ca, 0.0])
    v = np.array([-ca * se, -sa * se, ce])
    n = np.array([ca * ce, sa * ce, se])
    return np.column_stack((u * cr + v * sr, v * cr - u * sr, n))


def _cardinal_trig(deg: float):
    if deg % 90.0 != 0.0:
        return None
    q = int(deg // 90.0) % 4
    return ((1, 0), (0, 1), (-1, 0), (0, -1))[q]


def _cardinal_normal(az: float, el: float):
    ta, te = _cardinal_trig(az), _cardinal_trig(el)
    if ta is None or te is None:
        return None
    ca, sa = ta
    ce, se = te
    return (ca * ce, sa * ce, se)


def _axisymmetric_basis_for_cardinal_normal(n_int: tuple[int, int, int]) -> np.ndarray:
    """Exact integer right-handed (u, v, n) matrix for a cardinal normal."""
    if n_int == (1, 0, 0):
        return np.array([[0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
    if n_int == (-1, 0, 0):
        return np.array([[0.0, 0.0, -1.0], [-1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
    if n_int == (0, 1, 0):
        return np.array([[-1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, 1.0, 0.0]])
    if n_int == (0, -1, 0):
        return np.array([[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [0.0, 1.0, 0.0]])
    if n_int == (0, 0, 1):
        return np.array([[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
    return np.array([[0.0, 1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, -1.0]])


@functools.lru_cache(maxsize=64)
def _decimal_pi(prec: int) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = prec + 20

        def atan_inv(n: int) -> Decimal:
            inv_n = Decimal(1) / Decimal(n)
            inv_n2 = inv_n * inv_n
            term = inv_n
            total = term
            k = 1
            while True:
                term = -term * inv_n2
                step = term / Decimal(2 * k + 1)
                nxt = total + step
                if nxt == total:
                    break
                total = nxt
                k += 1
            return total

        pi_d = Decimal(4) * (Decimal(4) * atan_inv(5) - atan_inv(239))
    return +pi_d


def _decimal_cos_sin(deg: float) -> tuple[Decimal, Decimal]:
    exact = _cardinal_trig(deg)
    if exact is not None:
        return Decimal(exact[0]), Decimal(exact[1])
    with localcontext() as ctx:
        ctx.prec = _EXACT_PREC + 20
        pi_d = _decimal_pi(_EXACT_PREC)
        deg_d = Decimal.from_float(float(deg))
        quads = int((deg_d / Decimal(90)).to_integral_value())
        rem_deg = deg_d - Decimal(90) * Decimal(quads)
        x = rem_deg * pi_d / Decimal(180)
        x2 = x * x
        c_val = Decimal(1)
        s_val = x
        tc = Decimal(1)
        ts = x
        k = 1
        while True:
            tc = -tc * x2 / Decimal((2 * k - 1) * (2 * k))
            ts = -ts * x2 / Decimal((2 * k) * (2 * k + 1))
            nc = c_val + tc
            ns = s_val + ts
            if nc == c_val and ns == s_val:
                break
            c_val = nc
            s_val = ns
            k += 1
        q = quads % 4
        if q == 0:
            res = (c_val, s_val)
        elif q == 1:
            res = (-s_val, c_val)
        elif q == 2:
            res = (-c_val, -s_val)
        else:
            res = (s_val, -c_val)
    return +res[0], +res[1]


@functools.lru_cache(maxsize=64)
def _exact_frame_decimal(az: float, el: float, roll: float):
    ca, sa = _decimal_cos_sin(az)
    ce, se = _decimal_cos_sin(el)
    cr, sr = _decimal_cos_sin(roll)
    u0 = (-sa, ca, Decimal(0))
    v0 = (-ca * se, -sa * se, ce)
    n = (ca * ce, sa * ce, se)
    u = tuple(u0[i] * cr + v0[i] * sr for i in range(3))
    v = tuple(v0[i] * cr - u0[i] * sr for i in range(3))
    return u, v, n


def _cross3(p, q):
    return (
        p[1] * q[2] - p[2] * q[1],
        p[2] * q[0] - p[0] * q[2],
        p[0] * q[1] - p[1] * q[0],
    )


def _dot3(p, q):
    return p[0] * q[0] + p[1] * q[1] + p[2] * q[2]


@dataclass(frozen=True)
class ProfileRegion:
    """Metadata describing one smooth surface region of an axisymmetric profile."""

    region_id: int
    name: str
    kind: str  # "annular_face" | "outer_cylinder" | "bore_cylinder" | "bore_cone"
    segment_index: int  # -1 for faces/outer wall, 0..M-1 for bore segments
    start_zr: tuple[float, float]
    end_zr: tuple[float, float]
    slope: float | None  # dr/dz for bore segments, else None


@dataclass(frozen=True)
class AxisymmetricProfile:
    """Rotationally symmetric baffle solid with constant circular outer radius.

    Internal bore is a piecewise-linear function r_inner(z) defined by ordered
    stations ((z0, r0), (z1, r1), ..., (zn, rn)) in mm with strictly increasing z.
    Convenience constructors place the local origin at the axial midpoint z = 0.
    """

    outer_radius: float
    stations: tuple[Station, ...]

    def __post_init__(self):
        _check_numbers([self.outer_radius], "outer_radius")
        r_out = float(self.outer_radius)
        if r_out <= 0.0:
            raise ValueError("outer_radius must be strictly positive.")
        if not isinstance(self.stations, (tuple, list)) or len(self.stations) < 2:
            raise ValueError("Provide at least two ordered (z, r) bore stations.")
        if len(self.stations) > 256:
            raise ValueError("Profile supports up to 256 bore stations.")
        clean = []
        for idx, st in enumerate(self.stations):
            if not isinstance(st, (tuple, list)) or len(st) != 2:
                raise ValueError(f"Station {idx} must be a (z, r) pair.")
            _check_numbers(st, f"station {idx}")
            z_val, r_val = float(st[0]), float(st[1])
            if r_val <= 0.0:
                raise ValueError(f"Station {idx} bore radius must be positive.")
            if r_val >= r_out:
                raise ValueError(
                    f"Station {idx} bore radius ({r_val}) must be strictly less than "
                    f"outer_radius ({r_out})."
                )
            if clean and z_val <= clean[-1][0]:
                raise ValueError(
                    f"Axial station coordinates must be strictly increasing "
                    f"(station {idx}: {z_val} <= {clean[-1][0]}). "
                    "Vertical internal steps and degenerate segments are not supported."
                )
            clean.append((z_val, r_val))
        if clean[-1][0] - clean[0][0] <= 0.0:
            raise ValueError("Profile overall thickness must be strictly positive.")
        object.__setattr__(self, "outer_radius", r_out)
        object.__setattr__(self, "stations", tuple(clean))

    # -- Convenience constructors (all centered at axial midpoint z = 0) --

    @classmethod
    def cylinder(cls, outer_radius: float, bore_radius: float, thickness: float) -> "AxisymmetricProfile":
        _check_numbers([thickness], "thickness")
        if thickness <= 0.0:
            raise ValueError("thickness must be strictly positive.")
        h = 0.5 * float(thickness)
        r = float(bore_radius)
        return cls(float(outer_radius), ((-h, r), (h, r)))

    @classmethod
    def cone(
        cls,
        outer_radius: float,
        front_radius: float,
        back_radius: float,
        thickness: float,
    ) -> "AxisymmetricProfile":
        _check_numbers([thickness], "thickness")
        if thickness <= 0.0:
            raise ValueError("thickness must be strictly positive.")
        h = 0.5 * float(thickness)
        return cls(float(outer_radius), ((-h, float(front_radius)), (h, float(back_radius))))

    @classmethod
    def single_bevel(
        cls,
        outer_radius: float,
        bore_radius: float,
        bevel_radius: float,
        thickness: float,
        *,
        bevel_length: float | None = None,
        side: str = "back",
    ) -> "AxisymmetricProfile":
        _check_numbers([thickness], "thickness")
        if thickness <= 0.0:
            raise ValueError("thickness must be strictly positive.")
        if side not in ("front", "back"):
            raise ValueError("side must be 'front' or 'back'.")
        t = float(thickness)
        bl = t if bevel_length is None else float(bevel_length)
        _check_numbers([bl], "bevel_length")
        if bl <= 0.0 or bl > t:
            raise ValueError("bevel_length must lie in (0, thickness].")
        h = 0.5 * t
        r_b = float(bore_radius)
        r_v = float(bevel_radius)
        if bl == t:
            stations = ((-h, r_v), (h, r_b)) if side == "front" else ((-h, r_b), (h, r_v))
        elif side == "back":
            stations = ((-h, r_b), (h - bl, r_b), (h, r_v))
        else:
            stations = ((-h, r_v), (-h + bl, r_b), (h, r_b))
        return cls(float(outer_radius), stations)

    @classmethod
    def double_bevel(
        cls,
        outer_radius: float,
        bore_radius: float,
        front_radius: float,
        back_radius: float,
        thickness: float,
        *,
        land_thickness: float = 0.0,
        front_bevel_length: float | None = None,
        back_bevel_length: float | None = None,
    ) -> "AxisymmetricProfile":
        _check_numbers([thickness, land_thickness], "double_bevel dimension")
        t = float(thickness)
        land = float(land_thickness)
        if t <= 0.0:
            raise ValueError("thickness must be strictly positive.")
        if land < 0.0 or land >= t:
            raise ValueError("land_thickness must lie in [0, thickness).")
        rem = t - land
        if front_bevel_length is None and back_bevel_length is None:
            lf = 0.5 * rem
            lb = 0.5 * rem
        elif front_bevel_length is None:
            _check_numbers([back_bevel_length], "back_bevel_length")
            lb = float(back_bevel_length)
            lf = rem - lb
        elif back_bevel_length is None:
            _check_numbers([front_bevel_length], "front_bevel_length")
            lf = float(front_bevel_length)
            lb = rem - lf
        else:
            _check_numbers([front_bevel_length, back_bevel_length], "bevel length")
            lf = float(front_bevel_length)
            lb = float(back_bevel_length)
            if abs((lf + land + lb) - t) > 1e-12 * max(1.0, t):
                raise ValueError("front_bevel_length + land_thickness + back_bevel_length must equal thickness.")
        if lf <= 0.0 or lb <= 0.0:
            raise ValueError("Both bevel lengths must be strictly positive.")
        h = 0.5 * t
        r_b = float(bore_radius)
        r_f = float(front_radius)
        r_k = float(back_radius)
        if front_bevel_length is None and back_bevel_length is None:
            z_f = -0.5 * land
            z_k = 0.5 * land
        else:
            z_f = -h + lf
            z_k = h - lb
        if land == 0.0:
            stations = ((-h, r_f), (z_f, r_b), (h, r_k))
        else:
            stations = ((-h, r_f), (z_f, r_b), (z_k, r_b), (h, r_k))
        return cls(float(outer_radius), stations)

    @classmethod
    def knife_edge(
        cls,
        outer_radius: float,
        bore_radius: float,
        outer_bore_radius: float,
        thickness: float,
        edge_thickness: float,
        *,
        side: str = "both",
    ) -> "AxisymmetricProfile":
        """Create a beveled knife-edge baffle with explicit finite manufacturing edge land."""
        _check_numbers([thickness, edge_thickness], "knife_edge dimension")
        if side not in ("both", "front", "back"):
            raise ValueError("side must be 'both', 'front', or 'back'.")
        if edge_thickness < 0.0 or edge_thickness >= thickness:
            raise ValueError("edge_thickness must lie in [0, thickness).")
        if side == "both":
            return cls.double_bevel(
                outer_radius,
                bore_radius,
                outer_bore_radius,
                outer_bore_radius,
                thickness,
                land_thickness=edge_thickness,
            )
        if edge_thickness == 0.0:
            return cls.single_bevel(outer_radius, bore_radius, outer_bore_radius, thickness, side=side)
        return cls.single_bevel(
            outer_radius,
            bore_radius,
            outer_bore_radius,
            thickness,
            bevel_length=thickness - edge_thickness,
            side=side,
        )

    @classmethod
    def custom(cls, outer_radius: float, stations) -> "AxisymmetricProfile":
        return cls(outer_radius, tuple((float(z), float(r)) for z, r in stations))

    def centered(self) -> "AxisymmetricProfile":
        """Return an equivalent profile shifted so z_min + z_max == 0."""
        mid = self.axial_midpoint
        if mid == 0.0:
            return self
        return AxisymmetricProfile(self.outer_radius, tuple((z - mid, r) for z, r in self.stations))

    # -- Geometric metadata --

    @property
    def z_min(self) -> float:
        return self.stations[0][0]

    @property
    def z_max(self) -> float:
        return self.stations[-1][0]

    @property
    def thickness(self) -> float:
        return self.z_max - self.z_min

    @property
    def axial_midpoint(self) -> float:
        return 0.5 * (self.z_min + self.z_max)

    @property
    def is_centered(self) -> bool:
        return abs(self.z_min + self.z_max) <= 1e-12 * max(1.0, self.thickness)

    @property
    def min_bore_radius(self) -> float:
        return min(r for _, r in self.stations)

    @property
    def max_bore_radius(self) -> float:
        return max(r for _, r in self.stations)

    @property
    def segment_count(self) -> int:
        return len(self.stations) - 1

    @property
    def region_names(self) -> tuple[str, ...]:
        return ("front_face", "back_face", "outer_wall") + tuple(
            f"bore_{i}" for i in range(self.segment_count)
        )

    def bounds_local(self) -> tuple[Vec, Vec]:
        r = self.outer_radius
        return ((-r, -r, self.z_min), (r, r, self.z_max))

    def bore_radius(self, z):
        """Linearly interpolated internal bore radius r_inner(z) for z in [z_min, z_max]."""
        arr = np.asarray(z, dtype=float)
        if not np.all(np.isfinite(arr)):
            raise ValueError("Expected finite axial coordinates.")
        if np.any(arr < self.z_min) or np.any(arr > self.z_max):
            raise ValueError("Axial coordinate lies outside [z_min, z_max].")
        zs = np.array([s[0] for s in self.stations], dtype=float)
        rs = np.array([s[1] for s in self.stations], dtype=float)
        out = np.interp(arr, zs, rs)
        return float(out) if np.ndim(z) == 0 else out

    def regions(self) -> tuple[ProfileRegion, ...]:
        r_out = self.outer_radius
        z0, r0 = self.stations[0]
        zn, rn = self.stations[-1]
        items = [
            ProfileRegion(REGION_FRONT_FACE, "front_face", "annular_face", -1, (z0, r0), (z0, r_out), None),
            ProfileRegion(REGION_BACK_FACE, "back_face", "annular_face", -1, (zn, rn), (zn, r_out), None),
            ProfileRegion(REGION_OUTER_WALL, "outer_wall", "outer_cylinder", -1, (z0, r_out), (zn, r_out), None),
        ]
        for i in range(self.segment_count):
            za, ra = self.stations[i]
            zb, rb = self.stations[i + 1]
            slope = (rb - ra) / (zb - za)
            kind = "bore_cylinder" if ra == rb else "bore_cone"
            items.append(
                ProfileRegion(REGION_BORE_BASE + i, f"bore_{i}", kind, i, (za, ra), (zb, rb), slope)
            )
        return tuple(items)

    def meridional_polygon(self) -> tuple[Station, ...]:
        """Closed ordered (z, rho) polygon bounding the solid meridional cross-section."""
        return self.stations + ((self.z_max, self.outer_radius), (self.z_min, self.outer_radius))

    def _segment_arrays(self):
        """Return (a_zr[K,2], b_zr[K,2], region_ids[K], seg_idx[K]) for all boundary segments."""
        r_out = self.outer_radius
        z0, r0 = self.stations[0]
        zn, rn = self.stations[-1]
        a_list = [(z0, r0), (zn, rn), (z0, r_out)]
        b_list = [(z0, r_out), (zn, r_out), (zn, r_out)]
        reg_ids = [REGION_FRONT_FACE, REGION_BACK_FACE, REGION_OUTER_WALL]
        seg_idx = [-1, -1, -1]
        for i in range(self.segment_count):
            a_list.append(self.stations[i])
            b_list.append(self.stations[i + 1])
            reg_ids.append(REGION_BORE_BASE + i)
            seg_idx.append(i)
        return (
            np.asarray(a_list, dtype=float),
            np.asarray(b_list, dtype=float),
            np.asarray(reg_ids, dtype=np.int32),
            np.asarray(seg_idx, dtype=np.int32),
        )

    def tessellate(self, radial_segments: int = 64) -> dict:
        """Build a derived visualization mesh in local mm (never used by analysis kernels)."""
        if type(radial_segments) is not int or radial_segments < 8 or radial_segments > 1024:
            raise ValueError("radial_segments must be an integer in [8, 1024].")
        angles = np.linspace(0.0, 2.0 * math.pi, radial_segments, endpoint=False)
        ca = np.cos(angles)
        sa = np.sin(angles)

        verts = []
        faces = []
        face_regions = []
        face_normals = []

        def add_frustum_band(z_a, r_a, z_b, r_b, reg_id, outward_sign):
            # Outward normal points along +rho for outer wall, (-rho, slope) for bore wall.
            base = len(verts)
            for c, s in zip(ca, sa):
                verts.append((r_a * c, r_a * s, z_a))
            for c, s in zip(ca, sa):
                verts.append((r_b * c, r_b * s, z_b))
            slope = (r_b - r_a) / (z_b - z_a) if z_b != z_a else 0.0
            n_scale = math.hypot(1.0, slope)
            for j in range(radial_segments):
                jn = (j + 1) % radial_segments
                i0, i1 = base + j, base + jn
                i2, i3 = base + radial_segments + j, base + radial_segments + jn
                mid_ang = 2.0 * math.pi * (j + 0.5) / radial_segments
                mc, ms = math.cos(mid_ang), math.sin(mid_ang)
                if z_b == z_a:
                    nz = outward_sign
                    nr = 0.0
                else:
                    nr = outward_sign / n_scale
                    nz = (-outward_sign * slope) / n_scale
                nvec = (nr * mc, nr * ms, nz)
                if outward_sign > 0:
                    tri_a = (i0, i1, i3)
                    tri_b = (i0, i3, i2)
                else:
                    tri_a = (i0, i3, i1)
                    tri_b = (i0, i2, i3)
                faces.extend((tri_a, tri_b))
                face_regions.extend((reg_id, reg_id))
                face_normals.extend((nvec, nvec))

        z0, r0 = self.stations[0]
        zn, rn = self.stations[-1]
        r_out = self.outer_radius
        add_frustum_band(z0, r0, z0, r_out, REGION_FRONT_FACE, -1.0)
        add_frustum_band(zn, rn, zn, r_out, REGION_BACK_FACE, 1.0)
        add_frustum_band(z0, r_out, zn, r_out, REGION_OUTER_WALL, 1.0)
        for i in range(self.segment_count):
            za, ra = self.stations[i]
            zb, rb = self.stations[i + 1]
            add_frustum_band(za, ra, zb, rb, REGION_BORE_BASE + i, -1.0)

        return {
            "vertices": np.asarray(verts, dtype=float),
            "faces": np.asarray(faces, dtype=np.int32),
            "region_ids": np.asarray(face_regions, dtype=np.int32),
            "face_normals": np.asarray(face_normals, dtype=float),
            "region_names": self.region_names,
            "provenance": {
                "generator": "axisymmetric_revolve",
                "radial_segments": radial_segments,
                "units": "mm",
                "analysis_authoritative": False,
            },
        }

    def to_dict(self) -> dict:
        return {
            "schema": PROFILE_SCHEMA,
            "outer_radius": self.outer_radius,
            "stations": [[z, r] for z, r in self.stations],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AxisymmetricProfile":
        if not isinstance(data, dict):
            raise TypeError("Expected a profile dictionary.")
        if data.get("schema", PROFILE_SCHEMA) != PROFILE_SCHEMA:
            raise ValueError(f"Unsupported profile schema: {data.get('schema')!r}.")
        extra = set(data) - {"schema", "outer_radius", "stations"}
        if extra:
            raise ValueError(f"Unknown profile fields: {sorted(extra)}.")
        if "outer_radius" not in data or "stations" not in data:
            raise ValueError("Profile requires outer_radius and stations.")
        return cls(data["outer_radius"], data["stations"])


@dataclass(frozen=True)
class ProfileBaffle:
    """Placed and oriented rotationally symmetric baffle component (mm, degrees)."""

    name: str
    center: Vec
    profile: AxisymmetricProfile
    az: float = 0.0
    el: float = 0.0
    roll: float = 0.0
    enabled: bool = True

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name.strip() or len(self.name) > 80:
            raise ValueError("Use a nonempty name up to 80 characters.")
        if type(self.enabled) is not bool:
            raise ValueError("Use a boolean for enabled.")
        if not isinstance(self.profile, AxisymmetricProfile):
            raise TypeError("profile must be an AxisymmetricProfile.")
        object.__setattr__(self, "center", _check_vec3(self.center, "center"))
        _check_numbers([self.az, self.el, self.roll], "orientation")
        object.__setattr__(self, "az", float(self.az))
        object.__setattr__(self, "el", float(self.el))
        object.__setattr__(self, "roll", float(self.roll))

    @property
    def axes(self) -> np.ndarray:
        return _frame(self.az, self.el, self.roll)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "center": list(self.center),
            "az": self.az,
            "el": self.el,
            "roll": self.roll,
            "enabled": self.enabled,
            "profile": self.profile.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ProfileBaffle":
        if not isinstance(data, dict):
            raise TypeError("Expected a ProfileBaffle JSON object.")
        allowed = {"name", "center", "az", "el", "roll", "enabled", "profile"}
        extra = set(data) - allowed
        if extra:
            raise ValueError(f"Unknown ProfileBaffle fields: {sorted(extra)}.")
        if "name" not in data or "center" not in data or "profile" not in data:
            raise ValueError("ProfileBaffle requires name, center and profile.")
        return cls(
            name=data["name"],
            center=tuple(data["center"]),
            profile=AxisymmetricProfile.from_dict(data["profile"]),
            az=data.get("az", 0.0),
            el=data.get("el", 0.0),
            roll=data.get("roll", 0.0),
            enabled=data.get("enabled", True),
        )


@dataclass(frozen=True)
class ProfileDistanceResult:
    """Exact 3D point-to-material distance diagnostics for an AxisymmetricProfile."""

    distance_mm: np.ndarray  # unsigned distance >= 0 (0 inside/on material)
    signed_distance_mm: np.ndarray  # negative strictly inside material
    inside_material: np.ndarray  # bool
    region_id: np.ndarray  # int32 matching profile.region_names (-1 if corner tie)
    segment_index: np.ndarray  # int32 (-1 if face/outer/corner)
    is_corner_tie: np.ndarray  # bool: equidistant to >= 2 distinct regions within roundoff
    closest_zr: np.ndarray  # (N, 2) float64 closest meridional point (z, rho)
    error_bound_mm: np.ndarray  # conservative float64 roundoff bound on distance
    region_names: tuple[str, ...]


@dataclass(frozen=True)
class ProfileHitResult:
    """Structured finite-segment intersection output for a ProfileBaffle."""

    t: np.ndarray  # (N,) float64 in [0, 1] or inf
    hit: np.ndarray  # (N,) bool
    region_id: np.ndarray  # (N,) int32 (-1 miss, 0 front, 1 back, 2 outer, 3+i bore_i)
    segment_index: np.ndarray  # (N,) int32 (-1 unless bore segment hit)
    normal_kind: np.ndarray  # (N,) int8 (NORMAL_NONE / SMOOTH / EDGE / INTERIOR)
    normal_local: np.ndarray  # (N, 3) float64 outward unit normal (nan unless SMOOTH)
    normal_world: np.ndarray  # (N, 3) float64 outward unit normal (nan unless SMOOTH)
    region_names: tuple[str, ...]


# -- Exact 2D meridional distance (used by distance queries and clearance solver) --

def profile_distance_local(
    profile: AxisymmetricProfile,
    points_local: np.ndarray,
    pos_err_vec: np.ndarray | None = None,
) -> ProfileDistanceResult:
    """Compute exact unsigned & signed 3D distance to material via meridional (z, rho) reduction."""
    eps = np.finfo(float).eps
    p = np.atleast_2d(np.asarray(points_local, dtype=float))
    if p.ndim != 2 or p.shape[1] != 3 or not np.all(np.isfinite(p)):
        raise ValueError("Expected finite local 3D points of shape (N, 3).")
    n = len(p)
    if n == 0:
        return ProfileDistanceResult(
            np.empty(0, dtype=float),
            np.empty(0, dtype=float),
            np.empty(0, dtype=bool),
            np.empty(0, dtype=np.int32),
            np.empty(0, dtype=np.int32),
            np.empty(0, dtype=bool),
            np.empty((0, 2), dtype=float),
            np.empty(0, dtype=float),
            profile.region_names,
        )

    u = p[:, 0]
    v = p[:, 1]
    z = p[:, 2]
    rho = np.hypot(u, v)

    zs = np.array([s[0] for s in profile.stations], dtype=float)
    rs = np.array([s[1] for s in profile.stations], dtype=float)
    z_clamped = np.clip(z, profile.z_min, profile.z_max)
    r_in = np.interp(z_clamped, zs, rs)
    in_z = (z >= profile.z_min) & (z <= profile.z_max)
    inside = in_z & (rho >= r_in) & (rho <= profile.outer_radius)

    seg_a, seg_b, reg_ids, seg_idxs = profile._segment_arrays()
    k = len(seg_a)
    zr = np.column_stack((z, rho))  # (N, 2)

    # Exact closed-form distance from every point (z, rho) to all K meridional segments.
    dists = np.empty((n, k), dtype=float)
    closest = np.empty((n, k, 2), dtype=float)
    for j in range(k):
        a_j = seg_a[j]
        ab = seg_b[j] - a_j
        denom = float(ab[0] * ab[0] + ab[1] * ab[1])
        ap = zr - a_j
        s_proj = np.clip((ap[:, 0] * ab[0] + ap[:, 1] * ab[1]) / denom, 0.0, 1.0)
        q = a_j + s_proj[:, None] * ab
        closest[:, j, :] = q
        dists[:, j] = np.hypot(zr[:, 0] - q[:, 0], zr[:, 1] - q[:, 1])

    best_j = np.argmin(dists, axis=1)
    idx = np.arange(n)
    bdist = dists[idx, best_j]
    best_q = closest[idx, best_j, :]

    # Conservative rounding error bound on Euclidean distance.
    scale_pt = np.maximum(
        np.hypot(rho, z),
        math.hypot(profile.outer_radius, max(abs(profile.z_min), abs(profile.z_max))),
    )
    geom_err = 32.0 * eps * (scale_pt + profile.outer_radius + profile.thickness)
    if pos_err_vec is not None:
        pe = np.atleast_2d(np.asarray(pos_err_vec, dtype=float))
        pos_err = np.linalg.norm(pe, axis=1)
    else:
        pos_err = np.zeros(n, dtype=float)
    err_bound = geom_err + pos_err

    # Detect ties between distinct regions within floating-point tolerance.
    tie_tol = np.maximum(16.0 * geom_err, 1e-12 * np.maximum(profile.outer_radius, bdist))
    near_best = (dists - bdist[:, None]) <= tie_tol[:, None]
    tie_count = np.sum(near_best, axis=1)
    is_tie = tie_count > 1

    out_region = np.where(is_tie, np.int32(-1), reg_ids[best_j])
    out_seg = np.where(is_tie, np.int32(-1), seg_idxs[best_j])

    unsigned = np.where(inside, 0.0, bdist)
    signed = np.where(inside, -bdist, bdist)
    return ProfileDistanceResult(
        distance_mm=unsigned,
        signed_distance_mm=signed,
        inside_material=inside,
        region_id=out_region,
        segment_index=out_seg,
        is_corner_tie=is_tie,
        closest_zr=best_q,
        error_bound_mm=err_bound,
        region_names=profile.region_names,
    )


def profile_distance(baffle: ProfileBaffle, points_world) -> ProfileDistanceResult:
    """Compute exact 3D point-to-material distance for world-space points."""
    p_w = np.atleast_2d(np.asarray(points_world, dtype=float))
    if p_w.ndim != 2 or p_w.shape[1] != 3 or not np.all(np.isfinite(p_w)):
        raise ValueError("Expected finite world 3D points of shape (N, 3).")
    eps = np.finfo(float).eps
    center = np.asarray(baffle.center, dtype=float)
    n_int = _cardinal_normal(baffle.az, baffle.el)
    if n_int is not None:
        axes = _axisymmetric_basis_for_cardinal_normal(n_int)
        va = p_w - center
        p_loc = va @ axes
        d_va = 2.0 * eps * (np.abs(p_w) + np.abs(center))
        err_loc = d_va @ np.abs(axes)
    else:
        axes = baffle.axes
        va = p_w - center
        p_loc = va @ axes
        d_va = 2.0 * eps * (np.abs(p_w) + np.abs(center))
        err_loc = d_va @ np.abs(axes) + 16.0 * eps * np.sum(np.abs(va), axis=1, keepdims=True)
    return profile_distance_local(baffle.profile, p_loc, pos_err_vec=err_loc)


# -- Finite-segment intersections (fast vectorized path + exact Fraction/Decimal fallback) --

def _close_finite(a: np.ndarray, b: np.ndarray, ea: np.ndarray, eb: np.ndarray) -> np.ndarray:
    ok = np.isfinite(a) & np.isfinite(b)
    if not np.any(ok):
        return np.zeros(a.shape, dtype=bool)
    out = np.zeros(a.shape, dtype=bool)
    out[ok] = np.abs(a[ok] - b[ok]) <= 4.0 * (ea[ok] + eb[ok])
    return out


def _asymmetric_slab_with_err(x, dx, z_lo, z_hi, err_x, err_dx):
    """Clip t to z_lo <= x + t*dx <= z_hi with conservative error bounds."""
    mid = 0.5 * (z_lo + z_hi)
    half = 0.5 * (z_hi - z_lo)
    eps = np.finfo(float).eps
    xm = x - mid
    err_xm = err_x + 4.0 * eps * (np.abs(x) + abs(mid))
    err_half = 4.0 * eps * (abs(z_lo) + abs(z_hi))
    parallel = np.abs(dx) <= np.maximum(1e-30, 16.0 * err_dx)
    denom = np.where(parallel, 1.0, dx)
    t1 = (z_lo - x) / denom
    t2 = (z_hi - x) / denom
    lo = np.minimum(t1, t2)
    hi = np.maximum(t1, t2)
    abs_d = np.maximum(np.abs(dx), 1e-30)
    e1 = (err_x + np.abs(t1) * err_dx + 8.0 * eps * (abs(z_lo) + np.abs(x))) / abs_d + 8.0 * eps * (1.0 + np.abs(t1))
    e2 = (err_x + np.abs(t2) * err_dx + 8.0 * eps * (abs(z_hi) + np.abs(x))) / abs_d + 8.0 * eps * (1.0 + np.abs(t2))
    swap = t1 > t2
    err_lo = np.where(swap, e2, e1)
    err_hi = np.where(swap, e1, e2)
    par_pad = err_xm + err_dx + err_half + 8.0 * eps * (half + np.abs(xm) + np.abs(dx))
    x_end = xm + dx
    seg_lo = np.minimum(xm, x_end) - par_pad
    seg_hi = np.maximum(xm, x_end) + par_pad
    par_in = (seg_lo > -half) & (seg_hi < half)
    par_out = (seg_lo > half) | (seg_hi < -half)
    ambig = parallel & ~(par_in | par_out)
    lo = np.where(parallel, np.where(par_in, -np.inf, np.inf), lo)
    hi = np.where(parallel, np.where(par_in, np.inf, -np.inf), hi)
    err_lo = np.where(parallel, 0.0, err_lo)
    err_hi = np.where(parallel, 0.0, err_hi)
    ambig = ambig | (~parallel & _close_finite(hi, lo, err_hi, err_lo))
    return lo, hi, err_lo, err_hi, ambig


def _circle_with_err(x, d, radius, err_x, err_d):
    """Clip t to u^2 + v^2 <= radius^2 using Citardauq roots and Lagrange discriminant."""
    eps = np.finfo(float).eps
    r = float(radius)
    x0, x1 = x[:, 0] / r, x[:, 1] / r
    d0, d1 = d[:, 0] / r, d[:, 1] / r
    ex0 = err_x[:, 0] / r + 4.0 * eps * np.abs(x0)
    ex1 = err_x[:, 1] / r + 4.0 * eps * np.abs(x1)
    ed0 = err_d[:, 0] / r + 4.0 * eps * np.abs(d0)
    ed1 = err_d[:, 1] / r + 4.0 * eps * np.abs(d1)

    a = d0 * d0 + d1 * d1
    b = x0 * d0 + x1 * d1
    c = x0 * x0 + x1 * x1 - 1.0
    cross = x0 * d1 - x1 * d0
    disc = a - cross * cross

    cross_mag = np.abs(x0 * d1) + np.abs(x1 * d0)
    err_cross = np.abs(x0) * ed1 + ex0 * np.abs(d1) + np.abs(x1) * ed0 + ex1 * np.abs(d0) + 16.0 * eps * cross_mag
    err_a = 2.0 * (np.abs(d0) * ed0 + np.abs(d1) * ed1) + 16.0 * eps * a
    err_b = np.abs(x0) * ed0 + ex0 * np.abs(d0) + np.abs(x1) * ed1 + ex1 * np.abs(d1) + 8.0 * eps * (np.abs(x0 * d0) + np.abs(x1 * d1))
    err_disc = err_a + 2.0 * np.abs(cross) * err_cross + err_cross * err_cross + 32.0 * eps * (a + cross * cross)
    err_c = 2.0 * (np.abs(x0) * ex0 + np.abs(x1) * ex1) + 16.0 * eps * (1.0 + x0 * x0 + x1 * x1)

    parallel = a <= np.maximum(1e-28, 16.0 * err_a)
    denom = np.where(parallel, 1.0, a)
    root = np.sqrt(np.maximum(0.0, disc))
    q = np.where(b >= 0.0, -b - root, -b + root)
    q_safe = np.where(q == 0.0, 1.0, q)
    r1 = q / denom
    r2 = np.where(q == 0.0, r1, c / q_safe)
    lo = np.minimum(r1, r2)
    hi = np.maximum(r1, r2)
    miss = (~parallel) & (disc < 0.0)
    lo = np.where(miss, np.inf, lo)
    hi = np.where(miss, -np.inf, hi)

    amb_disc = (~parallel) & (np.abs(disc) <= 4.0 * err_disc)
    f_span = (a + err_a) + 2.0 * (np.abs(b) + err_b) + 4.0 * err_c
    par_in = c < -f_span
    par_out = c > f_span
    amb_par = parallel & ~(par_in | par_out)
    lo = np.where(parallel, np.where(par_in, -np.inf, np.inf), lo)
    hi = np.where(parallel, np.where(par_in, np.inf, -np.inf), hi)

    err_root_t = np.where(
        parallel | miss,
        0.0,
        (err_disc / np.maximum(2.0 * root, 1e-30) + np.abs(x0) * ed0 + np.abs(x1) * ed1 + ex0 * np.abs(d0) + ex1 * np.abs(d1)) / denom
        + 16.0 * eps * (1.0 + np.maximum(np.abs(lo), np.abs(hi))),
    )
    err_root_t = np.where(np.isfinite(err_root_t), err_root_t, np.inf)
    return lo, hi, err_root_t, err_root_t, amb_disc | amb_par


def _bore_normal_local(u: float, v: float, slope: float) -> tuple[float, float, float]:
    rho = math.hypot(u, v)
    denom = math.hypot(1.0, slope)
    return (-u / (rho * denom), -v / (rho * denom), slope / denom)


def _exact_slab_clip(x, dx, z_lo, z_hi, t_lo, t_hi):
    if dx == 0:
        return (t_lo, t_hi) if z_lo <= x <= z_hi else None
    if dx > 0:
        a = (z_lo - x) / dx
        b = (z_hi - x) / dx
    else:
        a = (z_hi - x) / dx
        b = (z_lo - x) / dx
    lo = t_lo if a < t_lo else a
    hi = t_hi if b > t_hi else b
    return (lo, hi) if lo <= hi else None


def _exact_profile_hit_cardinal(baffle: ProfileBaffle, n_int: tuple[int, int, int], a_w, b_w):
    """Exact Fraction intersection for cardinal-normal axisymmetric baffles (independent of roll)."""
    F = Fraction
    prof = baffle.profile
    va = tuple(F(float(a_w[i])) - F(float(baffle.center[i])) for i in range(3))
    vb = tuple(F(float(b_w[i])) - F(float(a_w[i])) for i in range(3))
    z_a = _dot3(va, n_int)
    dz = _dot3(vb, n_int)
    ca = _cross3(n_int, va)
    cb = _cross3(n_int, vb)
    # Local (u, v) axes for normal reconstruction only (radius/hit are roll-invariant).
    basis = _axisymmetric_basis_for_cardinal_normal(n_int)
    u_int = tuple(int(basis[k, 0]) for k in range(3))
    v_int = tuple(int(basis[k, 1]) for k in range(3))

    def rho2_at(t):
        px = ca[0] + t * cb[0]
        py = ca[1] + t * cb[1]
        pz = ca[2] + t * cb[2]
        return px * px + py * py + pz * pz

    def uv_at(t):
        p = (va[0] + t * vb[0], va[1] + t * vb[1], va[2] + t * vb[2])
        return _dot3(p, u_int), _dot3(p, v_int)

    stations_f = [(F(z), F(r)) for z, r in prof.stations]
    r_out = F(prof.outer_radius)
    r_out2 = r_out * r_out

    def r_inner_at(zf):
        for i in range(len(stations_f) - 1):
            z0, r0 = stations_f[i]
            z1, r1 = stations_f[i + 1]
            if z0 <= zf <= z1:
                return r0 + (r1 - r0) * (zf - z0) / (z1 - z0)
        return None

    def classify_f(t_f, region_hint=None, seg_hint=-1):
        zf = z_a + t_f * dz
        r2f = rho2_at(t_f)
        uf, vf = uv_at(t_f)
        z0f, r0f = stations_f[0]
        znf, rnf = stations_f[-1]
        for i, (zk, rk) in enumerate(stations_f):
            if zf == zk and r2f == rk * rk:
                si = min(i, prof.segment_count - 1)
                return float(t_f), REGION_BORE_BASE + si, si, NORMAL_EDGE, None
        if (zf == z0f or zf == znf) and r2f == r_out2:
            rid = REGION_FRONT_FACE if zf == z0f else REGION_BACK_FACE
            return float(t_f), rid, -1, NORMAL_EDGE, None
        if zf == z0f:
            return float(t_f), REGION_FRONT_FACE, -1, NORMAL_SMOOTH, (0.0, 0.0, -1.0)
        if zf == znf:
            return float(t_f), REGION_BACK_FACE, -1, NORMAL_SMOOTH, (0.0, 0.0, 1.0)
        if r2f == r_out2:
            return float(t_f), REGION_OUTER_WALL, -1, NORMAL_SMOOTH, (float(uf / r_out), float(vf / r_out), 0.0)
        if region_hint is not None and region_hint >= REGION_BORE_BASE:
            za_s, ra_s = stations_f[seg_hint]
            zb_s, rb_s = stations_f[seg_hint + 1]
            m = float((rb_s - ra_s) / (zb_s - za_s))
            nloc = _bore_normal_local(float(uf), float(vf), m)
            return float(t_f), region_hint, seg_hint, NORMAL_SMOOTH, nloc
        if t_f == 0:
            # Strict interior start has no unique boundary region or outward normal.
            return 0.0, REGION_INTERIOR, -1, NORMAL_INTERIOR, None
        return float(t_f), region_hint if region_hint is not None else REGION_MISS, seg_hint, NORMAL_EDGE, None

    # Zero-length segment.
    if vb[0] == 0 and vb[1] == 0 and vb[2] == 0:
        if not (stations_f[0][0] <= z_a <= stations_f[-1][0]):
            return math.inf, REGION_MISS, -1, NORMAL_NONE, None
        r2 = rho2_at(F(0))
        ri = r_inner_at(z_a)
        if r2 > r_out2 or r2 < ri * ri:
            return math.inf, REGION_MISS, -1, NORMAL_NONE, None
        for i in range(prof.segment_count):
            z0, r0 = stations_f[i]
            z1, r1 = stations_f[i + 1]
            if z0 < z_a < z1 and r2 == ri * ri:
                return classify_f(F(0), REGION_BORE_BASE + i, i)
        return classify_f(F(0))

    # Exact axial slab clip.
    iv = _exact_slab_clip(z_a, dz, stations_f[0][0], stations_f[-1][0], F(0), F(1))
    if iv is None:
        return math.inf, REGION_MISS, -1, NORMAL_NONE, None
    t_lo, t_hi = iv

    # Exact outer circle check: determine whether [t_lo, t_hi] is wholly inside outer,
    # misses outer completely, or needs Decimal sqrt for outer entry root.
    qa_o = _dot3(cb, cb)
    qb_o = _dot3(ca, cb)
    qc_o = _dot3(ca, ca) - r_out2
    if qa_o == 0:
        if qc_o > 0:
            return math.inf, REGION_MISS, -1, NORMAL_NONE, None
    else:
        f_lo_o = qa_o * t_lo * t_lo + 2 * qb_o * t_lo + qc_o
        f_hi_o = qa_o * t_hi * t_hi + 2 * qb_o * t_hi + qc_o
        if f_lo_o > 0 or f_hi_o > 0:
            # Check whether outer circle is missed entirely on [t_lo, t_hi].
            disc_o = qb_o * qb_o - qa_o * qc_o
            if disc_o < 0:
                return math.inf, REGION_MISS, -1, NORMAL_NONE, None
            t_vert = -qb_o / qa_o
            if (t_vert <= t_lo and f_lo_o > 0) or (t_vert >= t_hi and f_hi_o > 0):
                return math.inf, REGION_MISS, -1, NORMAL_NONE, None
            # Outer entry/exit requires sqrt -> delegate cleanly to Decimal fallback.
            return None

    # Check t_lo against bore (no sqrt needed!).
    z_lo = z_a + t_lo * dz
    r_lo = r_inner_at(z_lo)
    r2_lo = rho2_at(t_lo)
    if r2_lo >= r_lo * r_lo:
        if r2_lo == r_lo * r_lo:
            for i in range(prof.segment_count):
                z0, _ = stations_f[i]
                z1, _ = stations_f[i + 1]
                if z0 < z_lo < z1:
                    return classify_f(t_lo, REGION_BORE_BASE + i, i)
        return classify_f(t_lo)

    # Strictly inside open bore at t_lo: scan bore segments using exact Fractions for signs.
    best_t = None
    best_seg = -1
    for i in range(prof.segment_count):
        z0, r0 = stations_f[i]
        z1, r1 = stations_f[i + 1]
        sub = _exact_slab_clip(z_a, dz, z0, z1, t_lo, t_hi)
        if sub is None:
            continue
        ai, bi = sub
        r_at_a = r0 + (r1 - r0) * (z_a + ai * dz - z0) / (z1 - z0)
        r_at_b = r0 + (r1 - r0) * (z_a + bi * dz - z0) / (z1 - z0)
        g_a = rho2_at(ai) - r_at_a * r_at_a
        g_b = rho2_at(bi) - r_at_b * r_at_b
        if g_a >= 0:
            if best_t is None or ai < best_t:
                best_t = ai
                best_seg = i
            continue
        # g_a < 0: check quadratic coefficients on [0, bi - ai].
        m = (r1 - r0) / (z1 - z0)
        rd = m * dz
        px = (ca[0] + ai * cb[0], ca[1] + ai * cb[1], ca[2] + ai * cb[2])
        qa = _dot3(cb, cb) - rd * rd
        qb = _dot3(px, cb) - r_at_a * rd
        qc = g_a
        dt = bi - ai
        if qa == 0:
            if qb > 0:
                tau = -qc / (2 * qb)
                if 0 <= tau <= dt:
                    tc = ai + tau
                    if best_t is None or tc < best_t:
                        best_t = tc
                        best_seg = i
            continue
        disc = qb * qb - qa * qc
        if disc < 0:
            continue
        if disc == 0:
            tau = -qb / qa
            if 0 <= tau <= dt:
                tc = ai + tau
                if best_t is None or tc < best_t:
                    best_t = tc
                    best_seg = i
            continue
        # If disc is a positive non-square, check whether g stays strictly < 0 on [0, dt].
        if qa > 0 and g_b < 0:
            continue
        if qa < 0 and g_b < 0:
            t_vert = -qb / qa
            if t_vert <= 0 or t_vert >= dt:
                continue
        # Check exact integer square root for rational roots!
        num_s = math.isqrt(disc.numerator)
        den_s = math.isqrt(disc.denominator)
        if num_s * num_s == disc.numerator and den_s * den_s == disc.denominator:
            root = F(num_s, den_s)
            r1t = (-qb - root) / qa
            r2t = (-qb + root) / qa
            cands = [r for r in (r1t, r2t) if 0 <= r <= dt]
            if cands:
                tc = ai + min(cands)
                if best_t is None or tc < best_t:
                    best_t = tc
                    best_seg = i
            continue
        # Non-rational square root inside [ai, bi] -> delegate to Decimal fallback.
        return None

    if best_t is None:
        return math.inf, REGION_MISS, -1, NORMAL_NONE, None
    return classify_f(best_t, REGION_BORE_BASE + best_seg, best_seg)


def _exact_profile_hit_decimal(baffle: ProfileBaffle, a_w, b_w):
    """High-precision Decimal fallback for tilted baffles and irrational quadratic roots."""
    D = Decimal
    prof = baffle.profile
    n_int = _cardinal_normal(baffle.az, baffle.el)
    with localcontext() as ctx:
        ctx.prec = _EXACT_PREC
        u_ax, v_ax, n_ax = _exact_frame_decimal(baffle.az, baffle.el, baffle.roll)
        if n_int is not None:
            n_ax = (D(n_int[0]), D(n_int[1]), D(n_int[2]))
            basis = _axisymmetric_basis_for_cardinal_normal(n_int)
            u_ax = tuple(D(int(basis[k, 0])) for k in range(3))
            v_ax = tuple(D(int(basis[k, 1])) for k in range(3))
        va = tuple(D.from_float(float(a_w[i])) - D.from_float(float(baffle.center[i])) for i in range(3))
        vb = tuple(D.from_float(float(b_w[i])) - D.from_float(float(a_w[i])) for i in range(3))
        z_a = _dot3(va, n_ax)
        dz = _dot3(vb, n_ax)
        ca = _cross3(n_ax, va)
        cb = _cross3(n_ax, vb)
        n2 = _dot3(n_ax, n_ax)
        stations_d = [(D.from_float(z), D.from_float(r)) for z, r in prof.stations]
        r_out = D.from_float(prof.outer_radius)
        r_out2 = r_out * r_out * n2

        def rho2_n2(t):
            pt = (ca[0] + t * cb[0], ca[1] + t * cb[1], ca[2] + t * cb[2])
            return _dot3(pt, pt)

        def uv_at(t):
            p = (va[0] + t * vb[0], va[1] + t * vb[1], va[2] + t * vb[2])
            return _dot3(p, u_ax), _dot3(p, v_ax)

        def r_inner_at(zd):
            for i in range(len(stations_d) - 1):
                z0, r0 = stations_d[i]
                z1, r1 = stations_d[i + 1]
                if z0 <= zd <= z1:
                    return r0 + (r1 - r0) * (zd - z0) / (z1 - z0)
            return None

        def classify_d(t_d, region_hint=None, seg_hint=-1):
            t_c = min(D(1), max(D(0), t_d))
            zd = z_a + t_c * dz
            r2d = rho2_n2(t_c)
            ud, vd = uv_at(t_c)
            tol_z = D("1e-110") * (D(1) + abs(stations_d[0][0]) + abs(stations_d[-1][0]))
            tol_r = D("1e-110") * (r_out2 + D(1))
            for i, (zk, rk) in enumerate(stations_d):
                if abs(zd - zk) <= tol_z and abs(r2d - rk * rk * n2) <= tol_r:
                    si = min(i, prof.segment_count - 1)
                    return float(t_c), REGION_BORE_BASE + si, si, NORMAL_EDGE, None
            on_z0 = abs(zd - stations_d[0][0]) <= tol_z
            on_zn = abs(zd - stations_d[-1][0]) <= tol_z
            on_outer = abs(r2d - r_out2) <= tol_r
            if (on_z0 or on_zn) and on_outer:
                return float(t_c), REGION_FRONT_FACE if on_z0 else REGION_BACK_FACE, -1, NORMAL_EDGE, None
            if on_z0:
                return float(t_c), REGION_FRONT_FACE, -1, NORMAL_SMOOTH, (0.0, 0.0, -1.0)
            if on_zn:
                return float(t_c), REGION_BACK_FACE, -1, NORMAL_SMOOTH, (0.0, 0.0, 1.0)
            if on_outer:
                rf = float(r_out)
                return float(t_c), REGION_OUTER_WALL, -1, NORMAL_SMOOTH, (float(ud) / rf, float(vd) / rf, 0.0)
            if region_hint is not None and region_hint >= REGION_BORE_BASE:
                za_s, ra_s = stations_d[seg_hint]
                zb_s, rb_s = stations_d[seg_hint + 1]
                m = float((rb_s - ra_s) / (zb_s - za_s))
                nloc = _bore_normal_local(float(ud), float(vd), m)
                return float(t_c), region_hint, seg_hint, NORMAL_SMOOTH, nloc
            if t_c == 0:
                return 0.0, REGION_INTERIOR, -1, NORMAL_INTERIOR, None
            return float(t_c), REGION_MISS, -1, NORMAL_EDGE, None

        if vb[0] == 0 and vb[1] == 0 and vb[2] == 0:
            if not (stations_d[0][0] <= z_a <= stations_d[-1][0]):
                return math.inf, REGION_MISS, -1, NORMAL_NONE, None
            r2 = rho2_n2(D(0))
            ri = r_inner_at(z_a)
            if r2 > r_out2 or r2 < ri * ri * n2:
                return math.inf, REGION_MISS, -1, NORMAL_NONE, None
            for i in range(prof.segment_count):
                z0, r0 = stations_d[i]
                z1, r1 = stations_d[i + 1]
                if z0 < z_a < z1 and r2 == ri * ri * n2:
                    return classify_d(D(0), REGION_BORE_BASE + i, i)
            return classify_d(D(0))

        iv = _exact_slab_clip(z_a, dz, stations_d[0][0], stations_d[-1][0], D(0), D(1))
        if iv is None:
            return math.inf, REGION_MISS, -1, NORMAL_NONE, None
        t_lo, t_hi = iv

        # Outer circle clip using Lagrange identity for disc.
        qa_o = _dot3(cb, cb)
        qb_o = _dot3(ca, cb)
        qc_o = _dot3(ca, ca) - r_out2
        if qa_o == 0:
            if qc_o > 0:
                return math.inf, REGION_MISS, -1, NORMAL_NONE, None
        else:
            cab = _cross3(ca, cb)
            disc_o = qa_o * r_out2 - _dot3(cab, cab)
            if disc_o < 0:
                return math.inf, REGION_MISS, -1, NORMAL_NONE, None
            root_o = disc_o.sqrt()
            q = -qb_o - root_o if qb_o >= 0 else -qb_o + root_o
            if q == 0:
                o0 = o1 = D(0)
            else:
                r1_o = q / qa_o
                r2_o = qc_o / q
                o0, o1 = (r1_o, r2_o) if r1_o <= r2_o else (r2_o, r1_o)
            t_lo = t_lo if o0 < t_lo else o0
            t_hi = t_hi if o1 > t_hi else o1
            if t_lo > t_hi:
                return math.inf, REGION_MISS, -1, NORMAL_NONE, None

        # Check t_lo against bore.
        z_lo = z_a + t_lo * dz
        r_lo = r_inner_at(z_lo)
        if r_lo is None:
            z_lo = min(stations_d[-1][0], max(stations_d[0][0], z_lo))
            r_lo = r_inner_at(z_lo)
        r2_lo = rho2_n2(t_lo)
        target_r2 = r_lo * r_lo * n2
        if r2_lo >= target_r2:
            tol_r = D("1e-110") * (r_out2 + D(1))
            if abs(r2_lo - target_r2) <= tol_r:
                for i in range(prof.segment_count):
                    z0, _ = stations_d[i]
                    z1, _ = stations_d[i + 1]
                    if z0 < z_lo < z1:
                        return classify_d(t_lo, REGION_BORE_BASE + i, i)
            return classify_d(t_lo)

        # Scan bore segments in Decimal.
        best_t = None
        best_seg = -1
        for i in range(prof.segment_count):
            z0, r0 = stations_d[i]
            z1, r1 = stations_d[i + 1]
            sub = _exact_slab_clip(z_a, dz, z0, z1, t_lo, t_hi)
            if sub is None:
                continue
            ai, bi = sub
            za_s = min(z1, max(z0, z_a + ai * dz))
            r_at_a = r0 + (r1 - r0) * (za_s - z0) / (z1 - z0)
            m = (r1 - r0) / (z1 - z0)
            rd = m * dz
            px = (ca[0] + ai * cb[0], ca[1] + ai * cb[1], ca[2] + ai * cb[2])
            g_a = _dot3(px, px) - r_at_a * r_at_a * n2
            if g_a >= 0:
                if best_t is None or ai < best_t:
                    best_t = ai
                    best_seg = i
                continue
            qa = _dot3(cb, cb) - rd * rd * n2
            qb = _dot3(px, cb) - r_at_a * rd * n2
            qc = g_a
            dt = bi - ai
            if qa == 0:
                if qb > 0:
                    tau = -qc / (D(2) * qb)
                    if D(0) <= tau <= dt:
                        tc = ai + tau
                        if best_t is None or tc < best_t:
                            best_t = tc
                            best_seg = i
                continue
            disc = qb * qb - qa * qc
            if disc < 0:
                continue
            root = disc.sqrt()
            q = -qb - root if qb >= 0 else -qb + root
            cands = []
            if q == 0:
                cands.append(D(0))
            else:
                cands.extend((q / qa, qc / q))
            valid = [c for c in cands if D(0) <= c <= dt]
            if valid:
                tc = ai + min(valid)
                if best_t is None or tc < best_t:
                    best_t = tc
                    best_seg = i

        if best_t is None:
            return math.inf, REGION_MISS, -1, NORMAL_NONE, None
        return classify_d(best_t, REGION_BORE_BASE + best_seg, best_seg)


def _exact_profile_hit(baffle: ProfileBaffle, n_int, a_w, b_w):
    if n_int is not None:
        res = _exact_profile_hit_cardinal(baffle, n_int, a_w, b_w)
        if res is not None:
            return res
    return _exact_profile_hit_decimal(baffle, a_w, b_w)


def _intersect_profile_impl(
    baffle: ProfileBaffle,
    starts,
    ends,
    *,
    compute_normals: bool,
    _return_ambig: bool = False,
):
    a, b = np.broadcast_arrays(
        np.atleast_2d(starts).astype(float), np.atleast_2d(ends).astype(float)
    )
    if a.ndim != 2 or a.shape[1] != 3 or not (np.isfinite(a).all() and np.isfinite(b).all()):
        raise ValueError("Expected finite 3D segments.")
    n = len(a)
    prof = baffle.profile
    if n == 0:
        empty_res = ProfileHitResult(
            np.empty(0, dtype=float),
            np.empty(0, dtype=bool),
            np.empty(0, dtype=np.int32),
            np.empty(0, dtype=np.int32),
            np.empty(0, dtype=np.int8),
            np.empty((0, 3), dtype=float),
            np.empty((0, 3), dtype=float),
            prof.region_names,
        )
        return (empty_res, np.empty(0, dtype=bool)) if _return_ambig else empty_res

    eps = np.finfo(float).eps
    center = np.asarray(baffle.center, dtype=float)
    n_int = _cardinal_normal(baffle.az, baffle.el)
    if n_int is not None:
        # Rotational symmetry makes hits independent of roll; use exact integer basis.
        axes = _axisymmetric_basis_for_cardinal_normal(n_int)
        va = a - center
        delta_w = b - a
        x = va @ axes
        d = delta_w @ axes
        abs_axes = np.abs(axes)
        err_x = (2.0 * eps * (np.abs(a) + np.abs(center))) @ abs_axes
        err_d = (2.0 * eps * (np.abs(a) + np.abs(b))) @ abs_axes
    else:
        axes = baffle.axes
        va = a - center
        delta_w = b - a
        x = va @ axes
        d = delta_w @ axes
        abs_axes = np.abs(axes)
        err_x = (2.0 * eps * (np.abs(a) + np.abs(center))) @ abs_axes + 16.0 * eps * np.sum(np.abs(va), axis=1, keepdims=True)
        err_d = (2.0 * eps * (np.abs(a) + np.abs(b))) @ abs_axes + 16.0 * eps * np.sum(np.abs(delta_w), axis=1, keepdims=True)

    zeros = np.zeros(n, dtype=float)
    ones = np.ones(n, dtype=float)

    t0, t1, et0, et1, amb_s = _asymmetric_slab_with_err(x[:, 2], d[:, 2], prof.z_min, prof.z_max, err_x[:, 2], err_d[:, 2])
    u0, u1, eu0, eu1, amb_o = _circle_with_err(x, d, prof.outer_radius, err_x, err_d)

    lo = np.maximum(0.0, np.maximum(t0, u0))
    hi = np.minimum(1.0, np.minimum(t1, u1))
    elo = np.where(t0 >= u0, et0, eu0)
    elo = np.where((lo == 0.0) & (t0 < 0.0) & (u0 < 0.0), 0.0, elo)
    ehi = np.where(t1 <= u1, et1, eu1)
    ehi = np.where((hi == 1.0) & (t1 > 1.0) & (u1 > 1.0), 0.0, ehi)

    ambig = amb_s | amb_o | (np.sum(np.abs(delta_w), axis=1) == 0.0)
    ambig = ambig | _close_finite(hi, lo, ehi, elo)
    ambig = ambig | _close_finite(t0, u0, et0, eu0) | _close_finite(t1, u1, et1, eu1)
    for tv, etv in ((t0, et0), (t1, et1), (u0, eu0), (u1, eu1)):
        ambig = ambig | _close_finite(tv, zeros, etv, zeros) | _close_finite(tv, ones, etv, zeros)

    active = lo <= hi
    lo_c = np.where(active, np.clip(lo, 0.0, 1.0), 0.0)
    elo_c = np.where(active, elo, 0.0)

    # Check entry point lo against bore profile r_inner(z_lo).
    zs = np.array([s[0] for s in prof.stations], dtype=float)
    rs = np.array([s[1] for s in prof.stations], dtype=float)
    z_lo = x[:, 2] + lo_c * d[:, 2]
    ez_lo = err_x[:, 2] + lo_c * err_d[:, 2] + elo_c * np.abs(d[:, 2]) + 8.0 * eps * (np.abs(x[:, 2]) + lo_c * np.abs(d[:, 2]))
    z_lo_cl = np.clip(z_lo, prof.z_min, prof.z_max)
    r_lo = np.interp(z_lo_cl, zs, rs)
    max_slope = max(abs((prof.stations[i + 1][1] - prof.stations[i][1]) / (prof.stations[i + 1][0] - prof.stations[i][0])) for i in range(prof.segment_count))
    er_lo = max_slope * ez_lo + 8.0 * eps * (r_lo + prof.max_bore_radius)
    uv_lo = x[:, :2] + lo_c[:, None] * d[:, :2]
    e_uv_lo = err_x[:, :2] + lo_c[:, None] * err_d[:, :2] + elo_c[:, None] * np.abs(d[:, :2]) + 8.0 * eps * (np.abs(x[:, :2]) + lo_c[:, None] * np.abs(d[:, :2]))
    rho_lo = np.hypot(uv_lo[:, 0], uv_lo[:, 1])
    e_rho_lo = np.hypot(e_uv_lo[:, 0], e_uv_lo[:, 1]) + 8.0 * eps * rho_lo

    pad_lo = 4.0 * (e_rho_lo + er_lo)
    in_bore_lo = active & (rho_lo < r_lo - pad_lo)
    hit_at_lo = active & (rho_lo > r_lo + pad_lo)
    ambig = ambig | (active & ~(in_bore_lo | hit_at_lo))

    hit_t = np.where(hit_at_lo, lo_c, np.inf)
    e_hit_t = np.where(hit_at_lo, elo_c, 0.0)
    region_id = np.full(n, REGION_MISS, dtype=np.int32)
    seg_idx = np.full(n, -1, dtype=np.int32)

    if compute_normals:
        from_front = (t0 >= u0) & (t0 >= 0.0) & (d[:, 2] > 0.0)
        from_back = (t0 >= u0) & (t0 >= 0.0) & (d[:, 2] < 0.0)
        from_outer = (u0 > t0) & (u0 >= 0.0)
        from_start = (t0 < 0.0) & (u0 < 0.0)
        region_id = np.where(hit_at_lo & from_front, REGION_FRONT_FACE, region_id)
        region_id = np.where(hit_at_lo & from_back, REGION_BACK_FACE, region_id)
        region_id = np.where(hit_at_lo & from_outer, REGION_OUTER_WALL, region_id)
        region_id = np.where(hit_at_lo & from_start, REGION_INTERIOR, region_id)

    # Scan bore segments in chronological t order per axial direction sign so a ray
    # that cleanly hits an earlier segment never triggers false ambiguity later.
    def scan_segment(i, base_mask):
        nonlocal ambig, hit_t, e_hit_t, region_id, seg_idx
        if not np.any(base_mask):
            return
        za_s, ra_s = prof.stations[i]
        zb_s, rb_s = prof.stations[i + 1]
        slope = (rb_s - ra_s) / (zb_s - za_s)
        s0, s1, es0, es1, amb_seg = _asymmetric_slab_with_err(x[:, 2], d[:, 2], za_s, zb_s, err_x[:, 2], err_d[:, 2])
        ai = np.maximum(lo, s0)
        bi = np.minimum(hi, s1)
        eai = np.where(s0 >= lo, es0, elo)
        ebi = np.where(s1 <= hi, es1, ehi)
        not_beaten = (~np.isfinite(hit_t)) | (ai <= hit_t + 4.0 * (eai + e_hit_t))
        active_seg_any = base_mask & not_beaten
        ambig = ambig | (active_seg_any & amb_seg)
        seg_act = active_seg_any & (ai <= bi) & (~amb_seg)
        if not np.any(seg_act):
            return

        ai_c = np.where(seg_act, np.clip(ai, 0.0, 1.0), 0.0)
        bi_c = np.where(seg_act, np.clip(bi, 0.0, 1.0), 0.0)
        dt = np.maximum(0.0, bi_c - ai_c)
        eai_c = np.where(seg_act, eai, 0.0)
        ebi_c = np.where(seg_act, ebi, 0.0)
        edt = eai_c + ebi_c + 8.0 * eps * (ai_c + bi_c)

        r_scale = 0.5 * (ra_s + rb_s)
        ua = (x[:, 0] + ai_c * d[:, 0]) / r_scale
        va_s = (x[:, 1] + ai_c * d[:, 1]) / r_scale
        du = d[:, 0] / r_scale
        dv = d[:, 1] / r_scale
        z_at_a = np.clip(x[:, 2] + ai_c * d[:, 2], za_s, zb_s)
        r_at_a = (ra_s + slope * (z_at_a - za_s)) / r_scale
        rd = (slope * d[:, 2]) / r_scale

        eua = (err_x[:, 0] + ai_c * err_d[:, 0] + eai_c * np.abs(d[:, 0]) + 8.0 * eps * (np.abs(x[:, 0]) + ai_c * np.abs(d[:, 0]))) / r_scale
        eva = (err_x[:, 1] + ai_c * err_d[:, 1] + eai_c * np.abs(d[:, 1]) + 8.0 * eps * (np.abs(x[:, 1]) + ai_c * np.abs(d[:, 1]))) / r_scale
        edu = err_d[:, 0] / r_scale + 4.0 * eps * np.abs(du)
        edv = err_d[:, 1] / r_scale + 4.0 * eps * np.abs(dv)
        ez_a = err_x[:, 2] + ai_c * err_d[:, 2] + eai_c * np.abs(d[:, 2]) + 8.0 * eps * (np.abs(x[:, 2]) + ai_c * np.abs(d[:, 2]))
        er_a = (abs(slope) * ez_a) / r_scale + 8.0 * eps * (r_at_a + 1.0)
        erd = (abs(slope) * err_d[:, 2]) / r_scale + 8.0 * eps * np.abs(rd)

        qa = du * du + dv * dv - rd * rd
        qb = ua * du + va_s * dv - r_at_a * rd
        qc = ua * ua + va_s * va_s - r_at_a * r_at_a

        px = r_at_a * du - rd * ua
        py = r_at_a * dv - rd * va_s
        cross = ua * dv - va_s * du
        disc = (px * px + py * py) - cross * cross

        err_qa = 2.0 * (np.abs(du) * edu + np.abs(dv) * edv + np.abs(rd) * erd) + 16.0 * eps * (du * du + dv * dv + rd * rd)
        err_qb = (
            np.abs(ua) * edu + eua * np.abs(du) + np.abs(va_s) * edv + eva * np.abs(dv)
            + r_at_a * erd + er_a * np.abs(rd) + 16.0 * eps * (np.abs(ua * du) + np.abs(va_s * dv) + r_at_a * np.abs(rd))
        )
        err_qc = 2.0 * (np.abs(ua) * eua + np.abs(va_s) * eva + r_at_a * er_a) + 16.0 * eps * (ua * ua + va_s * va_s + r_at_a * r_at_a)
        epx = r_at_a * edu + er_a * np.abs(du) + np.abs(rd) * eua + erd * np.abs(ua) + 16.0 * eps * (r_at_a * np.abs(du) + np.abs(rd * ua))
        epy = r_at_a * edv + er_a * np.abs(dv) + np.abs(rd) * eva + erd * np.abs(va_s) + 16.0 * eps * (r_at_a * np.abs(dv) + np.abs(rd * va_s))
        ecross = np.abs(ua) * edv + eua * np.abs(dv) + np.abs(va_s) * edu + eva * np.abs(du) + 16.0 * eps * (np.abs(ua * dv) + np.abs(va_s * du))
        err_disc = (
            2.0 * (np.abs(px) * epx + np.abs(py) * epy + np.abs(cross) * ecross)
            + epx * epx + epy * epy + ecross * ecross
            + 32.0 * eps * (px * px + py * py + cross * cross)
        )

        # Ambiguous if starting on the wall at ai (corner/transition).
        amb_ga = seg_act & (qc >= -4.0 * err_qc)
        par_a = np.abs(qa) <= np.maximum(1e-28, 16.0 * err_qa)
        f_span = (np.abs(qa) + err_qa) * dt * dt + 2.0 * (np.abs(qb) + err_qb) * dt + 4.0 * err_qc
        amb_par = seg_act & (~amb_ga) & par_a & (qc >= -f_span)

        denom = np.where(par_a, 1.0, qa)
        miss_disc = (~par_a) & (disc < -4.0 * err_disc)
        amb_disc = seg_act & (~amb_ga) & (~par_a) & (np.abs(disc) <= 4.0 * err_disc)

        root = np.sqrt(np.maximum(0.0, disc))
        q = np.where(qb >= 0.0, -qb - root, -qb + root)
        q_safe = np.where(q == 0.0, 1.0, q)
        r1 = q / denom
        r2 = np.where(q == 0.0, r1, qc / q_safe)
        r_lo_i = np.minimum(r1, r2)
        r_hi_i = np.maximum(r1, r2)

        err_tau = np.where(
            par_a | miss_disc | (~seg_act),
            0.0,
            (err_disc / np.maximum(2.0 * root, 1e-30) + err_qb + np.maximum(np.abs(r_lo_i), np.abs(r_hi_i)) * err_qa)
            / np.maximum(np.abs(denom), 1e-30)
            + 16.0 * eps * (1.0 + np.maximum(np.abs(r_lo_i), np.abs(r_hi_i))),
        )
        err_tau = np.where(np.isfinite(err_tau), err_tau, np.inf)

        # Earliest root in [0, dt] when disc > 0 and not parallel.
        v1 = (r_lo_i >= 0.0) & (r_lo_i <= dt)
        v2 = (r_hi_i >= 0.0) & (r_hi_i <= dt)
        tau_hit = np.where(v1, r_lo_i, np.where(v2, r_hi_i, np.inf))
        near_end = (
            _close_finite(r_lo_i, zeros, err_tau, zeros)
            | _close_finite(r_lo_i, dt, err_tau, edt)
            | _close_finite(r_hi_i, zeros, err_tau, zeros)
            | _close_finite(r_hi_i, dt, err_tau, edt)
        )
        amb_root = seg_act & (~amb_ga) & (~par_a) & (~miss_disc) & (~amb_disc) & near_end
        ambig = ambig | amb_ga | amb_par | amb_disc | amb_root

        valid_hit = seg_act & (~amb_ga) & (~par_a) & (~miss_disc) & (~amb_disc) & np.isfinite(tau_hit)
        t_cand = ai_c + tau_hit
        e_cand = eai_c + err_tau + 8.0 * eps * (ai_c + np.abs(tau_hit))
        better = valid_hit & (t_cand < hit_t)
        hit_t = np.where(better, t_cand, hit_t)
        e_hit_t = np.where(better, e_cand, e_hit_t)
        if compute_normals:
            region_id = np.where(better, REGION_BORE_BASE + i, region_id)
            seg_idx = np.where(better, i, seg_idx)

    if np.any(in_bore_lo):
        fwd_mask = in_bore_lo & (d[:, 2] >= 0.0)
        bwd_mask = in_bore_lo & (d[:, 2] < 0.0)
        if np.any(fwd_mask):
            for i in range(prof.segment_count):
                scan_segment(i, fwd_mask)
        if np.any(bwd_mask):
            for i in range(prof.segment_count - 1, -1, -1):
                scan_segment(i, bwd_mask)

    normal_kind = np.full(n, NORMAL_NONE, dtype=np.int8)
    normal_local = np.full((n, 3), np.nan, dtype=float)
    if compute_normals:
        is_hit = np.isfinite(hit_t) & (~ambig)
        normal_kind = np.where(is_hit, NORMAL_SMOOTH, normal_kind)
        is_start = is_hit & (region_id == REGION_INTERIOR)
        normal_kind = np.where(is_start, NORMAL_INTERIOR, normal_kind)

        m_front = is_hit & (normal_kind == NORMAL_SMOOTH) & (region_id == REGION_FRONT_FACE)
        m_back = is_hit & (normal_kind == NORMAL_SMOOTH) & (region_id == REGION_BACK_FACE)
        m_outer = is_hit & (normal_kind == NORMAL_SMOOTH) & (region_id == REGION_OUTER_WALL)
        normal_local[m_front] = (0.0, 0.0, -1.0)
        normal_local[m_back] = (0.0, 0.0, 1.0)
        if np.any(m_outer):
            pt_o = x[m_outer, :2] + hit_t[m_outer, None] * d[m_outer, :2]
            normal_local[m_outer, :2] = pt_o / prof.outer_radius
            normal_local[m_outer, 2] = 0.0
        for i in range(prof.segment_count):
            mi = is_hit & (normal_kind == NORMAL_SMOOTH) & (region_id == REGION_BORE_BASE + i)
            if np.any(mi):
                za_s, ra_s = prof.stations[i]
                zb_s, rb_s = prof.stations[i + 1]
                slope = (rb_s - ra_s) / (zb_s - za_s)
                pt_b = x[mi, :2] + hit_t[mi, None] * d[mi, :2]
                rho_b = np.hypot(pt_b[:, 0], pt_b[:, 1])
                den = math.hypot(1.0, slope)
                normal_local[mi, 0] = -pt_b[:, 0] / (rho_b * den)
                normal_local[mi, 1] = -pt_b[:, 1] / (rho_b * den)
                normal_local[mi, 2] = slope / den

    amb_idx = np.flatnonzero(ambig)
    if amb_idx.size:
        for idx in amb_idx:
            t_ex, rid_ex, si_ex, nk_ex, nloc_ex = _exact_profile_hit(baffle, n_int, a[idx], b[idx])
            hit_t[idx] = t_ex
            if compute_normals:
                region_id[idx] = rid_ex
                seg_idx[idx] = si_ex
                normal_kind[idx] = nk_ex
                if nloc_ex is not None:
                    normal_local[idx] = nloc_ex
                else:
                    normal_local[idx] = (np.nan, np.nan, np.nan)

    is_hit_final = np.isfinite(hit_t)
    normal_world = np.full((n, 3), np.nan, dtype=float)
    if compute_normals:
        smooth = normal_kind == NORMAL_SMOOTH
        if np.any(smooth):
            normal_world[smooth] = normal_local[smooth] @ axes.T
            if n_int is not None:
                # Re-express smooth normals in the component's actual frame (including roll).
                normal_local[smooth] = normal_world[smooth] @ baffle.axes

    res = ProfileHitResult(
        t=hit_t,
        hit=is_hit_final,
        region_id=region_id,
        segment_index=seg_idx,
        normal_kind=normal_kind,
        normal_local=normal_local,
        normal_world=normal_world,
        region_names=prof.region_names,
    )
    if _return_ambig:
        return res, ambig
    return res


def intersect_profile(baffle: ProfileBaffle, starts, ends) -> ProfileHitResult:
    """Intersect finite 3D world-space segments with a ProfileBaffle, returning hit metadata."""
    return _intersect_profile_impl(baffle, starts, ends, compute_normals=True)


def profile_first_hit(baffle: ProfileBaffle, starts, ends) -> np.ndarray:
    """Return (N,) float64 array of earliest material contact fractions in [0, 1], or inf."""
    return _intersect_profile_impl(baffle, starts, ends, compute_normals=False).t


def segment_profile_contact(baffle: ProfileBaffle, start_w, end_w) -> str:
    """Classify finite segment contact against ProfileBaffle: 'contact', 'separated', or 'unresolved'."""
    res, ambig = _intersect_profile_impl(baffle, start_w, end_w, compute_normals=False, _return_ambig=True)
    t_val = float(res.t[0])
    n_int = _cardinal_normal(baffle.az, baffle.el)
    if n_int is not None or not bool(ambig[0]):
        return "contact" if math.isfinite(t_val) else "separated"
    # Non-cardinal pose whose fast path flagged grazing within binary64 transform error:
    # Decimal(140) resolves exact degree angles, but report 'unresolved' when the ray
    # straddles the boundary within the binary64 transform error budget.
    a_w = np.asarray(start_w, dtype=float)
    b_w = np.asarray(end_w, dtype=float)
    if math.isfinite(t_val):
        pt = a_w + t_val * (b_w - a_w)
        dist_pt = profile_distance(baffle, pt)
        if float(dist_pt.distance_mm[0]) <= 4.0 * float(dist_pt.error_bound_mm[0]):
            return "contact"
    return "unresolved"
