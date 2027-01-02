"""Parametric illustrations attached to immutable optical_trace inputs."""

import numpy as np

from baffle_profile import ProfileBaffle
from optical_trace import Absorber, Detector, Laser, Mirror

from .drawing import WORLD, X, Y, Z, heat


def pose(obj):
    if isinstance(obj, Absorber):
        return np.array(obj.plate.center, dtype=float), obj.plate.axes
    f = obj.frame
    return np.array(f.center_mm), np.column_stack((f.u, f.v, f.normal))


def radius(obj):
    if isinstance(obj, Absorber):
        if isinstance(obj.plate, ProfileBaffle):
            return obj.plate.profile.outer_radius
        return max(obj.plate.outer)
    if isinstance(obj, Laser):
        return 3.2 * obj.radius_mm(0)
    return obj.radius_mm


def axial_limits(obj):
    p = obj.plate
    if isinstance(p, ProfileBaffle):
        return p.profile.z_min, p.profile.z_max
    return -p.thickness / 2, p.thickness / 2


def body_pose(obj):
    """Drawing anchor for labels and mounts. Measurements use pose() instead."""
    center, axes = pose(obj)
    if isinstance(obj, Absorber):
        center += 0.5 * sum(axial_limits(obj)) * axes[:, 2]
    return center, axes


def description(obj):
    if isinstance(obj, Laser):
        return "Laser (TEM₀₀)", [
            f"λ = {obj.wavelength_nm:g} nm",
            f"P = {obj.power_w:g} W",
            f"w₀ = {obj.waist_mm:g} mm",
        ]
    if isinstance(obj, Mirror):
        return "Mirror (finite)", [
            f"R = {obj.radius_mm:g} mm",
            f"Spec. = {obj.front.specular:g}",
            f"Diff. = {obj.front.diffuse:g}",
        ]
    if isinstance(obj, Detector):
        return "Detector", [f"R = {obj.radius_mm:g} mm", f"N = {obj.pixels} × {obj.pixels}"]
    p = obj.plate
    if isinstance(p, ProfileBaffle):
        profile = p.profile
        start, end = profile.stations[0][1], profile.stations[-1][1]
        return "Profile baffle", [
            f"Outer R {profile.outer_radius:g} mm",
            f"R {start:g} → {end:g} mm",
            f"Min R {profile.min_bore_radius:g} · t {profile.thickness:g} mm",
        ]

    def size(shape, pair):
        return " × ".join(
            f"{r:g}" for r in (pair[:1] if shape == "ellipse" and pair[0] == pair[1] else pair)
        )

    rows = [f"Outer = {size(p.outline, p.outer)} mm"]
    if p.opening != "solid":
        rows.append(f"Hole = {size(p.opening, p.hole)} mm")
    return "Absorbing stop", rows + [f"t = {p.thickness:g} mm"]


def foot(obj, floor):
    c, axes = body_pose(obj)
    r = radius(obj)
    if isinstance(obj, Laser):
        c = c - 2.45 * r * axes[:, 2]
    if isinstance(obj, Detector):
        c -= sum(a * np.sign(a[2]) * 1.18 * r for a in axes.T[:2])
    elif isinstance(obj, Absorber):
        u, v, n = axes.T
        profile = isinstance(obj.plate, ProfileBaffle)
        dims = np.array([r, r] if profile else obj.plate.outer)
        direction = dims * np.array([u[2], v[2]])
        if not profile and obj.plate.outline == "box":
            direction = np.sign(direction)
        elif np.linalg.norm(direction) > 1e-12 * r:
            direction /= np.linalg.norm(direction)
        else:
            direction = np.array([1.0, 0.0])
        lo, hi = axial_limits(obj)
        c -= n * np.sign(n[2]) * (hi - lo) / 2
        c -= axes[:, :2] @ (dims * direction)
    else:
        n = axes[:, 2]
        down = Z - n * n[2]
        if np.linalg.norm(down) > 1e-8:
            c -= r * down / np.linalg.norm(down)
    base = np.array([c[0], c[1], floor])
    size = r * (1.3 if isinstance(obj, Laser) else 0.62)
    return c, base, size


def mount(d, obj, floor, fine):
    anchor, base, r = foot(obj, floor)
    height = anchor[2] - floor
    if height < r * 0.6:
        return
    d.box(base + Z * r * 0.16, (r, 0.82 * r, 0.16 * r))
    if fine and r * d.scale > 15:
        for i in (-1, 1):
            for j in (-1, 1):
                hole = base + r * (0.74 * i * X + 0.57 * j * Y + Z * 0.321)
                d.plane(hole, WORLD, (r * 0.108,) * 2, tone=148)
                d.plane(hole + Z * 0.001 * r, WORLD, (r * 0.068,) * 2, tone=49)
    stem = min(0.55 * height, 1.33 * r)
    d.drum(base + (stem + 0.31 * r) / 2 * Z, 0.49 * r, max(0.01, stem - 0.31 * r))
    d.drum(base + Z * stem, 0.50 * r, 0.095 * r, tone=158)
    d.drum(base + Z * (height + stem) / 2, 0.30 * r, height - stem, tone=194)
    d.drum(base + Z * (height - 0.13 * r), 0.36 * r, 0.10 * r, tone=155)
    d.box(base + Z * height, (0.66 * r, 0.43 * r, 0.10 * r))
    if fine:
        screw = base + Z * (stem * 0.75) + X * r * 0.46
        d.drum(screw, r * 0.145, 0.22 * r, np.column_stack((Y, Z, X)), 159)
        d.plane(screw + 0.11 * r * X, np.column_stack((Y, Z, X)), (r * 0.072,) * 2, tone=61)


def illustrate(d, obj, housing, detector=None, *, fine=True):
    c, axes = pose(obj)
    n = axes[:, 2]
    r = radius(obj)
    front = n @ d.camera.basis[:, 2] >= 0
    if isinstance(obj, Laser):
        if housing:
            d.drum(c - 2.43 * r * n, r, 4.84 * r, axes, 215)
            if fine:
                for k in (0.15, 4.68):
                    d.drum(c - k * r * n, 1.015 * r, 0.15 * r, axes, 178)
                d.drum(c - 0.045 * r * n, 0.61 * r, 0.09 * r, axes, 119)
        d.plane(c, axes, (obj.radius_mm(0),) * 2, tone=37)
    elif isinstance(obj, Mirror):
        if housing:
            d.drum(c - n * 0.113 * r, 1.018 * r, 0.224 * r, axes, 213)
            if fine:
                d.drum(c - n * 0.19 * r, 1.021 * r, 0.024 * r, axes, 158)
        d.plane(c, axes, (r, r), tone=199 if front else 145, polish=front and fine)
    elif isinstance(obj, Absorber):
        p = obj.plate
        if isinstance(p, ProfileBaffle):
            d.profile(c, axes, p.profile)
        else:
            d.solid(c, axes, p.outer, p.thickness / 2, 94, p.outline, p.opening, p.hole, 60)
    else:
        if housing:
            d.box(c - 0.117 * r * n, (1.19 * r, 1.19 * r, 0.115 * r), axes)
            if fine:
                d.box(c - 0.045 * r * n, (1.20 * r, 1.20 * r, 0.04 * r), axes, 181)
                d.plane(c - 0.001 * r * n, axes, (1.085 * r,) * 2, "box", tone=70)
        sensor = None
        if front and detector:
            values = np.asarray(detector["pixel_w"])
            sensor = heat(values, values.max())
        d.plane(c, axes, (r, r), tone=105 if front else 162, sensor=sensor)
