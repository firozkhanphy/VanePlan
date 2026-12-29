"""VanePlan bench model. Coordinates in mm, orientation in degrees, power in mW."""

from __future__ import annotations

import argparse
import csv
import json
import math
from dataclasses import asdict, dataclass, fields, replace
from itertools import product
from pathlib import Path

import numpy as np
from scipy.stats import qmc

Vec = tuple[float, float, float]
EPS = 1e-10
SCHEMA = "vaneplan.bench/1"


def numbers(values):
    if any(
        type(x) not in (int, float) or not math.isfinite(x) or abs(x) > 1e8
        for x in values
    ):
        raise ValueError("Use finite numbers within ±100 million.")


def vector(x, n=3):
    if not isinstance(x, (tuple, list)) or len(x) != n:
        raise ValueError(f"Expected {n} coordinates.")
    numbers(x)
    return np.array(x, float)


def frame(az, el, roll=0):
    """Columns are local horizontal u, vertical v and face normal n."""
    a, e, r = np.radians([az, el, roll])
    ca, ce, cr = np.cos([a, e, r])
    sa, se, sr = np.sin([a, e, r])
    u = np.array([-sa, ca, 0.0])
    v = np.array([-ca * se, -sa * se, ce])
    n = np.array([ca * ce, sa * ce, se])
    return np.column_stack((u * cr + v * sr, v * cr - u * sr, n))


def _common(item):
    if not isinstance(item.name, str) or not item.name.strip() or len(item.name) > 80:
        raise ValueError("Use a nonempty name up to 80 characters.")
    if type(item.enabled) is not bool:
        raise ValueError("Use a boolean for enabled.")
    for f in fields(item):
        if f.name not in (
            "name",
            "enabled",
            "outline",
            "opening",
            "center",
            "start",
            "end",
            "outer",
            "hole",
        ):
            numbers([getattr(item, f.name)])


@dataclass(frozen=True)
class Beam:
    name: str
    start: Vec
    end: Vec
    waist: float = 1.0
    waist_s: float = 0.0
    wavelength_nm: float = 1064.0
    tail_ppm: float = 1.0
    offset: float = 0.0
    pointing_mrad: float = 0.0
    reserve: float = 0.15
    enabled: bool = True

    def __post_init__(self):
        _common(self)
        if np.linalg.norm(vector(self.end) - vector(self.start)) < 1e-5:
            raise ValueError("Beam endpoints must differ.")
        if (
            min(self.waist, self.wavelength_nm) < 1e-6
            or math.pi * self.waist < 10 * self.wavelength_nm * 1e-6
        ):
            raise ValueError("Check wavelength and paraxial waist radius.")
        if (
            not 1e-12 <= self.tail_ppm < 1e6
            or min(self.pointing_mrad, self.offset, self.reserve) < 0
            or self.pointing_mrad > 100
        ):
            raise ValueError("Check tail, offset, reserve and pointing (0–100 mrad).")

    @property
    def length(self):
        return float(np.linalg.norm(vector(self.end) - vector(self.start)))

    def envelope(self, s):
        zr = math.pi * self.waist**2 / (self.wavelength_nm * 1e-6)
        k = math.sqrt(-math.log(self.tail_ppm * 1e-6) / 2)
        return (
            k * self.waist * np.hypot(1.0, (s - self.waist_s) / zr)
            + self.offset
            + s * math.tan(0.001 * self.pointing_mrad)
            + self.reserve
        )


def return_leg(beam, shift=(0.0, 6.0, 0.0), extra_path=0.0, name="Return"):
    """Generate an independent antiparallel leg after an ideal lateral translation."""
    delta = vector(shift)
    numbers([extra_path])
    if (
        extra_path < 0
        or abs(delta @ (vector(beam.end) - vector(beam.start))) / beam.length > 1e-8
    ):
        raise ValueError(
            "The shift must be transverse and internal travel nonnegative."
        )
    turn = beam.length + extra_path
    return replace(
        beam,
        name=name,
        start=(vector(beam.end) + delta).tolist(),
        end=(vector(beam.start) + delta).tolist(),
        waist_s=beam.waist_s - turn,
        offset=beam.offset + turn * math.tan(beam.pointing_mrad * 0.001),
    )


@dataclass(frozen=True)
class Plate:
    name: str
    center: Vec
    az: float = 0.0
    el: float = 0.0
    roll: float = 0.0
    outline: str = "box"
    outer: tuple[float, float] = (32.0, 20.0)
    opening: str = "ellipse"
    hole: tuple[float, float] = (10.0, 6.0)
    thickness: float = 2.0
    enabled: bool = True

    def __post_init__(self):
        _common(self)
        vector(self.center)
        a, b = vector(self.outer, 2), vector(self.hole, 2)
        if self.outline not in ("ellipse", "box") or self.opening not in (
            "ellipse",
            "box",
            "solid",
        ):
            raise ValueError("Select box or ellipse, or solid for no opening.")
        if self.thickness < 0 or min(a) < 1e-5 or min(b) < 0:
            raise ValueError("Check plate thickness and half sizes.")
        if self.opening != "solid" and (
            min(b) < 1e-5
            or np.any(b >= a)
            or (
                self.outline == "ellipse"
                and self.opening == "box"
                and np.linalg.norm(b / a) >= 1
            )
        ):
            raise ValueError(
                "The entire hole must be positive and strictly inside the outline."
            )

    @property
    def axes(self):
        return frame(self.az, self.el, self.roll)


@dataclass(frozen=True)
class Disk:
    name: str
    center: Vec
    az: float = 0.0
    el: float = 0.0
    radius: float = 5.0
    enabled: bool = True

    def __post_init__(self):
        _common(self)
        vector(self.center)
        if self.radius < 0 or (self.radius == 0 and not isinstance(self, Source)):
            raise ValueError(
                "A receiver needs positive radius. Use zero only for a point source."
            )

    @property
    def axes(self):
        return frame(self.az, self.el)


@dataclass(frozen=True)
class Source(Disk):
    power_mw: float = 1.0

    def __post_init__(self):
        super().__post_init__()
        if self.power_mw < 0:
            raise ValueError("Diffuse source power cannot be negative.")


KINDS = {"beams": Beam, "plates": Plate, "sources": Source, "receivers": Disk}


@dataclass(frozen=True)
class Bench:
    beams: tuple = ()
    plates: tuple = ()
    sources: tuple = ()
    receivers: tuple = ()

    def __post_init__(self):
        names = set()
        for key, cls in KINDS.items():
            items = getattr(self, key)
            if not isinstance(items, (tuple, list)) or len(items) > 100:
                raise ValueError("Use lists of up to 100 objects per type.")
            for item in items:
                if type(item) != cls or item.name in names:
                    raise ValueError(
                        "Each component must have a unique name and the right type."
                    )
                names.add(item.name)

    def json(self):
        return (
            json.dumps({"schema": SCHEMA, **asdict(self)}, indent=2, allow_nan=False)
            + "\n"
        )

    def change(self, key, i, obj):
        values = list(getattr(self, key))
        if obj is None:
            del values[i]
        elif i == len(values):
            values.append(obj)
        else:
            values[i] = obj
        return replace(self, **{key: tuple(values)})


def read_scene(data):
    if not isinstance(data, dict):
        raise TypeError("Expected a VanePlan JSON object.")
    if "design" in data:
        return from_tube(data)
    if data.get("schema") != SCHEMA or set(data) - set(KINDS) - {"schema"}:
        raise ValueError(
            "Unknown format. Open a bench scene or a saved 0.2 tube layout."
        )
    if any(not isinstance(data.get(k, []), list) for k in KINDS):
        raise ValueError("Each component collection must be a list.")
    try:
        return Bench(
            **{
                k: tuple(cls(**obj) for obj in data.get(k, []))
                for k, cls in KINDS.items()
            }
        )
    except TypeError as e:
        raise ValueError(f"Invalid component. {e}") from e


def from_tube(data):
    """Import fixed 0.2 geometry. The legacy wall visibility model remains separate."""
    from beamtube import run_case

    if "layout" not in data:
        raise ValueError("Save the fixed layout in the 0.2 workspace first.")
    d = run_case(data)["design"]
    f = math.tan(d["pointing_mrad"] * 0.001)
    beam = Beam(
        "Tube beam",
        (0, 0, 0),
        (d["length"], 0, 0),
        d["waist"],
        d["waist_z"],
        d["wavelength_nm"],
        d["clip_ppm"],
        d["offset"] + abs(d["pivot_z"]) * f,
        d["pointing_mrad"],
        d["reserve"],
    )
    plates = tuple(
        Plate(
            f"Vane {i + 1}",
            (z, 0, 0),
            outline="ellipse",
            outer=(d["radius"],) * 2,
            hole=(a, a),
            thickness=d["thickness"],
        )
        for i, (z, a) in enumerate(data["layout"])
    )
    return Bench((beam,), plates)


def demo():
    out = Beam(
        "Outbound",
        (0, -3, 0),
        (260, -3, 0),
        waist=1.15,
        waist_s=95,
        offset=0.20,
        pointing_mrad=0.45,
    )
    return Bench(
        (out, return_leg(out, extra_path=24)),
        (Plate("Aperture 1", (118, 0, 0), az=20, outer=(31, 19), hole=(10, 5)),),
        (Source("Scatter A", (251, 19, 1), az=180, radius=3, power_mw=0.8),),
        (Disk("Receiver", (6, 3, 0), radius=6),),
    )


def _slab(x, dx, half):
    # A parallel ray either stays in the slab for the full segment or misses it.
    parallel = np.abs(dx) < 1e-14
    denom = np.where(parallel, 1.0, dx)
    a, b = (-half - x) / denom, (half - x) / denom
    return np.where(
        parallel, np.where(abs(x) <= half + EPS, -np.inf, np.inf), np.minimum(a, b)
    ), np.where(parallel, np.inf, np.maximum(a, b))


def _extent(x, d, kind, size):
    if kind == "box":
        a, b = _slab(x[:, 0], d[:, 0], size[0])
        c, e = _slab(x[:, 1], d[:, 1], size[1])
        return np.maximum(a, c), np.minimum(b, e)
    x, d = x[:, :2] / size, d[:, :2] / size
    a = np.sum(d * d, axis=1)
    b = np.sum(x * d, axis=1)
    c = np.sum(x * x, axis=1) - 1
    # In 2D b^2-ac = |d|^2 - cross(x,d)^2. Avoid cancellation on long rays.
    disc = a - (x[:, 0] * d[:, 1] - x[:, 1] * d[:, 0]) ** 2
    parallel = a < 1e-28
    denom = np.where(parallel, 1.0, a)
    root = np.sqrt(np.maximum(0.0, disc))
    lo = np.where(disc >= -EPS * a, (-b - root) / denom, np.inf)
    return np.where(parallel, np.where(c <= EPS, -np.inf, np.inf), lo), np.where(
        parallel, np.inf, (-b + root) / denom
    )


def first_hit(plate, starts, ends):
    """Fraction to first contact with material, inf for every clear segment."""
    a, b = np.broadcast_arrays(
        np.atleast_2d(starts).astype(float), np.atleast_2d(ends).astype(float)
    )
    if (
        a.ndim != 2
        or a.shape[1] != 3
        or not (np.isfinite(a).all() and np.isfinite(b).all())
    ):
        raise ValueError("Expected finite 3D segments.")
    x, d = (a - plate.center) @ plate.axes, (b - a) @ plate.axes
    lo, hi = _slab(x[:, 2], d[:, 2], plate.thickness / 2)
    u, v = _extent(x, d, plate.outline, plate.outer)
    lo = np.maximum(0.0, np.maximum(lo, u))
    hi = np.minimum(1.0, np.minimum(hi, v))
    hit = np.where(lo <= hi, lo, np.inf)
    if plate.opening != "solid":
        start, end = _extent(x, d, plate.opening, plate.hole)
        # Rays on the bore rim see material, including ones parallel to the side.
        p = (x[:, :2] + lo.clip(0, 1)[:, None] * d[:, :2]) / plate.hole
        inside = (
            np.max(abs(p), axis=1)
            if plate.opening == "box"
            else np.linalg.norm(p, axis=1)
        ) < 1.0 - 1e-12
        hit = np.where(
            (lo <= hi) & inside & (lo > start), np.where(end <= hi, end, np.inf), hit
        )
    return hit


@dataclass(frozen=True)
class ClearanceResult:
    """Diagnostics separating geometric bounds, witness violations and clipping.

    All distances are in mm relative to the sphere-swept protected beam envelope
    (Gaussian k*w(s) + offset + s*tan(pointing) + reserve). Optical clipping
    loss is intentionally not computed here; even an envelope violation only
    flags a geometric excursion relative to the nominal k*w(s) contour.
    """

    lower_bound_mm: float
    upper_bound_mm: float
    raw_upper_bound_mm: float
    axis_distance_mm: float
    s_mm: float
    gap_mm: float
    status: str
    converged: bool
    ellipse_converged: bool
    stop_reason: str
    geometry_bound: str
    beam_bound: str
    axis_intersects: bool
    iterations: int
    max_active_points: int


def _ellipse_lower_bound(uv, size):
    """Closed-form signed lower bound on distance to an axis-aligned ellipse."""
    norm = np.linalg.norm(uv / size, axis=1)
    m = min(float(size[0]), float(size[1]))
    # Inside, inscribe a ball by bounding the quadratic term in the ellipse
    # equation by r^2/m^2. Retained only as a finite unconverged fallback.
    t = m * np.linalg.norm(uv / np.square(size), axis=1)
    return m * np.where(
        norm < 1.0, t - np.sqrt(np.maximum(0.0, t * t + 1.0 - norm * norm)), norm - 1.0
    )


def _solve_ellipse_root(p_hat, q_hat, r, c, mode, max_iter, rtol):
    """Safeguarded Newton solver on a strictly monotone convex branch.

    mode == "outside": solve g(t) = (p/(t+1))^2 + (r*q/(t+r^2))^2 - 1 = 0, t > 0.
    mode == "near_in": solve h(d) = (p/(1-d))^2 + (r*q/(r^2-d))^2 - 1 = 0, 0 < d < r^2/2.
    mode == "deep_in": solve f(s) = (p/(s+c))^2 + (r*q/s)^2 - 1 = 0, 0 < s <= r^2/2.
    """
    r2 = r * r
    rq = r * q_hat
    if mode == "outside":
        lo = np.maximum(0.0, np.maximum(rq - r2, p_hat - 1.0))
        hi = np.maximum(lo, np.hypot(p_hat, rq) - r2)
        x = np.where((lo > 0.0) & (hi > 16.0 * lo), np.sqrt(lo * hi), lo)
    elif mode == "near_in":
        lo = np.zeros_like(p_hat)
        hi = np.maximum(0.0, np.minimum(0.5 * r2, np.minimum(r2 - rq, 1.0 - p_hat)))
        x = 0.5 * hi
    else:
        p_minus_c = np.where(p_hat > 0.5, (p_hat - 1.0) + r2, p_hat - c)
        lo = np.maximum(rq, p_minus_c)
        hi = np.maximum(lo, np.minimum(0.5 * r2, np.hypot(p_hat, rq)))
        x = np.where((lo > 0.0) & (hi > 16.0 * lo), np.sqrt(lo * hi), lo)

    done = hi <= lo
    eps = np.finfo(float).eps
    tol_scale = max(float(rtol), 64.0 * eps)
    # Use sign_inc = +1 when residual increases with x, -1 when decreasing.
    sign_inc = 1.0 if mode == "near_in" else -1.0
    for _ in range(max_iter):
        active = ~done
        if not np.any(active):
            break
        xa = x[active]
        pa = p_hat[active]
        rqa = rq[active]
        if mode == "outside":
            d1 = xa + 1.0
            d2 = xa + r2
        elif mode == "near_in":
            d1 = 1.0 - xa
            d2 = r2 - xa
        else:
            d1 = xa + c
            d2 = xa
        A = pa / d1
        B = rqa / d2
        m = np.hypot(A, B)
        val = (m - 1.0) * (m + 1.0)
        loa = lo[active]
        hia = hi[active]
        # Tighten bracket strictly based on residual sign.
        if sign_inc > 0:
            go_right = val < 0.0
        else:
            go_right = val > 0.0
        loa = np.where(go_right, xa, loa)
        hia = np.where(go_right, hia, xa)

        bracket_tol = tol_scale * np.maximum(np.abs(loa), np.abs(hia))
        converged_now = (np.abs(val) <= tol_scale) | (hia - loa <= bracket_tol)
        deriv_mag = 2.0 * (A * A / d1 + B * B / d2)
        step = np.where(
            deriv_mag > 0.0, sign_inc * val / np.where(deriv_mag > 0.0, deriv_mag, 1.0), np.nan
        )
        cand = xa - step
        use_newton = np.isfinite(cand) & (cand > loa) & (cand < hia)
        # Geometric midpoint prevents slow linear creep across orders of magnitude.
        bisect = np.where(
            (loa > 0.0) & (hia > 4.0 * loa),
            np.sqrt(loa * hia),
            0.5 * (loa + hia),
        )
        next_x = np.where(converged_now, xa, np.where(use_newton, cand, bisect))
        lo[active] = loa
        hi[active] = hia
        x[active] = next_x
        done[active] = converged_now | (hia <= loa) | (next_x == loa) | (next_x == hia)

    if mode == "outside":
        dist = x * np.hypot(p_hat / (x + 1.0), q_hat / (x + r2))
    elif mode == "near_in":
        dist = -x * np.hypot(p_hat / (1.0 - x), q_hat / (r2 - x))
    else:
        dist = -(r2 - x) * np.hypot(p_hat / (x + c), q_hat / x)
    return dist, done


def ellipse_signed_distance(uv, size, *, max_iter=64, rtol=1e-13, return_info=False):
    """Exact signed Euclidean distance to an axis-aligned ellipse (negative inside).

    Uses dimensionless Eberly normal-equation reduction with three cancellation-free
    branches (outside, near-boundary inside, deep inside), closed-form solutions for
    circles and coordinate axes (including inside the evolute cusp), and safeguarded
    Newton updates with geometric bisection fallback. Unconverged points fall back
    to the finite conservative inscribed-ball lower bound and set converged=False.
    """
    pts = np.asarray(uv, dtype=float)
    if pts.ndim != 2 or pts.shape[1] != 2 or not np.all(np.isfinite(pts)):
        raise ValueError("Expected a finite (N, 2) array of points.")
    semi = np.asarray(size, dtype=float)
    if semi.shape != (2,) or not np.all(np.isfinite(semi)) or np.any(semi <= 0.0):
        raise ValueError("Expected two positive finite ellipse semi-axes.")
    if type(max_iter) is not int or max_iter < 0 or not math.isfinite(rtol) or rtol <= 0.0:
        raise ValueError("Expected nonnegative integer max_iter and positive finite rtol.")

    n = len(pts)
    if n == 0:
        out = np.empty(0, dtype=float)
        if return_info:
            return out, {"converged": True, "unconverged_count": 0}
        return out

    e0, e1 = float(semi[0]), float(semi[1])
    if e0 == e1:
        out = np.hypot(pts[:, 0], pts[:, 1]) - e0
        if return_info:
            return out, {"converged": True, "unconverged_count": 0}
        return out

    if e0 >= e1:
        a, b = e0, e1
        p = np.abs(pts[:, 0])
        q = np.abs(pts[:, 1])
    else:
        a, b = e1, e0
        p = np.abs(pts[:, 1])
        q = np.abs(pts[:, 0])

    r = b / a
    # Avoid cancellation in 1 - r^2 when r is close to 1 and overflow at huge scales.
    c = ((a - b) / a) * ((a + b) / a)
    p_hat = p / a
    q_hat = q / a

    out = np.empty(n, dtype=float)
    converged = np.ones(n, dtype=bool)

    on_minor = p_hat == 0.0
    on_major = (~on_minor) & (q_hat == 0.0)
    general = ~(on_minor | on_major)

    if np.any(on_minor):
        out[on_minor] = a * (q_hat[on_minor] - r)

    if np.any(on_major):
        pm = p_hat[on_major]
        inside_evolute = pm < c
        # r^2 + (c - p)(c + p)/c equals 1 - p^2/c without cancellation near cusp.
        rad = r * r + ((c - pm) * (c + pm)) / c
        out[on_major] = np.where(
            inside_evolute,
            -a * r * np.sqrt(np.maximum(0.0, rad)),
            a * (pm - 1.0),
        )

    if np.any(general):
        idx = np.flatnonzero(general)
        pg = p_hat[idx]
        qg = q_hat[idx]
        norm = np.hypot(pg, qg / r)
        on_edge = norm == 1.0
        out[idx[on_edge]] = 0.0

        outside_mask = norm > 1.0
        if np.any(outside_mask):
            sub = idx[outside_mask]
            dist, ok = _solve_ellipse_root(
                pg[outside_mask], qg[outside_mask], r, c, "outside", max_iter, rtol
            )
            out[sub] = a * dist
            converged[sub] = ok

        inside_mask = norm < 1.0
        if np.any(inside_mask):
            pi_ = pg[inside_mask]
            qi_ = qg[inside_mask]
            sub_in = idx[inside_mask]
            # Split at t = -r^2/2 (s = r^2/2) so neither delta nor r^2-s cancels.
            r2_half = 0.5 * r * r
            near_in = np.hypot(pi_ / (1.0 - r2_half), 2.0 * qi_ / r) > 1.0
            if np.any(near_in):
                sub = sub_in[near_in]
                dist, ok = _solve_ellipse_root(
                    pi_[near_in], qi_[near_in], r, c, "near_in", max_iter, rtol
                )
                out[sub] = a * dist
                converged[sub] = ok
            deep_in = ~near_in
            if np.any(deep_in):
                sub = sub_in[deep_in]
                dist, ok = _solve_ellipse_root(
                    pi_[deep_in], qi_[deep_in], r, c, "deep_in", max_iter, rtol
                )
                out[sub] = a * dist
                converged[sub] = ok

    unconverged_count = int(np.count_nonzero(~converged))
    if unconverged_count:
        out[~converged] = _ellipse_lower_bound(pts[~converged], semi)

    if return_info:
        return out, {
            "converged": unconverged_count == 0,
            "unconverged_count": unconverged_count,
        }
    return out


def _side(uv, kind, size):
    """Signed distance to footprint (exact for ellipse/circle and interior box; positive outside)."""
    if kind == "box":
        return np.max(np.abs(uv) - size, axis=1)
    return ellipse_signed_distance(uv, size)


def _side_with_info(uv, kind, size):
    if kind == "box":
        return np.max(np.abs(uv) - size, axis=1), True
    dist, info = ellipse_signed_distance(uv, size, return_info=True)
    return dist, info["converged"]


def _is_box_outer_corner(uv, size):
    return (abs(uv[0]) > size[0]) and (abs(uv[1]) > size[1])


def clearance_report(beam, plate, precision=0.002, *, max_depth=45, max_points=32768):
    """Certified branch-and-bound clearance analysis with convergence diagnostics."""
    if not math.isfinite(precision) or precision <= 0:
        raise ValueError("Positive precision required.")
    if type(max_depth) is not int or max_depth < 1 or type(max_points) is not int or max_points < 1:
        raise ValueError("Positive integer max_depth and max_points required.")
    start = (vector(beam.start) - plate.center) @ plate.axes
    length = beam.length
    direction = (vector(beam.end) - beam.start) @ plate.axes / length
    # The envelope derivative is bounded by the asymptotic divergence and walk.
    lip = (
        1
        + math.tan(0.001 * beam.pointing_mrad)
        + math.sqrt(-0.5 * math.log(beam.tail_ppm * 1e-6))
        * beam.wavelength_nm
        * 1e-6
        / (math.pi * beam.waist)
    )
    # At the midpoint the computed distance is exact for ellipses/circles (and
    # interior boxes) or a lower bound otherwise. True distance to a fixed closed
    # set changes at most one unit per unit of travel. Retain the discarded cutoff
    # floor in the final lower bound.
    s = np.array([length / 2])
    half = length / 2
    best = math.inf
    best_s = float(length / 2)
    best_dist = math.inf
    best_uv = np.zeros(2)
    best_gap_outer = -math.inf
    best_gap_hole = -math.inf
    ellipse_converged = True
    stop_reason = "max_depth"
    iterations = 0
    max_active_points = 1

    for iterations in range(1, max_depth + 1):
        max_active_points = max(max_active_points, len(s))
        p = start + s[:, None] * direction
        outer_gap, ok_outer = _side_with_info(p[:, :2], plate.outline, plate.outer)
        ellipse_converged = ellipse_converged and ok_outer
        if plate.opening != "solid":
            hole_side, ok_hole = _side_with_info(p[:, :2], plate.opening, plate.hole)
            ellipse_converged = ellipse_converged and ok_hole
            hole_gap = -hole_side
            gap = np.maximum(outer_gap, hole_gap)
        else:
            hole_gap = np.full(len(s), -np.inf)
            gap = outer_gap
        dist = np.hypot(
            np.maximum(gap, 0.0), np.maximum(abs(p[:, 2]) - plate.thickness / 2, 0.0)
        )
        margin = dist - beam.envelope(s)
        idx = int(np.argmin(margin))
        cand_best = float(margin[idx])
        if cand_best < best:
            best = cand_best
            best_s = float(s[idx])
            best_dist = float(dist[idx])
            best_uv = p[idx, :2].copy()
            best_gap_outer = float(outer_gap[idx])
            best_gap_hole = float(hole_gap[idx])
        lower = cand_best - lip * half
        if lower >= best:
            stop_reason = "exact"
            break
        if lip * half <= precision:
            stop_reason = "precision"
            break
        if len(s) >= max_points:
            stop_reason = "max_points"
            break
        s = s[margin - lip * half <= best]
        half /= 2
        s = np.concatenate((s - half, s + half))

    lower_bound = float(min(best, lower))
    upper_bound = float(best)
    raw_upper_bound = float(upper_bound + beam.reserve)
    gap_mm = float(max(0.0, upper_bound - lower_bound))
    refinement_converged = stop_reason in ("exact", "precision")
    converged = refinement_converged and ellipse_converged
    if not ellipse_converged:
        stop_reason = "ellipse_unconverged"

    outer_controls = best_gap_outer >= best_gap_hole and best_gap_outer > 0.0
    if not ellipse_converged:
        geometry_bound = "conservative_ellipse_fallback"
    elif plate.outline == "box" and outer_controls and _is_box_outer_corner(best_uv, plate.outer):
        geometry_bound = "conservative_box_corner_bound"
    else:
        geometry_bound = "exact_plate_distance"

    if not ellipse_converged:
        status = "unresolved"
    elif lower_bound >= 0.0:
        status = "clear"
    elif geometry_bound == "conservative_box_corner_bound":
        status = "unresolved"
    elif raw_upper_bound < 0.0:
        status = "envelope_violation"
    elif upper_bound < 0.0:
        status = "reserve_exceeded"
    else:
        status = "unresolved"

    return ClearanceResult(
        lower_bound_mm=lower_bound,
        upper_bound_mm=upper_bound,
        raw_upper_bound_mm=raw_upper_bound,
        axis_distance_mm=best_dist,
        s_mm=best_s,
        gap_mm=gap_mm,
        status=status,
        converged=converged,
        ellipse_converged=ellipse_converged,
        stop_reason=stop_reason,
        geometry_bound=geometry_bound,
        beam_bound="sphere_swept_envelope",
        axis_intersects=best_dist == 0.0,
        iterations=iterations,
        max_active_points=max_active_points,
    )


def clearance(beam, plate, precision=0.002):
    """Lower bound on clearance of the protected swept volume, including both endpoints."""
    return clearance_report(beam, plate, precision=precision).lower_bound_mm


def _disk_points(disk, xy):
    r = disk.radius * np.sqrt(xy[:, 0])
    angle = 2 * math.pi * xy[:, 1]
    return (
        np.column_stack((r * np.cos(angle), r * np.sin(angle))) @ disk.axes[:, :2].T
        + disk.center
    )


def illuminate(src, rec, order=12, seed=17):
    """Importance sample uniform source and receiver areas, not emission angles."""
    if type(order) != int or not 5 <= order <= 18:
        raise ValueError("Use 5 to 18 as the base-2 sample exponent.")
    # Reject overlapping bounding spheres rather than estimate a singular integral.
    if np.linalg.norm(vector(src.center) - rec.center) <= src.radius + rec.radius:
        raise ValueError(f"Separate the bounding spheres of {src.name} and {rec.name}.")
    xy = qmc.Sobol(4, scramble=True, seed=seed).random_base2(order)
    a, b = _disk_points(src, xy[:, :2]), _disk_points(rec, xy[:, 2:])
    d = b - a
    r2 = np.sum(d * d, axis=1)
    ca = np.maximum(d @ src.axes[:, 2], 0.0)
    cb = np.maximum(-d @ rec.axes[:, 2], 0.0)
    w = src.power_mw * rec.radius**2 * ca * cb / (r2 * r2 * len(a))
    return a, b, w


def active(items):
    return [i for i in items if i.enabled]


def analyse(scene, order=12, seed=17, draw=0):
    """Pairwise, one-sided transfer and conservative clearance after reserve."""
    if type(order) is not int or not 5 <= order <= 18:
        raise ValueError("Use 5 to 18 as the base-2 sample exponent.")
    plates = active(scene.plates)
    checks = []
    for b, p in product(active(scene.beams), plates):
        cr = clearance_report(b, p)
        checks.append(
            {
                "beam": b.name,
                "plate": p.name,
                "margin_mm": cr.lower_bound_mm,
                "upper_bound_mm": cr.upper_bound_mm,
                "raw_upper_bound_mm": cr.raw_upper_bound_mm,
                "gap_mm": cr.gap_mm,
                "status": cr.status,
                "converged": cr.converged,
                "stop_reason": cr.stop_reason,
                "geometry_bound": cr.geometry_bound,
                "beam_bound": cr.beam_bound,
                "axis_intersects": cr.axis_intersects,
            }
        )
    pairs = []
    for src, rec in product(active(scene.sources), active(scene.receivers)):
        a, b, w = illuminate(src, rec, order, seed)
        stop = np.full(len(a), np.inf)
        index = np.full(len(a), -1)
        for i, plate in enumerate(plates):
            t = first_hit(plate, a, b)
            index[t < stop] = i
            stop = np.minimum(t, stop)
        before = float(w.sum())
        after = float(w[index < 0].sum())
        rec_row = {
            "source": src.name,
            "receiver": rec.name,
            "bare_mw": before,
            "remaining_mw": after,
            "transmission": after / before if before else None,
            "visible_samples": int(((index < 0) & (w > 0)).sum()),
            "blocked_mw": {
                p.name: float(w[index == i].sum()) for i, p in enumerate(plates)
            },
        }
        if draw:
            rec_row["rays"] = []
            for j in np.flatnonzero(w > 0)[:draw]:
                end = a[j] + min(1.0, stop[j]) * (b[j] - a[j])
                rec_row["rays"].append(
                    (a[j].tolist(), end.tolist(), bool(index[j] >= 0))
                )
        pairs.append(rec_row)
    return {
        "checks": checks,
        "pairs": pairs,
        "samples_per_pair": 2**order,
        "seed": seed,
        "min_margin_mm": min((c["margin_mm"] for c in checks), default=None),
    }


def variants(plate, compare):
    """Match local open area at each scale. Keep the aspect ratio except on a circle."""
    u, v = plate.hole
    if plate.opening == "solid":
        return [("solid", u, v)]
    name = "circle" if plate.opening == "ellipse" and u == v else plate.opening
    shapes = [(name, u, v)]
    if not compare:
        return shapes
    area = (4 if name == "box" else math.pi) * u * v
    r = math.sqrt(area / math.pi)
    if name != "circle":
        shapes.append(("circle", r, r))
    if name != "box":
        ratio = math.sqrt(math.pi) / 2
        shapes.append(("box", ratio * u, ratio * v))
    elif u != v:
        ratio = 2 / math.sqrt(math.pi)
        shapes.append(("ellipse", ratio * u, ratio * v))
    return shapes


def apply_candidate(plate, row):
    return replace(
        plate,
        **{row["axis"]: row["degrees"]},
        opening="ellipse" if row["shape"] == "circle" else row["shape"],
        hole=(row["half_u_mm"], row["half_v_mm"]),
    )


def sweep(
    scene, index, angles, scales=(1.0,), order=12, seed=17, axis="az", compare=False
):
    """Rank the selected plate on a finite pose and opening grid for one receiver."""
    if not 0 <= index < len(scene.plates) or not scene.plates[index].enabled:
        raise ValueError("Select an enabled baffle.")
    if (
        not active(scene.beams)
        or len(active(scene.receivers)) != 1
        or not active(scene.sources)
    ):
        raise ValueError(
            "A sweep needs a protected beam, sources and exactly one enabled receiver."
        )
    if type(order) is not int or not 5 <= order <= 18:
        raise ValueError("Use 5 to 18 as the base-2 sample exponent.")
    if len(active(scene.sources)) * 2**order > 1048576:
        raise ValueError(
            "Lower the sample count or split the source group for this sweep."
        )
    if axis not in ("az", "el", "roll"):
        raise ValueError("Sweep az, el or roll.")
    plate = scene.plates[index]
    angles, scales = list(angles), list(scales)
    numbers(angles + scales)
    shapes = variants(plate, compare)
    if not 1 <= len(angles) * len(scales) * len(shapes) <= 500 or min(scales) <= 0:
        raise ValueError("Use 1–500 combinations and positive scales.")
    if plate.opening == "solid" and scales != [1.0]:
        raise ValueError("Use a single scale of 1 for a solid.")
    fixed = replace(scene, plates=scene.plates[:index] + scene.plates[index + 1 :])
    beams = active(scene.beams)
    def _aggregate_status(reports):
        statuses = {r.status for r in reports}
        for key in ("envelope_violation", "reserve_exceeded", "unresolved"):
            if key in statuses:
                return key
        return "clear"

    fixed_reports = [clearance_report(b, p) for b, p in product(beams, active(fixed.plates))]
    fixed_margin = min((r.lower_bound_mm for r in fixed_reports), default=math.inf)
    # Reuse identical samples and all other shadows for every candidate.
    samples = []
    for src in active(scene.sources):
        a, b, w = illuminate(src, active(scene.receivers)[0], order, seed)
        for p in active(fixed.plates):
            w[np.isfinite(first_hit(p, a, b))] = 0
        samples.append((a, b, w))
    a, b, w = (np.concatenate(q) for q in zip(*samples))
    if w.sum() == 0:
        raise ValueError(
            "No illuminated reference samples remain with the selected plate removed."
        )
    rows = []
    for angle, scale, (shape, u, v) in product(angles, scales, shapes):
        candidate = {
            "axis": axis,
            "degrees": angle,
            "scale": scale,
            "shape": shape,
            "half_u_mm": u * scale,
            "half_v_mm": v * scale,
        }
        try:
            p = apply_candidate(plate, candidate)
        except ValueError:
            continue
        reports = fixed_reports + [clearance_report(beam, p) for beam in beams]
        margin = min(fixed_margin, min(r.lower_bound_mm for r in reports))
        amount = float(w[np.isinf(first_hit(p, a, b))].sum())
        status = _aggregate_status(reports)
        rows.append(
            {
                **candidate,
                "margin_mm": margin,
                "clear": status == "clear",
                "clearance_status": status,
                "clearance_converged": all(r.converged for r in reports),
                "clearance_gap_mm": max(r.gap_mm for r in reports),
                "remaining_mw": amount,
                "relative_to_removed": amount / float(w.sum()),
            }
        )
    if not rows:
        raise ValueError("No aperture fits the outline on this grid.")
    return sorted(
        rows, key=lambda r: (not r["clear"], r["remaining_mw"], -r["margin_mm"])
    )


def write_csv(path, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "scene",
        nargs="?",
        type=Path,
        help="JSON scene or saved tube layout (default is a demo)",
    )
    parser.add_argument("--save", type=Path, help="Save an editable bench JSON file")
    parser.add_argument(
        "--order",
        type=int,
        default=12,
        help="Trace 2^order samples per source and receiver",
    )
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--sweep", help="Baffle name for a pose and size sweep")
    parser.add_argument(
        "--angles", type=float, nargs="+", default=list(range(-45, 46, 5))
    )
    parser.add_argument("--axis", choices=("az", "el", "roll"), default="az")
    parser.add_argument("--scales", type=float, nargs="+", default=[1.0])
    parser.add_argument(
        "--compare-openings", action="store_true", help="Include area-matched openings"
    )
    parser.add_argument("--csv", type=Path, help="Write the sweep table")
    args = parser.parse_args()
    try:
        if args.csv and not args.sweep:
            raise ValueError("--csv requires --sweep")
        scene = (
            read_scene(json.loads(args.scene.read_text(encoding="utf-8")))
            if args.scene
            else demo()
        )
        result = analyse(scene, args.order, args.seed)
        if args.sweep:
            i = [p.name for p in scene.plates].index(args.sweep)
            rows = sweep(
                scene,
                i,
                args.angles,
                args.scales,
                args.order,
                args.seed,
                args.axis,
                args.compare_openings,
            )
            result["sweep"] = rows
            if args.csv:
                write_csv(args.csv, rows)
        if args.save:
            args.save.write_text(scene.json(), encoding="utf-8")
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, TypeError, OSError, OverflowError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
