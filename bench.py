"""VanePlan bench model. Coordinates in mm, orientation in degrees, power in mW."""

from __future__ import annotations

import argparse
import csv
import functools
import json
import math
import os
import tempfile
from contextlib import contextmanager
from dataclasses import asdict, dataclass, fields, replace
from itertools import product
from pathlib import Path

import numpy as np
from scipy.stats import qmc

import beamtube
from baffle_profile import (
    AxisymmetricProfile,
    ProfileBaffle,
    profile_distance_local,
    profile_first_hit,
    segment_profile_contact,
)

Vec = tuple[float, float, float]
EPS = 1e-10
SCHEMA = "vaneplan.bench/1"
SCHEMA_PROFILES = "vaneplan.bench/2"


@contextmanager
def _atomic_text(path, *, newline=None):
    """Publish only a flushed, synced and closed sibling file (also on Windows)."""
    path = Path(path)
    temp = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline=newline, dir=path.parent,
        prefix=".vaneplan-", suffix=".tmp", delete=False,
    )
    try:
        with temp:
            yield temp
            temp.flush()
            os.fsync(temp.fileno())
        os.replace(temp.name, path)
    except BaseException:
        Path(temp.name).unlink(missing_ok=True)
        raise


def _native(value):
    """Normalize NumPy reals before arithmetic and JSON serialization."""
    if isinstance(value, np.generic):
        if value.dtype.kind in "iu":  # excludes booleans and timedelta64
            return int(value)
        if value.dtype.kind == "f":
            return float(value)
    return value


def _integer(value, name):
    value = _native(value)
    if type(value) is not int:
        raise ValueError(f"Expected an integer for {name}.")
    return value


def _number(value):
    value = _native(value)
    if type(value) not in (int, float) or not -1e8 <= value <= 1e8:
        raise ValueError("Use finite numbers within ±100 million.")
    return value


def numbers(values):
    """Validate finite bench inputs and return immutable Python scalars."""
    return tuple(map(_number, values))


def _coordinates(x, n):
    if not isinstance(x, (tuple, list)) or len(x) != n:
        raise ValueError(f"Expected {n} coordinates.")
    return numbers(x)


def vector(x, n=3):
    return np.array(_coordinates(x, n), float)


def frame(az, el, roll=0):
    """Columns are local horizontal u, vertical v and face normal n."""
    a, e, r = np.radians(numbers((az, el, roll)))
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
        if f.name in ("name", "enabled", "outline", "opening"):
            continue
        value = getattr(item, f.name)
        if f.name in ("center", "start", "end"):
            value = _coordinates(value, 3)
        elif f.name in ("outer", "hole"):
            value = _coordinates(value, 2)
        else:
            value = _number(value)
        object.__setattr__(item, f.name, value)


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
        if self.length < 1e-5:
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
        return float(np.linalg.norm(np.asarray(self.end, float) - self.start))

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
    extra_path = _number(extra_path)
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
        start=tuple(vector(beam.end) + delta),
        end=tuple(vector(beam.start) + delta),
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
        a, b = np.asarray(self.outer, float), np.asarray(self.hole, float)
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


def _tube_inputs(value):
    """Use the same scalar precision on import and JSON replay. Freeze keep-outs too."""
    if isinstance(value, dict):
        return {k: _tube_inputs(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return tuple(map(_tube_inputs, value))
    return _native(value)


@dataclass(frozen=True, init=False)
class TubeImport:
    """Historical fixed-layout check. Bench edits never requalify the tube."""

    design: beamtube.Design
    layout: tuple[tuple[float, float], ...]
    margins_mm: tuple[float, ...]
    clearance_ok: bool | None

    def __init__(self, data):
        if not isinstance(data, dict) or "layout" not in data:
            raise ValueError("Save the fixed layout in the 0.2 workspace first.")
        case = beamtube.run_case(_tube_inputs(data))
        rows = case["result"]["vanes"]
        layout = tuple((r["z"], r["bore"]) for r in rows)
        object.__setattr__(self, "design", beamtube.Design(**case["design"]))
        object.__setattr__(self, "layout", layout)
        object.__setattr__(self, "margins_mm", tuple(float(r["margin"]) for r in rows))
        object.__setattr__(self, "clearance_ok", case["result"].get("clearance_ok"))

    @property
    def status(self):
        if self.clearance_ok is False:
            return "failed_reserve"
        # A small negative margin can fall inside the tube solver's comparison slack.
        if self.clearance_ok is not True or any(
            m < self.design.reserve for m in self.margins_mm
        ):
            return "inconclusive"
        return "clear" if self.layout else "no_vanes"

    def source(self):
        return {"version": 1, "design": asdict(self.design), "layout": self.layout}

    def report(self):
        return {
            "status": self.status,
            "clearance_ok": self.clearance_ok,
            "reserve_mm": self.design.reserve,
            "vanes": [
                {
                    "z_mm": z,
                    "bore_mm": a,
                    "clearance_before_reserve_mm": m,
                    "margin_after_reserve_mm": m - self.design.reserve,
                }
                for (z, a), m in zip(self.layout, self.margins_mm)
            ],
            "source": self.source(),
            "projection": "Tube z maps to bench +X in mm. Recheck edits in the tube solver.",
            "not_enforced": [
                "wall", "port_a", "port_b", "pivot_z", "radial_tol", "axial_tol",
                "decenter", "min_web", "exclude", "spacing", "end_gap", "radius_step",
                "grid", "max_vanes",
            ],
        }


@dataclass(frozen=True)
class Bench:
    beams: tuple = ()
    plates: tuple = ()
    sources: tuple = ()
    receivers: tuple = ()
    baffles: tuple = ()
    tube_import: TubeImport | None = None

    def __post_init__(self):
        if self.tube_import is not None and not isinstance(self.tube_import, TubeImport):
            raise ValueError("Expected a validated tube import.")
        names = set()
        for key, cls in {**KINDS, "baffles": ProfileBaffle}.items():
            items = getattr(self, key)
            if not isinstance(items, (tuple, list)) or len(items) > 100:
                raise ValueError("Use lists of up to 100 objects per type.")
            object.__setattr__(self, key, tuple(items))
            for item in items:
                if type(item) != cls or item.name in names:
                    raise ValueError(
                        "Each component must have a unique name and the right type."
                    )
                names.add(item.name)

    def json(self):
        payload = {
            "schema": SCHEMA_PROFILES if self.baffles else SCHEMA,
            "beams": [asdict(x) for x in self.beams],
            "plates": [asdict(x) for x in self.plates],
            "sources": [asdict(x) for x in self.sources],
            "receivers": [asdict(x) for x in self.receivers],
        }
        if self.baffles:
            payload["baffles"] = [b.to_dict() for b in self.baffles]
        if self.tube_import is not None:
            # Persist the resolved inputs only. Recheck them on read, including in workers.
            payload["tube_import"] = self.tube_import.source()
        return json.dumps(payload, indent=2, allow_nan=False) + "\n"

    def save(self, path):
        with _atomic_text(path) as stream:
            stream.write(self.json())

    def change(self, key, i, obj):
        i = _integer(i, "index")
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
    schema = data.get("schema")
    if schema == SCHEMA:
        allowed = set(KINDS) | {"schema"}
    elif schema == SCHEMA_PROFILES:
        allowed = set(KINDS) | {"baffles", "schema"}
    else:
        raise ValueError(
            "Unknown format. Open a bench scene or a saved 0.2 tube layout."
        )
    if set(data) - allowed - {"tube_import"}:
        raise ValueError(
            "Unknown format. Open a bench scene or a saved 0.2 tube layout."
        )
    if any(not isinstance(data.get(k, []), list) for k in KINDS):
        raise ValueError("Each component collection must be a list.")
    if schema == SCHEMA_PROFILES and not isinstance(data.get("baffles", []), list):
        raise ValueError("Each component collection must be a list.")
    try:
        baffles = (
            tuple(ProfileBaffle.from_dict(obj) for obj in data.get("baffles", []))
            if schema == SCHEMA_PROFILES
            else ()
        )
        return Bench(
            **{
                k: tuple(cls(**obj) for obj in data.get(k, []))
                for k, cls in KINDS.items()
            },
            baffles=baffles,
            tube_import=TubeImport(data["tube_import"]) if "tube_import" in data else None,
        )
    except TypeError as e:
        raise ValueError(f"Invalid component. {e}") from e


def from_tube(data):
    """Import fixed 0.2 geometry. The legacy wall visibility model remains separate."""
    source = TubeImport(data)
    d = source.design
    f = math.tan(d.pointing_mrad * 0.001)
    beam = Beam(
        "Tube beam",
        (0, 0, 0),
        (d.length, 0, 0),
        d.waist,
        d.waist_z,
        d.wavelength_nm,
        d.clip_ppm,
        d.offset + abs(d.pivot_z) * f,
        d.pointing_mrad,
        d.reserve,
    )
    plates = tuple(
        Plate(
            f"Vane {i + 1}",
            (z, 0, 0),
            outline="ellipse",
            outer=(d.radius,) * 2,
            hole=(a, a),
            thickness=d.thickness,
        )
        for i, (z, a) in enumerate(source.layout)
    )
    return Bench((beam,), plates, tube_import=source)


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


_INTERSECT_PREC = 140


def _cardinal_trig(deg):
    """Exact (cos, sin) tuple in {-1, 0, 1} for multiples of 90°, else None."""
    if deg % 90.0 != 0.0:
        return None
    q = int(deg // 90.0) % 4
    return ((1, 0), (0, 1), (-1, 0), (0, -1))[q]


def _cardinal_axes(az, el, roll):
    ta, te, tr = _cardinal_trig(az), _cardinal_trig(el), _cardinal_trig(roll)
    if ta is None or te is None or tr is None:
        return None
    ca, sa = ta
    ce, se = te
    cr, sr = tr
    u0 = (-sa, ca, 0)
    v0 = (-ca * se, -sa * se, ce)
    n = (ca * ce, sa * ce, se)
    u = tuple(u0[i] * cr + v0[i] * sr for i in range(3))
    v = tuple(v0[i] * cr - u0[i] * sr for i in range(3))
    return np.array([[u[i], v[i], n[i]] for i in range(3)], dtype=float)


def _cardinal_normal(az, el):
    """Exact integer unit normal (nx, ny, nz) when az and el are multiples of 90°, else None."""
    ta, te = _cardinal_trig(az), _cardinal_trig(el)
    if ta is None or te is None:
        return None
    ca, sa = ta
    ce, se = te
    return (ca * ce, sa * ce, se)


@functools.lru_cache(maxsize=64)
def _decimal_pi(prec):
    from decimal import Decimal, localcontext

    with localcontext() as ctx:
        ctx.prec = prec + 20

        def atan_inv(n):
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


def _decimal_cos_sin(deg):
    """High-precision (cos, sin) for a binary64 degree angle using current Decimal context."""
    from decimal import Decimal, localcontext

    exact = _cardinal_trig(deg)
    if exact is not None:
        return Decimal(exact[0]), Decimal(exact[1])
    with localcontext() as ctx:
        ctx.prec = _INTERSECT_PREC + 20
        pi_d = _decimal_pi(_INTERSECT_PREC)
        # Reduce angle into [-45, 45] deg by quarter-turns before Taylor series.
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
def _exact_frame_decimal(az, el, roll):
    ca, sa = _decimal_cos_sin(az)
    ce, se = _decimal_cos_sin(el)
    cr, sr = _decimal_cos_sin(roll)
    u0 = (-sa, ca, +ca * 0)
    v0 = (-ca * se, -sa * se, ce)
    n = (ca * ce, sa * ce, se)
    u = tuple(u0[i] * cr + v0[i] * sr for i in range(3))
    v = tuple(v0[i] * cr - u0[i] * sr for i in range(3))
    return u, v, n


def _exact_slab_clip(x, dx, half, t_lo, t_hi):
    if dx == 0:
        if -half <= x <= half:
            return t_lo, t_hi
        return None
    if dx > 0:
        a = (-half - x) / dx
        b = (half - x) / dx
    else:
        a = (half - x) / dx
        b = (-half - x) / dx
    lo = t_lo if a < t_lo else a
    hi = t_hi if b > t_hi else b
    return (lo, hi) if lo <= hi else None


def _exact_first_hit_cardinal(plate, axes_int, a_w, b_w):
    """Exact rational (Fraction) segment-vs-plate test for 90°-multiple orientations."""
    from fractions import Fraction

    F = Fraction
    va = [F(float(a_w[i])) - F(float(plate.center[i])) for i in range(3)]
    vb = [F(float(b_w[i])) - F(float(a_w[i])) for i in range(3)]
    x = [sum(va[k] * int(axes_int[k, j]) for k in range(3)) for j in range(3)]
    d = [sum(vb[k] * int(axes_int[k, j]) for k in range(3)) for j in range(3)]
    half = F(float(plate.thickness)) / 2
    outer = (F(float(plate.outer[0])), F(float(plate.outer[1])))
    hole = (F(float(plate.hole[0])), F(float(plate.hole[1])))

    def ellipse_eval_unscaled(u, v, rx, ry):
        return ry * ry * u * u + rx * rx * v * v - rx * rx * ry * ry

    def box_inside_open(u, v, rx, ry):
        return -rx < u < rx and -ry < v < ry

    # Zero-length segment.
    if d[0] == 0 and d[1] == 0 and d[2] == 0:
        if not (-half <= x[2] <= half):
            return math.inf
        if plate.outline == "box":
            in_out = -outer[0] <= x[0] <= outer[0] and -outer[1] <= x[1] <= outer[1]
        else:
            in_out = ellipse_eval_unscaled(x[0], x[1], outer[0], outer[1]) <= 0
        if not in_out:
            return math.inf
        if plate.opening != "solid":
            if plate.opening == "box":
                in_hole = box_inside_open(x[0], x[1], hole[0], hole[1])
            else:
                in_hole = ellipse_eval_unscaled(x[0], x[1], hole[0], hole[1]) < 0
            if in_hole:
                return math.inf
        return 0.0

    # Clip to axial slab and box outline with exact rationals.
    iv = _exact_slab_clip(x[2], d[2], half, F(0), F(1))
    if iv is None:
        return math.inf
    t_lo, t_hi = iv
    if plate.outline == "box":
        iv = _exact_slab_clip(x[0], d[0], outer[0], t_lo, t_hi)
        if iv is None:
            return math.inf
        t_lo, t_hi = iv
        iv = _exact_slab_clip(x[1], d[1], outer[1], t_lo, t_hi)
        if iv is None:
            return math.inf
        t_lo, t_hi = iv
        outer_exact_rational = True
    else:
        rx, ry = outer
        qa = ry * ry * d[0] * d[0] + rx * rx * d[1] * d[1]
        qb = ry * ry * x[0] * d[0] + rx * rx * x[1] * d[1]
        qc = ellipse_eval_unscaled(x[0], x[1], rx, ry)
        if qa == 0:
            if qc > 0:
                return math.inf
            outer_exact_rational = True
        else:
            disc = qb * qb - qa * qc
            if disc < 0:
                return math.inf
            f_lo = qa * t_lo * t_lo + 2 * qb * t_lo + qc
            f_hi = qa * t_hi * t_hi + 2 * qb * t_hi + qc
            if f_lo <= 0 and f_hi <= 0:
                outer_exact_rational = True
            else:
                t_vert = -qb / qa
                if (t_vert <= t_lo and f_lo > 0) or (t_vert >= t_hi and f_hi > 0):
                    return math.inf
                outer_exact_rational = False

    if not outer_exact_rational:
        return None

    if plate.opening == "solid":
        return float(min(F(1), max(F(0), t_lo)))

    # Exact open-hole exclusion on [t_lo, t_hi].
    if plate.opening == "box":
        u_lo, v_lo = x[0] + t_lo * d[0], x[1] + t_lo * d[1]
        if not box_inside_open(u_lo, v_lo, hole[0], hole[1]):
            return float(min(F(1), max(F(0), t_lo)))
        u_hi, v_hi = x[0] + t_hi * d[0], x[1] + t_hi * d[1]
        if box_inside_open(u_hi, v_hi, hole[0], hole[1]):
            return math.inf
        exits = []
        for idx, half_h in ((0, hole[0]), (1, hole[1])):
            if d[idx] > 0:
                exits.append((half_h - x[idx]) / d[idx])
            elif d[idx] < 0:
                exits.append((-half_h - x[idx]) / d[idx])
        t_exit = min(exits)
        t_hit = min(t_hi, max(t_lo, t_exit))
        return float(min(F(1), max(F(0), t_hit)))

    # Elliptical open hole: test f(t_lo) and f(t_hi) with ZERO square roots.
    rx, ry = hole
    qa = ry * ry * d[0] * d[0] + rx * rx * d[1] * d[1]
    qb = ry * ry * x[0] * d[0] + rx * rx * x[1] * d[1]
    qc = ellipse_eval_unscaled(x[0], x[1], rx, ry)
    f_lo = qa * t_lo * t_lo + 2 * qb * t_lo + qc
    if f_lo >= 0:
        return float(min(F(1), max(F(0), t_lo)))
    f_hi = qa * t_hi * t_hi + 2 * qb * t_hi + qc
    if f_hi < 0:
        return math.inf
    return None


def _exact_first_hit_decimal(plate, a_w, b_w):
    """High-precision Decimal fallback for ambiguous rotated or elliptical-root rays."""
    from decimal import Decimal, localcontext
    from fractions import Fraction

    D = Decimal
    F = Fraction
    n_int = _cardinal_normal(plate.az, plate.el)

    def cross3(p, q):
        return (
            p[1] * q[2] - p[2] * q[1],
            p[2] * q[0] - p[0] * q[2],
            p[0] * q[1] - p[1] * q[0],
        )

    def dot3(p, q):
        return p[0] * q[0] + p[1] * q[1] + p[2] * q[2]

    def circle_frac_eval(va_f, vb_f, r_val, t_frac):
        ca_f = cross3(n_int, va_f)
        cb_f = cross3(n_int, vb_f)
        rf = F(float(r_val))
        pt = (
            ca_f[0] + t_frac * cb_f[0],
            ca_f[1] + t_frac * cb_f[1],
            ca_f[2] + t_frac * cb_f[2],
        )
        return dot3(pt, pt) - rf * rf

    with localcontext() as ctx:
        ctx.prec = _INTERSECT_PREC
        u_ax, v_ax, n_ax = _exact_frame_decimal(plate.az, plate.el, plate.roll)
        if n_int is not None:
            n_ax = (D(n_int[0]), D(n_int[1]), D(n_int[2]))
        axes = (u_ax, v_ax, n_ax)
        va = tuple(D.from_float(float(a_w[i])) - D.from_float(float(plate.center[i])) for i in range(3))
        vb = tuple(D.from_float(float(b_w[i])) - D.from_float(float(a_w[i])) for i in range(3))
        x = tuple(dot3(va, axes[j]) for j in range(3))
        d = tuple(dot3(vb, axes[j]) for j in range(3))
        half = D.from_float(float(plate.thickness)) / D(2)
        outer = (D.from_float(float(plate.outer[0])), D.from_float(float(plate.outer[1])))
        hole = (D.from_float(float(plate.hole[0])), D.from_float(float(plate.hole[1])))

        def ellipse_coeffs(rx, ry):
            if rx == ry:
                # Circular cross-sections depend only on n_ax, not roll, avoiding
                # cos(roll)^2 + sin(roll)^2 rounding bias on bore/outer walls.
                ca = cross3(n_ax, va)
                cb = cross3(n_ax, vb)
                n2 = dot3(n_ax, n_ax)
                qa = dot3(cb, cb)
                qb = dot3(ca, cb)
                qc = dot3(ca, ca) - rx * rx * n2
                return qa, qb, qc
            qa = ry * ry * d[0] * d[0] + rx * rx * d[1] * d[1]
            qb = ry * ry * x[0] * d[0] + rx * rx * x[1] * d[1]
            qc = ry * ry * x[0] * x[0] + rx * rx * x[1] * x[1] - rx * rx * ry * ry
            return qa, qb, qc

        def ellipse_interval(rx, ry):
            qa, qb, qc = ellipse_coeffs(rx, ry)
            if qa == 0:
                return (D(0), D(1)) if qc <= 0 else None
            if rx == ry:
                ca = cross3(n_ax, va)
                cb = cross3(n_ax, vb)
                cab = cross3(ca, cb)
                disc = qa * rx * rx * dot3(n_ax, n_ax) - dot3(cab, cab)
            else:
                disc = qb * qb - qa * qc
            if disc < 0:
                return None
            root = disc.sqrt()
            q = -qb - root if qb >= 0 else -qb + root
            if q == 0:
                return D(0), D(0)
            r1 = q / qa
            r2 = qc / q
            return (r1, r2) if r1 <= r2 else (r2, r1)

        def clip_shape(kind, size, t_lo, t_hi):
            if kind == "box":
                iv = _exact_slab_clip(x[0], d[0], size[0], t_lo, t_hi)
                if iv is None:
                    return None
                return _exact_slab_clip(x[1], d[1], size[1], iv[0], iv[1])
            iv = ellipse_interval(size[0], size[1])
            if iv is None:
                return None
            lo = t_lo if iv[0] < t_lo else iv[0]
            hi = t_hi if iv[1] > t_hi else iv[1]
            return (lo, hi) if lo <= hi else None

        if vb[0] == 0 and vb[1] == 0 and vb[2] == 0:
            if not (-half <= x[2] <= half):
                return math.inf
            if clip_shape(plate.outline, outer, D(0), D(1)) is None:
                return math.inf
            if plate.opening != "solid":
                if plate.opening == "box":
                    if -hole[0] < x[0] < hole[0] and -hole[1] < x[1] < hole[1]:
                        return math.inf
                else:
                    _, _, qc = ellipse_coeffs(hole[0], hole[1])
                    if qc < 0:
                        return math.inf
            return 0.0

        iv = _exact_slab_clip(x[2], d[2], half, D(0), D(1))
        if iv is None:
            return math.inf
        iv = clip_shape(plate.outline, outer, iv[0], iv[1])
        if iv is None:
            return math.inf
        t_lo, t_hi = iv
        if plate.opening == "solid":
            return float(min(D(1), max(D(0), t_lo)))

        if plate.opening == "box":
            u_lo, v_lo = x[0] + t_lo * d[0], x[1] + t_lo * d[1]
            if not (-hole[0] < u_lo < hole[0] and -hole[1] < v_lo < hole[1]):
                return float(min(D(1), max(D(0), t_lo)))
            u_hi, v_hi = x[0] + t_hi * d[0], x[1] + t_hi * d[1]
            if -hole[0] < u_hi < hole[0] and -hole[1] < v_hi < hole[1]:
                return math.inf
            iv_h = clip_shape("box", hole, t_lo, t_hi)
            if iv_h is None or iv_h[1] > t_hi:
                return math.inf
            return float(min(D(1), max(D(0), iv_h[1])))

        # For cardinal normals and circular holes, avoid Decimal rounding of repeating
        # slab fractions (e.g. 1/3, 2/3) when an endpoint is slab-limited.
        f_lo_sign = None
        f_hi_sign = None
        slab_f = None
        if n_int is not None and plate.hole[0] == plate.hole[1]:
            va_f = tuple(F(float(a_w[i])) - F(float(plate.center[i])) for i in range(3))
            vb_f = tuple(F(float(b_w[i])) - F(float(a_w[i])) for i in range(3))
            slab_f = _exact_slab_clip(
                dot3(va_f, n_int), dot3(vb_f, n_int), F(float(plate.thickness)) / 2, F(0), F(1)
            )
            if slab_f is None:
                return math.inf

            def strictly_in_outer(t_frac):
                if plate.outline == "ellipse" and plate.outer[0] == plate.outer[1]:
                    return circle_frac_eval(va_f, vb_f, plate.outer[0], t_frac) < 0
                t_d = D(t_frac.numerator) / D(t_frac.denominator)
                if plate.outline == "box":
                    tol = D("1e-80")
                    return (
                        abs(x[0] + t_d * d[0]) < outer[0] * (D(1) - tol)
                        and abs(x[1] + t_d * d[1]) < outer[1] * (D(1) - tol)
                    )
                qa_o, qb_o, qc_o = ellipse_coeffs(outer[0], outer[1])
                f_o = qa_o * t_d * t_d + D(2) * qb_o * t_d + qc_o
                scale_o = abs(qa_o * t_d * t_d) + abs(D(2) * qb_o * t_d) + abs(qc_o) + D(1)
                return f_o < -D("1e-80") * scale_o

            if strictly_in_outer(slab_f[0]):
                f_lo_sign = circle_frac_eval(va_f, vb_f, plate.hole[0], slab_f[0])
                if f_lo_sign >= 0:
                    return float(slab_f[0])
            if (
                f_lo_sign is not None
                and f_lo_sign < 0
                and strictly_in_outer(slab_f[1])
            ):
                f_hi_sign = circle_frac_eval(va_f, vb_f, plate.hole[0], slab_f[1])
                if f_hi_sign < 0:
                    return math.inf
                if f_hi_sign == 0:
                    return float(slab_f[1])

        qa, qb, qc = ellipse_coeffs(hole[0], hole[1])
        if f_lo_sign is None:
            f_lo = qa * t_lo * t_lo + D(2) * qb * t_lo + qc
            if f_lo >= 0:
                return float(min(D(1), max(D(0), t_lo)))
        if f_hi_sign is None:
            f_hi = qa * t_hi * t_hi + D(2) * qb * t_hi + qc
            if f_hi < 0:
                return math.inf
        iv_h = ellipse_interval(hole[0], hole[1])
        if iv_h is None:
            return float(min(D(1), max(D(0), t_lo)))
        t_hit = min(t_hi, max(t_lo, iv_h[1]))
        return float(min(D(1), max(D(0), t_hit)))


def _exact_first_hit(plate, cardinal, a_w, b_w):
    if cardinal is not None:
        res = _exact_first_hit_cardinal(plate, cardinal, a_w, b_w)
        if res is not None:
            return res
    return _exact_first_hit_decimal(plate, a_w, b_w)


def _close_finite(a, b, ea, eb):
    """True where both a and b are finite and |a - b| <= 4 * (ea + eb) (no inf-inf warnings)."""
    ok = np.isfinite(a) & np.isfinite(b)
    if not np.any(ok):
        return np.zeros(a.shape, dtype=bool)
    out = np.zeros(a.shape, dtype=bool)
    out[ok] = np.abs(a[ok] - b[ok]) <= 4.0 * (ea[ok] + eb[ok])
    return out


def _slab_with_err(x, dx, half, err_x, err_dx):
    """Vectorized slab clip returning (lo, hi, err_lo, err_hi, ambig)."""
    eps = np.finfo(float).eps
    parallel = np.abs(dx) <= np.maximum(1e-30, 16.0 * err_dx)
    denom = np.where(parallel, 1.0, dx)
    t1 = (-half - x) / denom
    t2 = (half - x) / denom
    lo = np.minimum(t1, t2)
    hi = np.maximum(t1, t2)
    abs_d = np.maximum(np.abs(dx), 1e-30)
    e1 = (err_x + np.abs(t1) * err_dx + 8.0 * eps * (half + np.abs(x))) / abs_d + 8.0 * eps * (1.0 + np.abs(t1))
    e2 = (err_x + np.abs(t2) * err_dx + 8.0 * eps * (half + np.abs(x))) / abs_d + 8.0 * eps * (1.0 + np.abs(t2))
    swap = t1 > t2
    err_lo = np.where(swap, e2, e1)
    err_hi = np.where(swap, e1, e2)
    par_pad = err_x + err_dx + 8.0 * eps * (half + np.abs(x) + np.abs(dx))
    x_end = x + dx
    seg_lo = np.minimum(x, x_end) - par_pad
    seg_hi = np.maximum(x, x_end) + par_pad
    par_in = (seg_lo > -half) & (seg_hi < half)
    par_out = (seg_lo > half) | (seg_hi < -half)
    ambig = parallel & ~(par_in | par_out)
    lo = np.where(parallel, np.where(par_in, -np.inf, np.inf), lo)
    hi = np.where(parallel, np.where(par_in, np.inf, -np.inf), hi)
    err_lo = np.where(parallel, 0.0, err_lo)
    err_hi = np.where(parallel, 0.0, err_hi)
    if half > 0.0:
        ambig = ambig | (~parallel & _close_finite(hi, lo, err_hi, err_lo))
    return lo, hi, err_lo, err_hi, ambig


def _extent_with_err(x, d, kind, size, err_x, err_d):
    """Vectorized footprint clip returning (lo, hi, err_lo, err_hi, ambig)."""
    eps = np.finfo(float).eps
    if kind == "box":
        a, b, ea, eb, amb0 = _slab_with_err(x[:, 0], d[:, 0], size[0], err_x[:, 0], err_d[:, 0])
        c, e, ec, ee, amb1 = _slab_with_err(x[:, 1], d[:, 1], size[1], err_x[:, 1], err_d[:, 1])
        lo = np.maximum(a, c)
        hi = np.minimum(b, e)
        err_lo = np.where(a >= c, ea, ec)
        err_hi = np.where(b <= e, eb, ee)
        ambig = amb0 | amb1 | _close_finite(a, c, ea, ec) | _close_finite(b, e, eb, ee)
        return lo, hi, err_lo, err_hi, ambig

    s0, s1 = float(size[0]), float(size[1])
    x0, x1 = x[:, 0] / s0, x[:, 1] / s1
    d0, d1 = d[:, 0] / s0, d[:, 1] / s1
    ex0 = err_x[:, 0] / s0 + 4.0 * eps * np.abs(x0)
    ex1 = err_x[:, 1] / s1 + 4.0 * eps * np.abs(x1)
    ed0 = err_d[:, 0] / s0 + 4.0 * eps * np.abs(d0)
    ed1 = err_d[:, 1] / s1 + 4.0 * eps * np.abs(d1)

    a = d0 * d0 + d1 * d1
    b = x0 * d0 + x1 * d1
    c = x0 * x0 + x1 * x1 - 1.0
    cross = x0 * d1 - x1 * d0
    disc = a - cross * cross

    cross_mag = np.abs(x0 * d1) + np.abs(x1 * d0)
    err_cross = (
        np.abs(x0) * ed1
        + ex0 * np.abs(d1)
        + np.abs(x1) * ed0
        + ex1 * np.abs(d0)
        + 16.0 * eps * cross_mag
    )
    err_a = 2.0 * (np.abs(d0) * ed0 + np.abs(d1) * ed1) + 16.0 * eps * a
    err_b = (
        np.abs(x0) * ed0
        + ex0 * np.abs(d0)
        + np.abs(x1) * ed1
        + ex1 * np.abs(d1)
        + 8.0 * eps * (np.abs(x0 * d0) + np.abs(x1 * d1))
    )
    err_disc = (
        err_a
        + 2.0 * np.abs(cross) * err_cross
        + err_cross * err_cross
        + 32.0 * eps * (a + cross * cross)
    )
    err_c = 2.0 * (np.abs(x0) * ex0 + np.abs(x1) * ex1) + 16.0 * eps * (1.0 + x0 * x0 + x1 * x1)

    parallel = a <= np.maximum(1e-28, 16.0 * err_a)
    denom = np.where(parallel, 1.0, a)
    root = np.sqrt(np.maximum(0.0, disc))
    # Citardauq stable quadratic roots avoid cancellation when |c| is small.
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
        (
            err_disc / np.maximum(2.0 * root, 1e-30)
            + np.abs(x0) * ed0
            + np.abs(x1) * ed1
            + ex0 * np.abs(d0)
            + ex1 * np.abs(d1)
        )
        / denom
        + 16.0 * eps * (1.0 + np.maximum(np.abs(lo), np.abs(hi))),
    )
    ambig = amb_disc | amb_par
    err_root_t = np.where(np.isfinite(err_root_t), err_root_t, np.inf)
    return lo, hi, err_root_t, err_root_t, ambig


def first_hit(plate, starts, ends):
    """Fraction in [0, 1] to first contact with material, inf for every clear segment.

    Material includes the finite outer boundary and bore rim; open hole interiors
    and segment-exterior points do not count. Both segment endpoints are included,
    starting inside material returns 0.0, and tangencies count as contact. Uses a
    fast vectorized binary64 path and resolves numerically ambiguous rays with
    exact Fraction / high-precision Decimal arithmetic.
    """
    if isinstance(plate, ProfileBaffle):
        return profile_first_hit(plate, starts, ends)
    a, b = np.broadcast_arrays(
        np.atleast_2d(starts).astype(float), np.atleast_2d(ends).astype(float)
    )
    if (
        a.ndim != 2
        or a.shape[1] != 3
        or not (np.isfinite(a).all() and np.isfinite(b).all())
    ):
        raise ValueError("Expected finite 3D segments.")
    n = len(a)
    if n == 0:
        return np.empty(0, dtype=float)

    eps = np.finfo(float).eps
    center = np.asarray(plate.center, dtype=float)
    cardinal = _cardinal_axes(plate.az, plate.el, plate.roll)
    axes = cardinal if cardinal is not None else plate.axes
    va = a - center
    delta_w = b - a
    x = va @ axes
    d = delta_w @ axes

    abs_axes = np.abs(axes)
    d_va = 2.0 * eps * (np.abs(a) + np.abs(center))
    d_dw = 2.0 * eps * (np.abs(a) + np.abs(b))
    if cardinal is not None:
        err_x = d_va @ abs_axes
        err_d = d_dw @ abs_axes
    else:
        err_x = d_va @ abs_axes + 16.0 * eps * np.sum(np.abs(va), axis=1, keepdims=True)
        err_d = d_dw @ abs_axes + 16.0 * eps * np.sum(np.abs(delta_w), axis=1, keepdims=True)

    def norm_and_err(tv, etv, kind, size):
        sz = np.asarray(size, dtype=float)
        uv = (x[:, :2] + tv[:, None] * d[:, :2]) / sz
        e_uv = (
            err_x[:, :2]
            + tv[:, None] * err_d[:, :2]
            + etv[:, None] * np.abs(d[:, :2])
            + 8.0 * eps * (np.abs(x[:, :2]) + tv[:, None] * np.abs(d[:, :2]))
        ) / sz
        if kind == "box":
            nrm = np.max(np.abs(uv), axis=1)
            enrm = np.max(e_uv, axis=1) + 8.0 * eps * nrm
        else:
            nrm = np.hypot(uv[:, 0], uv[:, 1])
            enrm = np.hypot(e_uv[:, 0], e_uv[:, 1]) + 8.0 * eps * nrm
        return nrm, enrm

    half_t = plate.thickness / 2.0
    zeros = np.zeros(n, dtype=float)
    ones = np.ones(n, dtype=float)
    t0, t1, et0, et1, amb_s = _slab_with_err(x[:, 2], d[:, 2], half_t, err_x[:, 2], err_d[:, 2])

    if half_t == 0.0:
        # Zero-thickness plates meet non-parallel rays at a single plane crossing t0;
        # avoid slab lo==hi degeneracy and unnecessary 2D quadratic root solves.
        in_seg = (t0 >= 0.0) & (t0 <= 1.0)
        ambig = amb_s | (np.sum(np.abs(delta_w), axis=1) == 0.0)
        ambig = ambig | (
            ~amb_s
            & (_close_finite(t0, zeros, et0, zeros) | _close_finite(t0, ones, et0, zeros))
        )
        active = (~amb_s) & in_seg
        t_c = np.where(active, t0, 0.0)
        et_c = np.where(active, et0, 0.0)
        n_out, en_out = norm_and_err(t_c, et_c, plate.outline, plate.outer)
        in_out = n_out < 1.0 - 4.0 * en_out
        miss_out = n_out > 1.0 + 4.0 * en_out
        amb_out = active & ~(in_out | miss_out)
        if plate.opening == "solid":
            hit = np.where(active & in_out, t_c, np.inf)
            ambig = ambig | amb_out
        else:
            n_h, en_h = norm_and_err(t_c, et_c, plate.opening, plate.hole)
            in_h = n_h < 1.0 - 4.0 * en_h
            out_h = n_h > 1.0 + 4.0 * en_h
            amb_h = active & in_out & ~(in_h | out_h)
            hit = np.where(active & in_out & out_h, t_c, np.inf)
            ambig = ambig | amb_out | amb_h
    else:
        u0, u1, eu0, eu1, amb_o = _extent_with_err(x, d, plate.outline, plate.outer, err_x, err_d)

        lo = np.maximum(0.0, np.maximum(t0, u0))
        hi = np.minimum(1.0, np.minimum(t1, u1))
        elo = np.where(t0 >= u0, et0, eu0)
        elo = np.where((lo == 0.0) & (t0 < 0.0) & (u0 < 0.0), 0.0, elo)
        ehi = np.where(t1 <= u1, et1, eu1)
        ehi = np.where((hi == 1.0) & (t1 > 1.0) & (u1 > 1.0), 0.0, ehi)

        ambig = amb_s | amb_o
        ambig = ambig | (np.sum(np.abs(delta_w), axis=1) == 0.0)
        ambig = ambig | _close_finite(hi, lo, ehi, elo)
        ambig = ambig | _close_finite(t0, u0, et0, eu0) | _close_finite(t1, u1, et1, eu1)
        ambig = ambig | _close_finite(t0, zeros, et0, zeros) | _close_finite(t0, ones, et0, zeros)
        ambig = ambig | _close_finite(t1, zeros, et1, zeros) | _close_finite(t1, ones, et1, zeros)
        ambig = ambig | _close_finite(u0, zeros, eu0, zeros) | _close_finite(u0, ones, eu0, zeros)
        ambig = ambig | _close_finite(u1, zeros, eu1, zeros) | _close_finite(u1, ones, eu1, zeros)

        hit = np.where(lo <= hi, lo, np.inf)
        if plate.opening != "solid":
            h0, h1, eh0, eh1, amb_h = _extent_with_err(x, d, plate.opening, plate.hole, err_x, err_d)
            lo_c = np.clip(lo, 0.0, 1.0)
            hi_c = np.clip(hi, 0.0, 1.0)

            n_lo, en_lo = norm_and_err(lo_c, elo, plate.opening, plate.hole)
            n_hi, en_hi = norm_and_err(hi_c, ehi, plate.opening, plate.hole)
            in_lo = n_lo < 1.0 - 4.0 * en_lo
            out_lo = n_lo > 1.0 + 4.0 * en_lo
            in_hi = n_hi < 1.0 - 4.0 * en_hi
            out_hi = n_hi > 1.0 + 4.0 * en_hi

            active = lo <= hi
            amb_hole = active & (amb_h | (~(in_lo | out_lo)) | (in_lo & ~(in_hi | out_hi)))
            amb_hole = amb_hole | (active & in_lo & out_hi & ((h1 < lo) | (h1 > hi)))
            ambig = ambig | amb_hole
            hit = np.where(active & in_lo, np.where(out_hi, np.clip(h1, lo, hi), np.inf), hit)

    amb_idx = np.flatnonzero(ambig)
    if amb_idx.size:
        for i in amb_idx:
            hit[i] = _exact_first_hit(plate, cardinal, a[i], b[i])
    return hit


@dataclass(frozen=True)
class ClearanceResult:
    """Diagnostics separating bounds, contact, physical margins and clipping.

    All distances are in mm relative to the sphere-swept beam model:
      - centred Gaussian contour:   k*w(s)
      - alignment-expanded envelope: k*w(s) + offset + s*tan(pointing)
      - reserved envelope:          k*w(s) + offset + s*tan(pointing) + reserve

    lower_bound_mm / upper_bound_mm refer to the reserved envelope. Any
    upper_bound_mm is a valid upper witness on the minimum (including its
    floating-point rounding bound), or None when unavailable. Optical clipping
    loss is intentionally not computed here.
    """

    lower_bound_mm: float
    upper_bound_mm: float | None
    alignment_lower_bound_mm: float
    alignment_upper_bound_mm: float | None
    gaussian_lower_bound_mm: float
    gaussian_upper_bound_mm: float | None
    axis_distance_mm: float | None
    s_mm: float | None
    gaussian_s_mm: float | None
    gap_mm: float | None
    roundoff_bound_mm: float
    subdivision_bound_mm: float
    status: str
    reserved_status: str
    alignment_status: str
    gaussian_status: str
    axis_contact: str
    axis_intersects: bool | None
    converged: bool
    ellipse_converged: bool
    stop_reason: str
    geometry_bound: str
    beam_bound: str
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


def _box_signed_distance(uv, size):
    """Exact signed Euclidean distance to an axis-aligned box (negative inside)."""
    q = np.abs(uv) - size
    outside = np.hypot(np.maximum(q[:, 0], 0.0), np.maximum(q[:, 1], 0.0))
    inside = np.minimum(np.maximum(q[:, 0], q[:, 1]), 0.0)
    return outside + inside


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
        go_right = val < 0.0 if sign_inc > 0 else val > 0.0
        loa = np.where(val == 0.0, xa, np.where(go_right, xa, loa))
        hia = np.where(val == 0.0, xa, np.where(go_right, hia, xa))

        bracket_tol = tol_scale * np.maximum(np.abs(loa), np.abs(hia))
        converged_now = (val == 0.0) | (hia - loa <= bracket_tol)
        deriv_mag = 2.0 * (A * A / d1 + B * B / d2)
        step = np.where(
            deriv_mag > 0.0,
            sign_inc * val / np.where(deriv_mag > 0.0, deriv_mag, 1.0),
            np.nan,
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
        d_lo = lo * np.hypot(p_hat / (lo + 1.0), q_hat / (lo + r2))
        d_hi = hi * np.hypot(p_hat / (hi + 1.0), q_hat / (hi + r2))
    elif mode == "near_in":
        dist = -x * np.hypot(p_hat / (1.0 - x), q_hat / (r2 - x))
        d_lo = -lo * np.hypot(p_hat / (1.0 - lo), q_hat / (r2 - lo))
        d_hi = -hi * np.hypot(p_hat / (1.0 - hi), q_hat / (r2 - hi))
    else:
        dist = -(r2 - x) * np.hypot(p_hat / (x + c), q_hat / x)
        d_lo = -(r2 - lo) * np.hypot(p_hat / (lo + c), q_hat / lo)
        d_hi = -(r2 - hi) * np.hypot(p_hat / (hi + c), q_hat / hi)
    # Conservative rounding + bracket spread estimate on dimensionless distance.
    err_hat = np.abs(d_hi - d_lo) + 64.0 * eps * (1.0 + np.hypot(p_hat, q_hat))
    return dist, done, err_hat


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
    max_iter = _integer(max_iter, "max_iter")
    rtol = _native(rtol)
    if max_iter < 0 or type(rtol) not in (int, float) or not 0 < rtol < math.inf:
        raise ValueError("Expected nonnegative integer max_iter and positive finite rtol.")

    n = len(pts)
    eps = np.finfo(float).eps
    if n == 0:
        out = np.empty(0, dtype=float)
        if return_info:
            return out, {
                "converged": True,
                "unconverged_count": 0,
                "converged_mask": np.empty(0, dtype=bool),
                "error_bound": np.empty(0, dtype=float),
            }
        return out

    e0, e1 = float(semi[0]), float(semi[1])
    if e0 == e1:
        rad = np.hypot(pts[:, 0], pts[:, 1])
        out = rad - e0
        if return_info:
            return out, {
                "converged": True,
                "unconverged_count": 0,
                "converged_mask": np.ones(n, dtype=bool),
                "error_bound": 8.0 * eps * (rad + e0),
            }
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
    err_bound = 16.0 * eps * (a + np.hypot(p, q))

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

        tol_scale = max(float(rtol), 64.0 * eps)
        outside_mask = norm > 1.0
        if np.any(outside_mask):
            sub = idx[outside_mask]
            dist, ok, eh = _solve_ellipse_root(
                pg[outside_mask], qg[outside_mask], r, c, "outside", max_iter, rtol
            )
            out[sub] = a * dist
            converged[sub] = ok
            # Residual tol_scale on g(t)=0 bounds boundary offset conservatively by a*tol_scale.
            err_bound[sub] = np.maximum(
                err_bound[sub], a * (eh + 8.0 * tol_scale * (1.0 + np.hypot(pg[outside_mask], qg[outside_mask])))
            )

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
                dist, ok, eh = _solve_ellipse_root(
                    pi_[near_in], qi_[near_in], r, c, "near_in", max_iter, rtol
                )
                out[sub] = a * dist
                converged[sub] = ok
                err_bound[sub] = np.maximum(
                    err_bound[sub], a * (eh + 8.0 * tol_scale * (1.0 + np.hypot(pi_[near_in], qi_[near_in])))
                )
            deep_in = ~near_in
            if np.any(deep_in):
                sub = sub_in[deep_in]
                dist, ok, eh = _solve_ellipse_root(
                    pi_[deep_in], qi_[deep_in], r, c, "deep_in", max_iter, rtol
                )
                out[sub] = a * dist
                converged[sub] = ok
                err_bound[sub] = np.maximum(
                    err_bound[sub], a * (eh + 8.0 * tol_scale * (1.0 + np.hypot(pi_[deep_in], qi_[deep_in])))
                )

    unconverged_count = int(np.count_nonzero(~converged))
    if unconverged_count:
        out[~converged] = _ellipse_lower_bound(pts[~converged], semi)
        err_bound[~converged] = np.inf

    if return_info:
        return out, {
            "converged": unconverged_count == 0,
            "unconverged_count": unconverged_count,
            "converged_mask": converged,
            "error_bound": err_bound,
        }
    return out


def _side(uv, kind, size):
    """Exact signed Euclidean distance to box/ellipse/circle (positive outside)."""
    if kind == "box":
        return _box_signed_distance(uv, size)
    return ellipse_signed_distance(uv, size)


def _side_with_info(uv, kind, size, *, max_iter=64):
    eps = np.finfo(float).eps
    if kind == "box":
        d = _box_signed_distance(uv, size)
        sz = np.asarray(size, dtype=float)
        err = 8.0 * eps * (np.abs(uv[:, 0]) + np.abs(uv[:, 1]) + sz[0] + sz[1])
        return d, np.ones(len(uv), dtype=bool), err
    dist, info = ellipse_signed_distance(uv, size, max_iter=max_iter, return_info=True)
    return dist, info["converged_mask"], info["error_bound"]


def _local_transform_errors(beam, plate):
    """Forward rounding-error bounds on local endpoints, direction and step length."""
    eps = np.finfo(float).eps
    a_w = vector(beam.start)
    b_w = vector(beam.end)
    c_w = vector(plate.center)
    axes = plate.axes
    exact_axes = plate.az == 0.0 and plate.el == 0.0 and plate.roll == 0.0
    axes_err = 0.0 if exact_axes else 12.0 * eps

    va = a_w - c_w
    vb = b_w - c_w
    dva = eps * (np.abs(a_w) + np.abs(c_w))
    dvb = eps * (np.abs(b_w) + np.abs(c_w))
    if exact_axes:
        d_start = dva @ np.abs(axes)
        d_end = dvb @ np.abs(axes)
    else:
        d_start = dva @ np.abs(axes) + (axes_err + 4.0 * eps) * (
            np.sum(np.abs(va)) * np.ones(3)
        )
        d_end = dvb @ np.abs(axes) + (axes_err + 4.0 * eps) * (
            np.sum(np.abs(vb)) * np.ones(3)
        )

    start = va @ axes
    end = vb @ axes
    delta_w = b_w - a_w
    length = float(np.linalg.norm(delta_w))
    d_delta_w = eps * (np.abs(a_w) + np.abs(b_w))
    d_length = float(np.linalg.norm(d_delta_w) + 4.0 * eps * length)
    direction = (delta_w @ axes) / length
    if exact_axes:
        d_num = d_delta_w @ np.abs(axes)
    else:
        d_num = d_delta_w @ np.abs(axes) + (axes_err + 4.0 * eps) * (
            np.sum(np.abs(delta_w)) * np.ones(3)
        )
    d_dir = d_num / length + np.abs(direction) * (d_length / length) + 4.0 * eps * np.abs(direction)
    return start, end, direction, length, d_start, d_end, d_dir, d_length


def _slab_range(z0, dz, half, err_z0, err_dz, err_half, *, inflate):
    """Clip t in [0, 1] to |z0 + t*dz| <= half (inflated or shrunk by rounding bounds)."""
    h = half + err_half if inflate else half - err_half
    if h < 0.0:
        return 1.0, 0.0
    # Account for endpoint error at t=0 and t=1: |err(t)| <= err_z0 + t*err_dz.
    if abs(dz) <= err_dz:
        # Potentially parallel to slab faces: check the entire reachable z interval.
        z_lo = min(z0, z0 + dz)
        z_hi = max(z0, z0 + dz)
        pad = err_z0 + err_dz
        if inflate:
            if z_lo <= h + pad and z_hi >= -h - pad:
                return 0.0, 1.0
            return 1.0, 0.0
        if z_lo >= -h + pad and z_hi <= h - pad:
            return 0.0, 1.0
        return 1.0, 0.0
    if inflate:
        # Conservative outer t range for |z0 + t*dz| <= h + err_z0 + err_dz.
        pad = h + err_z0 + err_dz
        ta = (-pad - z0) / dz
        tb = (pad - z0) / dz
        lo, hi = min(ta, tb), max(ta, tb)
        t0, t1 = max(0.0, lo), min(1.0, hi)
        return (t0, t1) if t0 <= t1 else (1.0, 0.0)
    # Conservative inner t range guaranteed inside |z0 + t*dz| <= h.
    pad = h - err_z0 - err_dz
    if pad < 0.0:
        return 1.0, 0.0
    ta = (-pad - z0) / dz
    tb = (pad - z0) / dz
    lo, hi = min(ta, tb), max(ta, tb)
    t0, t1 = max(0.0, lo), min(1.0, hi)
    return (t0, t1) if t0 <= t1 else (1.0, 0.0)


def _segment_plate_contact(beam, plate, *, ellipse_max_iter=64):
    """Independent finite-segment contact classifier: 'contact', 'separated', or 'unresolved'."""
    eps = np.finfo(float).eps
    start, end, _, _, d_start, d_end, _, _ = _local_transform_errors(beam, plate)
    d = end - start
    err_d = d_start + d_end + 4.0 * eps * (np.abs(start) + np.abs(end))
    half = plate.thickness / 2.0
    err_half = 2.0 * eps * half
    outer = np.asarray(plate.outer, dtype=float)
    hole = np.asarray(plate.hole, dtype=float)

    def uv_and_err(t_val):
        uv = start[:2] + t_val * d[:2]
        err_vec = d_start[:2] + t_val * err_d[:2] + 4.0 * eps * (np.abs(start[:2]) + abs(t_val) * np.abs(d[:2]))
        return uv[None, :], float(np.hypot(err_vec[0], err_vec[1]))

    def min_outer_info(t_lo, t_hi):
        if t_lo > t_hi:
            return math.inf, 0.0, True
        cand_t = [t_lo, t_hi]
        if plate.outline == "box":
            for ax in (0, 1):
                if abs(d[ax]) > 1e-30:
                    for val in (0.0, -outer[ax], outer[ax]):
                        tt = (val - start[ax]) / d[ax]
                        if t_lo <= tt <= t_hi:
                            cand_t.append(float(tt))
            dd = float(np.dot(d[:2], d[:2]))
            if dd > 1e-30:
                for su in (-1.0, 1.0):
                    for sv in (-1.0, 1.0):
                        corner = np.array([su * outer[0], sv * outer[1]])
                        tt = float(np.dot(corner - start[:2], d[:2]) / dd)
                        if t_lo <= tt <= t_hi:
                            cand_t.append(tt)
            best_val = math.inf
            best_err = 0.0
            for tt in cand_t:
                uv, err_uv = uv_and_err(tt)
                sd = float(_box_signed_distance(uv, outer)[0])
                box_err = 8.0 * eps * (abs(uv[0, 0]) + abs(uv[0, 1]) + outer[0] + outer[1])
                if sd < best_val:
                    best_val = sd
                    best_err = err_uv + box_err
            return best_val, best_err, True
        # Ellipse outline: minimize scaled norm in closed form for separation/contact.
        x0 = start[:2] / outer
        dn = d[:2] / outer
        dnn = float(np.dot(dn, dn))
        t_star = t_lo if dnn <= 1e-30 else float(np.clip(-np.dot(x0, dn) / dnn, t_lo, t_hi))
        uv, err_uv = uv_and_err(t_star)
        sd, ok_m, err_m = _side_with_info(uv, "ellipse", outer, max_iter=ellipse_max_iter)
        norm_star = float(np.hypot(uv[0, 0] / outer[0], uv[0, 1] / outer[1]))
        # Guaranteed lower bound outside ellipse for all t in [t_lo, t_hi].
        lb_out = min(float(outer[0]), float(outer[1])) * (norm_star - 1.0)
        return (lb_out if norm_star > 1.0 else float(sd[0])), err_uv + float(err_m[0]), bool(ok_m[0])

    # 1. Exact zero-thickness non-parallel crossing check.
    if half == 0.0 and abs(d[2]) > err_d[2]:
        t_plane = float(-start[2] / d[2])
        # Propagate endpoint z error into crossing fraction t_plane.
        err_t = float((d_start[2] + abs(t_plane) * err_d[2]) / abs(d[2]) + 4.0 * eps * abs(t_plane))
        if t_plane + err_t < 0.0 or t_plane - err_t > 1.0:
            return "separated"
        # Check strict crossing inside [0, 1] (or exact zero-error endpoint).
        t_clamped = float(np.clip(t_plane, 0.0, 1.0))
        uv, err_uv = uv_and_err(t_clamped)
        err_uv += err_t * float(np.hypot(d[0], d[1]))
        out_sd, ok_o, err_o = _side_with_info(uv, plate.outline, outer, max_iter=ellipse_max_iter)
        o_val = float(out_sd[0])
        o_err = err_uv + float(err_o[0])
        if ok_o[0] and o_val - o_err > 0.0:
            return "separated"
        if plate.opening != "solid":
            h_sd, ok_h, err_h = _side_with_info(uv, plate.opening, hole, max_iter=ellipse_max_iter)
            h_val = float(h_sd[0])
            h_err = err_uv + float(err_h[0])
            if ok_h[0] and h_val + h_err < 0.0:
                return "separated"
            in_t = (t_plane - err_t >= 0.0 and t_plane + err_t <= 1.0) or (
                err_t == 0.0 and 0.0 <= t_plane <= 1.0
            )
            if in_t and ok_o[0] and ok_h[0]:
                if (o_val + o_err < 0.0 or (o_val == 0.0 and o_err == 0.0)) and (
                    h_val - h_err > 0.0 or (h_val == 0.0 and h_err == 0.0)
                ):
                    return "contact"
            return "unresolved"
        in_t = (t_plane - err_t >= 0.0 and t_plane + err_t <= 1.0) or (
            err_t == 0.0 and 0.0 <= t_plane <= 1.0
        )
        if in_t and ok_o[0] and (o_val + o_err < 0.0 or (o_val == 0.0 and o_err == 0.0)):
            return "contact"
        return "unresolved"

    # 2. General slab-clipped check (finite thickness, or zero-thickness parallel).
    t0_out, t1_out = _slab_range(
        float(start[2]), float(d[2]), half, float(d_start[2]), float(err_d[2]), err_half, inflate=True
    )
    if t0_out > t1_out:
        return "separated"

    # Strictly separated outside outer footprint over the entire inflated slab segment.
    o_min_out, o_err_out, o_ok_out = min_outer_info(t0_out, t1_out)
    if o_ok_out and o_min_out - o_err_out > 0.0:
        return "separated"

    # Strictly inside convex hole at both endpoints of inflated slab segment -> separated.
    if plate.opening != "solid":
        u0, e0 = uv_and_err(t0_out)
        u1, e1 = uv_and_err(t1_out)
        h0, ok0, eh0 = _side_with_info(u0, plate.opening, hole, max_iter=ellipse_max_iter)
        h1, ok1, eh1 = _side_with_info(u1, plate.opening, hole, max_iter=ellipse_max_iter)
        if ok0[0] and ok1[0] and float(h0[0]) + e0 + float(eh0[0]) < 0.0 and float(h1[0]) + e1 + float(eh1[0]) < 0.0:
            return "separated"

    # Exact contact theorem on shrunk slab segment (guaranteed inside material slab).
    t0_in, t1_in = _slab_range(
        float(start[2]), float(d[2]), half, float(d_start[2]), float(err_d[2]), err_half, inflate=False
    )
    if t0_in <= t1_in:
        o_min_in, o_err_in, o_ok_in = min_outer_info(t0_in, t1_in)
        enters_outer = o_ok_in and (
            o_min_in + o_err_in < 0.0 or (o_min_in == 0.0 and o_err_in == 0.0)
        )
        if enters_outer:
            if plate.opening == "solid":
                return "contact"
            u0, e0 = uv_and_err(t0_in)
            u1, e1 = uv_and_err(t1_in)
            h0, ok0, eh0 = _side_with_info(u0, plate.opening, hole, max_iter=ellipse_max_iter)
            h1, ok1, eh1 = _side_with_info(u1, plate.opening, hole, max_iter=ellipse_max_iter)
            if ok0[0] and (float(h0[0]) - e0 - float(eh0[0]) > 0.0 or (float(h0[0]) == 0.0 and e0 == 0.0 and float(eh0[0]) == 0.0)):
                return "contact"
            if ok1[0] and (float(h1[0]) - e1 - float(eh1[0]) > 0.0 or (float(h1[0]) == 0.0 and e1 == 0.0 and float(eh1[0]) == 0.0)):
                return "contact"
    return "unresolved"


def _envelope_values_and_err(beam, s, *, include_alignment, include_reserve):
    """Evaluate selected beam envelope and a conservative float64 error bound."""
    eps = np.finfo(float).eps
    lam_mm = beam.wavelength_nm * 1e-6
    zr = math.pi * beam.waist * beam.waist / lam_mm
    k = math.sqrt(-math.log(beam.tail_ppm * 1e-6) / 2.0)
    # Propagate log cancellation if tail_ppm approaches 1e6.
    delta_k = eps * ((1.0 + 2.0 * k * k) / max(4.0 * k, 1e-12) + k)
    u = (s - beam.waist_s) / zr
    w = beam.waist * np.hypot(1.0, u)
    gw = k * w
    d_w = 8.0 * eps * w + beam.waist * eps * (np.abs(s) + abs(beam.waist_s)) / zr
    d_gw = delta_k * w + k * d_w + 4.0 * eps * gw
    env = gw
    err = d_gw
    if include_alignment:
        slope = math.tan(0.001 * beam.pointing_mrad)
        d_slope = 4.0 * eps * (1.0 + slope * slope) * (0.001 * beam.pointing_mrad) + 2.0 * eps * slope
        env = env + beam.offset + s * slope
        err = err + 4.0 * eps * (beam.offset + np.abs(s) * slope) + np.abs(s) * d_slope
    if include_reserve:
        env = env + beam.reserve
        err = err + 4.0 * eps * (env + beam.reserve)
    return env, err


def _margin_status(lower_bound, upper_bound, ellipse_ok):
    if not ellipse_ok:
        return "unresolved"
    if lower_bound >= 0.0:
        return "clear"
    if upper_bound is not None and upper_bound < 0.0:
        return "violated"
    return "unresolved"


def _component_distance_and_err(component, p, d_pos_vec, *, ellipse_max_iter):
    """Return (dist_mm, err_mm, exact_ok) in local component coordinates."""
    if isinstance(component, ProfileBaffle):
        res = profile_distance_local(component.profile, p, pos_err_vec=d_pos_vec)
        return res.distance_mm, res.error_bound_mm, np.ones(len(p), dtype=bool)
    eps = np.finfo(float).eps
    half_thick = component.thickness / 2.0
    d_pos_xy = np.hypot(d_pos_vec[:, 0], d_pos_vec[:, 1])
    d_pos_z = d_pos_vec[:, 2]
    outer_gap, ok_out, err_out = _side_with_info(
        p[:, :2], component.outline, component.outer, max_iter=ellipse_max_iter
    )
    ok_all = ok_out.copy()
    err_gap = err_out + d_pos_xy
    if component.opening != "solid":
        hole_side, ok_hole, err_hole = _side_with_info(
            p[:, :2], component.opening, component.hole, max_iter=ellipse_max_iter
        )
        ok_all = ok_all & ok_hole
        hole_gap = -hole_side
        use_hole = hole_gap > outer_gap
        gap = np.where(use_hole, hole_gap, outer_gap)
        err_gap = np.where(use_hole, err_hole + d_pos_xy, err_gap)
    else:
        gap = outer_gap
    dz = np.maximum(np.abs(p[:, 2]) - half_thick, 0.0)
    d_dz = d_pos_z + 4.0 * eps * (np.abs(p[:, 2]) + half_thick)
    dist = np.hypot(np.maximum(gap, 0.0), dz)
    d_dist = np.hypot(err_gap, d_dz) + 4.0 * eps * dist
    return dist, d_dist, ok_all


def _solve_margin_interval(
    beam,
    plate,
    start,
    direction,
    length,
    d_start,
    d_dir,
    *,
    include_alignment,
    include_reserve,
    precision,
    max_depth,
    max_points,
    ellipse_max_iter,
):
    """Branch-and-bound minimum margin with rigorous roundoff and budget enforcement."""
    eps = np.finfo(float).eps
    lam_mm = beam.wavelength_nm * 1e-6
    k = math.sqrt(-math.log(beam.tail_ppm * 1e-6) / 2.0)
    slope_bound = math.tan(0.001 * beam.pointing_mrad) if include_alignment else 0.0
    lip = (
        1.0
        + slope_bound
        + k * lam_mm / (math.pi * beam.waist)
    ) * (1.0 + 32.0 * eps)

    s = np.array([length / 2.0])
    half = length / 2.0
    best_upper = math.inf
    best_s = float(length / 2.0)
    best_dist = math.inf
    best_err = 0.0
    discarded_floor = math.inf
    ellipse_ok = True
    stop_reason = "max_depth"
    iterations = 0
    max_active_points = 1
    active_floor = -math.inf
    floor_err = 0.0
    subdiv_err = lip * half

    for iterations in range(1, max_depth + 1):
        max_active_points = max(max_active_points, len(s))
        p = start + s[:, None] * direction
        d_pos_vec = d_start + s[:, None] * d_dir + 4.0 * eps * (np.abs(start) + s[:, None] * np.abs(direction))
        dist, d_dist, ok_all = _component_distance_and_err(
            plate, p, d_pos_vec, ellipse_max_iter=ellipse_max_iter
        )
        ellipse_ok = ellipse_ok and bool(np.all(ok_all))
        # Unconverged ellipse fallback gives a finite lower bound, not an upper witness.
        env, d_env = _envelope_values_and_err(
            beam, s, include_alignment=include_alignment, include_reserve=include_reserve
        )
        margin = dist - env
        err = d_dist + d_env + 4.0 * eps * (dist + env)
        err_lo = np.where(ok_all, err, 0.0)

        # Only converged exact-geometry points yield valid upper witnesses.
        if np.any(ok_all):
            cand_uppers = np.where(ok_all, margin + err, np.inf)
            idx_u = int(np.argmin(cand_uppers))
            if float(cand_uppers[idx_u]) < best_upper:
                best_upper = float(cand_uppers[idx_u])
                best_s = float(s[idx_u])
                best_dist = float(dist[idx_u])
                best_err = float(err[idx_u])

        # Guard half-interval against s-coordinate rounding when computing Lipschitz floor.
        subdiv_vec = lip * (half + 4.0 * eps * (length + s))
        interval_floor = margin - subdiv_vec - err_lo
        idx_f = int(np.argmin(interval_floor))
        active_floor = float(interval_floor[idx_f])
        floor_err = float(err_lo[idx_f]) if ok_all[idx_f] else 0.0
        subdiv_err = float(subdiv_vec[idx_f])

        # Wait to check convergence against global lower bound across active & discarded sets.
        global_lower = min(discarded_floor, active_floor)
        if not ellipse_ok and best_upper == math.inf:
            # No exact witness exists anywhere; avoid spinning on unconverged fallback.
            stop_reason = "ellipse_unconverged"
            break
        if global_lower >= best_upper:
            stop_reason = "exact"
            break
        if best_upper < math.inf and (best_upper - global_lower) <= precision:
            stop_reason = "precision"
            break
        # Stop if further subdivision cannot reduce uncertainty below the floating-point floor.
        active_err_bound = max(floor_err, best_err)
        if (
            lip * half <= 2.0 * active_err_bound
            and active_err_bound > 0.0
            and (best_upper - global_lower) > precision
        ):
            stop_reason = "roundoff_limit"
            break

        keep_mask = interval_floor <= best_upper
        if np.any(~keep_mask):
            discarded_floor = min(discarded_floor, float(np.min(interval_floor[~keep_mask])))
        keep = s[keep_mask]
        if len(keep) == 0:
            stop_reason = "exact"
            break
        # Enforce max_points strictly BEFORE allocating the next level.
        if len(keep) * 2 > max_points:
            stop_reason = "max_points"
            break
        half /= 2.0
        s = np.concatenate((keep - half, keep + half))

    upper_bound = None if not math.isfinite(best_upper) else float(best_upper)
    lower_bound = float(min(discarded_floor, active_floor))
    if upper_bound is not None:
        lower_bound = min(lower_bound, upper_bound)
    if not ellipse_ok:
        stop_reason = "ellipse_unconverged"
    return {
        "lower": lower_bound,
        "upper": upper_bound,
        "s_mm": None if upper_bound is None else float(best_s),
        "dist_mm": (
            None
            if upper_bound is None or not math.isfinite(best_dist)
            else float(best_dist)
        ),
        "roundoff_mm": float(max(floor_err, best_err)),
        "subdivision_mm": float(subdiv_err),
        "ellipse_ok": ellipse_ok,
        "stop_reason": stop_reason,
        "iterations": iterations,
        "max_active_points": max_active_points,
    }


def clearance_report(
    beam,
    plate,
    precision=0.002,
    *,
    max_depth=45,
    max_points=32768,
    ellipse_max_iter=64,
):
    """Certified branch-and-bound clearance analysis with convergence diagnostics."""
    precision = _native(precision)
    if type(precision) not in (int, float) or not 0 < precision < math.inf:
        raise ValueError("Positive precision required.")
    max_depth = _integer(max_depth, "max_depth")
    max_points = _integer(max_points, "max_points")
    ellipse_max_iter = _integer(ellipse_max_iter, "ellipse_max_iter")
    if max_depth < 1 or max_points < 1 or ellipse_max_iter < 0:
        raise ValueError("Invalid max_depth, max_points or ellipse_max_iter.")

    eps = np.finfo(float).eps
    start, _, direction, length, d_start, _, d_dir, _ = _local_transform_errors(beam, plate)
    res = _solve_margin_interval(
        beam,
        plate,
        start,
        direction,
        length,
        d_start,
        d_dir,
        include_alignment=True,
        include_reserve=True,
        precision=precision,
        max_depth=max_depth,
        max_points=max_points,
        ellipse_max_iter=ellipse_max_iter,
    )
    # Alignment margin differs from reserved margin by the constant beam.reserve.
    res_err = 4.0 * eps * beam.reserve
    align_lo = float(res["lower"] + beam.reserve - res_err)
    align_hi = None if res["upper"] is None else float(res["upper"] + beam.reserve + res_err)

    # Compute centred Gaussian margin independently when pointing > 0 shifts the minimizer.
    if beam.pointing_mrad > 0.0:
        gauss = _solve_margin_interval(
            beam,
            plate,
            start,
            direction,
            length,
            d_start,
            d_dir,
            include_alignment=False,
            include_reserve=False,
            precision=precision,
            max_depth=max_depth,
            max_points=max_points,
            ellipse_max_iter=ellipse_max_iter,
        )
        gauss_lo = float(gauss["lower"])
        gauss_hi = gauss["upper"]
        gauss_s = gauss["s_mm"]
        gauss_ok = bool(gauss["ellipse_ok"])
        gauss_stop = gauss["stop_reason"]
    else:
        off_err = 4.0 * eps * beam.offset
        gauss_lo = float(align_lo + beam.offset - off_err)
        gauss_hi = None if align_hi is None else float(align_hi + beam.offset + off_err)
        gauss_s = res["s_mm"]
        gauss_ok = bool(res["ellipse_ok"])
        gauss_stop = res["stop_reason"]

    if isinstance(plate, ProfileBaffle):
        contact = segment_profile_contact(plate, beam.start, beam.end)
    else:
        contact = _segment_plate_contact(beam, plate, ellipse_max_iter=ellipse_max_iter)
    axis_intersects = True if contact == "contact" else (False if contact == "separated" else None)

    ellipse_ok = bool(res["ellipse_ok"] and gauss_ok)
    reserved_status = _margin_status(res["lower"], res["upper"], res["ellipse_ok"])
    alignment_status = _margin_status(align_lo, align_hi, res["ellipse_ok"])
    gaussian_status = _margin_status(gauss_lo, gauss_hi, gauss_ok)

    if contact == "contact":
        status = "axis_contact"
    elif gaussian_status == "violated":
        status = "gaussian_violation"
    elif alignment_status == "violated":
        status = "alignment_violation"
    elif reserved_status == "violated":
        status = "reserve_exceeded" if alignment_status == "clear" else "reserve_exceeded_alignment_unresolved"
    elif reserved_status == "clear" and contact == "separated":
        status = "clear"
    else:
        status = "unresolved"

    stop_reason = res["stop_reason"]
    if not ellipse_ok:
        stop_reason = "ellipse_unconverged"
    elif stop_reason in ("exact", "precision") and gauss_stop not in ("exact", "precision"):
        stop_reason = gauss_stop
    converged = stop_reason in ("exact", "precision") and ellipse_ok
    gap_mm = None if res["upper"] is None else float(max(0.0, res["upper"] - res["lower"]))
    if isinstance(plate, ProfileBaffle):
        geometry_bound = "exact_profile_distance"
    else:
        geometry_bound = "exact_plate_distance" if ellipse_ok else "conservative_ellipse_fallback"

    return ClearanceResult(
        lower_bound_mm=float(res["lower"]),
        upper_bound_mm=res["upper"],
        alignment_lower_bound_mm=align_lo,
        alignment_upper_bound_mm=align_hi,
        gaussian_lower_bound_mm=gauss_lo,
        gaussian_upper_bound_mm=gauss_hi,
        axis_distance_mm=res["dist_mm"],
        s_mm=res["s_mm"],
        gaussian_s_mm=gauss_s,
        gap_mm=gap_mm,
        roundoff_bound_mm=float(res["roundoff_mm"]),
        subdivision_bound_mm=float(res["subdivision_mm"]),
        status=status,
        reserved_status=reserved_status,
        alignment_status=alignment_status,
        gaussian_status=gaussian_status,
        axis_contact=contact,
        axis_intersects=axis_intersects,
        converged=converged,
        ellipse_converged=ellipse_ok,
        stop_reason=stop_reason,
        geometry_bound=geometry_bound,
        beam_bound="sphere_swept_envelope",
        iterations=int(res["iterations"]),
        max_active_points=int(res["max_active_points"]),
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


def _sampling(order, seed):
    order = _integer(order, "order")
    if not 5 <= order <= 18:
        raise ValueError("Use 5 to 18 as the base-2 sample exponent.")
    if seed is not None and not isinstance(seed, (np.random.Generator, np.random.RandomState)):
        seed = _integer(seed, "seed")
    return order, seed


def illuminate(src, rec, order=12, seed=17):
    """Importance sample uniform source and receiver areas, not emission angles."""
    order, seed = _sampling(order, seed)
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


_STATUS_PRIORITY = (
    "axis_contact",
    "gaussian_violation",
    "alignment_violation",
    "reserve_exceeded_alignment_unresolved",
    "reserve_exceeded",
    "unresolved",
    "clear",
)


def _aggregate_status(statuses):
    present = set(statuses)
    for key in _STATUS_PRIORITY:
        if key in present:
            return key
    return "clear"


def _aggregate_contact(contacts):
    present = set(contacts)
    for key in ("contact", "unresolved", "separated"):
        if key in present:
            return key
    return "separated"


def _aggregate_margin_status(statuses):
    present = set(statuses)
    for key in ("violated", "unresolved", "clear"):
        if key in present:
            return key
    return "clear"


def _clearance_summary(scene, nominal):
    """Keep the original tube verdict separate from current geometric bounds."""
    if scene.tube_import is None:
        return {"clearance_status": nominal}
    source = scene.tube_import.status
    overall = nominal
    if nominal in ("clear", None):
        if source == "failed_reserve":
            overall = "tube_reserve_failed"
        elif source == "inconclusive":
            overall = "unresolved"
    return {
        "clearance_status": overall,
        "nominal_clearance_status": nominal,
        "tube_reserve_status": source,
    }


def analyse(scene, order=12, seed=17, draw=0):
    """Pairwise, one-sided transfer and conservative clearance after reserve."""
    order, seed = _sampling(order, seed)
    draw = _integer(draw, "draw")
    plates = active(scene.plates) + active(scene.baffles)
    checks = []
    for b, p in product(active(scene.beams), plates):
        cr = clearance_report(b, p)
        checks.append(
            {
                "beam": b.name,
                "plate": p.name,
                "margin_mm": cr.lower_bound_mm,
                "upper_bound_mm": cr.upper_bound_mm,
                "alignment_lower_bound_mm": cr.alignment_lower_bound_mm,
                "alignment_upper_bound_mm": cr.alignment_upper_bound_mm,
                "gaussian_lower_bound_mm": cr.gaussian_lower_bound_mm,
                "gaussian_upper_bound_mm": cr.gaussian_upper_bound_mm,
                "gap_mm": cr.gap_mm,
                "roundoff_bound_mm": cr.roundoff_bound_mm,
                "subdivision_bound_mm": cr.subdivision_bound_mm,
                "status": cr.status,
                "reserved_status": cr.reserved_status,
                "alignment_status": cr.alignment_status,
                "gaussian_status": cr.gaussian_status,
                "axis_contact": cr.axis_contact,
                "axis_intersects": cr.axis_intersects,
                "converged": cr.converged,
                "ellipse_converged": cr.ellipse_converged,
                "stop_reason": cr.stop_reason,
                "geometry_bound": cr.geometry_bound,
                "beam_bound": cr.beam_bound,
                "iterations": cr.iterations,
                "max_active_points": cr.max_active_points,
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
    nominal = _aggregate_status(c["status"] for c in checks) if checks else None
    result = {
        "checks": checks,
        "pairs": pairs,
        "samples_per_pair": 2**order,
        "seed": seed,
        "min_margin_mm": min((c["margin_mm"] for c in checks), default=None),
        **_clearance_summary(scene, nominal),
    }
    if scene.tube_import is not None:
        result["tube_import"] = scene.tube_import.report()
    return result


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
    index = _integer(index, "index")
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
    order, seed = _sampling(order, seed)
    if len(active(scene.sources)) * 2**order > 1048576:
        raise ValueError(
            "Lower the sample count or split the source group for this sweep."
        )
    if axis not in ("az", "el", "roll"):
        raise ValueError("Sweep az, el or roll.")
    plate = scene.plates[index]
    angles, scales = numbers(angles), numbers(scales)
    shapes = variants(plate, compare)
    if not 1 <= len(angles) * len(scales) * len(shapes) <= 500 or min(scales) <= 0:
        raise ValueError("Use 1–500 combinations and positive scales.")
    if plate.opening == "solid" and scales != (1.0,):
        raise ValueError("Use a single scale of 1 for a solid.")
    fixed = replace(scene, plates=scene.plates[:index] + scene.plates[index + 1 :])
    fixed_obstacles = active(fixed.plates) + active(fixed.baffles)
    beams = active(scene.beams)
    fixed_reports = [clearance_report(b, p) for b, p in product(beams, fixed_obstacles)]
    fixed_margin = min((r.lower_bound_mm for r in fixed_reports), default=math.inf)
    # Reuse identical samples and all other shadows for every candidate.
    samples = []
    for src in active(scene.sources):
        a, b, w = illuminate(src, active(scene.receivers)[0], order, seed)
        for p in fixed_obstacles:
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
        summary = _clearance_summary(scene, _aggregate_status(r.status for r in reports))
        gap_values = [r.gap_mm for r in reports]
        rows.append(
            {
                **candidate,
                "margin_mm": margin,
                "clear": summary["clearance_status"] == "clear",
                **summary,
                "reserved_status": _aggregate_margin_status(r.reserved_status for r in reports),
                "alignment_status": _aggregate_margin_status(r.alignment_status for r in reports),
                "gaussian_status": _aggregate_margin_status(r.gaussian_status for r in reports),
                "axis_contact": _aggregate_contact(r.axis_contact for r in reports),
                "clearance_converged": all(r.converged for r in reports),
                "clearance_gap_mm": None if any(g is None for g in gap_values) else max(gap_values),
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
    with _atomic_text(path, newline="") as f:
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
            scene.save(args.save)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, TypeError, OSError, OverflowError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
