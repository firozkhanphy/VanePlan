"""Immutable inputs to VanePlan's radiometric trace. Lengths in mm unless labelled."""

from __future__ import annotations

from dataclasses import dataclass, replace
from math import hypot, isfinite, pi

import numpy as np

from baffle_profile import AxisymmetricProfile, ProfileBaffle, intersect_profile
from bench import Plate, first_hit

from .illumination import AbsorberHitMeta, classify_plate_hits

MODEL = "vaneplan.optical-trace/1"
Vec = tuple[float, float, float]


def _number(value, low=0, high=1e8):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float, np.integer, np.floating))
        or not isfinite(value)
        or not low <= value <= high
    ):
        raise ValueError(f"Expected a finite value between {low} and {high}")
    return float(value)


def _vector(x):
    if len(x) != 3:
        raise ValueError("Expected three coordinates")
    return tuple(_number(a, -1e8) for a in x)


def _unit(x):
    v = _vector(x)
    length = hypot(*v)
    if not length:
        raise ValueError("Zero direction")
    if abs(length - 1) <= 2 * np.finfo(float).eps:
        return v  # Re-reading a normalized vector must preserve its binary64 values.
    return tuple(a / length for a in v)


@dataclass(frozen=True)
class Frame:
    center_mm: Vec
    normal: Vec
    u: Vec

    def __post_init__(self):
        n, u = _unit(self.normal), _unit(self.u)
        if abs(np.dot(n, u)) > 1e-12:
            raise ValueError("U must be perpendicular to the normal")
        object.__setattr__(self, "center_mm", _vector(self.center_mm))
        object.__setattr__(self, "normal", n)
        if abs(np.dot(n, u)) > 4 * np.finfo(float).eps:
            u = _unit(np.cross(np.cross(n, u), n))
        object.__setattr__(self, "u", u)

    @property
    def v(self):
        return np.cross(self.normal, self.u)


@dataclass(frozen=True)
class Laser:
    id: str
    frame: Frame
    power_w: float = 1.0
    wavelength_nm: float = 1064.0
    waist_mm: float = 2.0
    waist_position_mm: float = 0.0  # signed distance downstream from launch
    linear_reference_deg: float = 90.0  # U towards V, metadata only

    def __post_init__(self):
        object.__setattr__(self, "power_w", _number(self.power_w))
        object.__setattr__(self, "wavelength_nm", _number(self.wavelength_nm, 1e-6))
        object.__setattr__(self, "waist_mm", _number(self.waist_mm, 1e-6))
        object.__setattr__(self, "waist_position_mm", _number(self.waist_position_mm, -1e8))
        object.__setattr__(
            self, "linear_reference_deg", _number(self.linear_reference_deg, -360, 360)
        )
        if self.divergence > 0.01:
            raise ValueError("Outside paraxial model (1/e² divergence exceeds 10 mrad)")

    @property
    def divergence(self):
        return self.wavelength_nm * 1e-6 / (pi * self.waist_mm)

    def radius_mm(self, station_mm):
        return hypot(self.waist_mm, (station_mm - self.waist_position_mm) * self.divergence)


@dataclass(frozen=True)
class Face:
    specular: float = 0.0
    diffuse: float = 0.0

    def __post_init__(self):
        object.__setattr__(self, "specular", _number(self.specular, 0, 1))
        object.__setattr__(self, "diffuse", _number(self.diffuse, 0, 1))
        if self.specular + self.diffuse > 1:
            raise ValueError("Specular and diffuse fractions must sum to at most one")

    @property
    def absorbed(self):
        return 1.0 - (self.specular + self.diffuse)


@dataclass(frozen=True)
class Mirror:
    id: str
    frame: Frame
    radius_mm: float
    front: Face = Face(1.0)
    back: Face = Face()

    def __post_init__(self):
        object.__setattr__(self, "radius_mm", _number(self.radius_mm, 1e-5))
        if not isinstance(self.front, Face) or not isinstance(self.back, Face):
            raise ValueError("Expected a material on each face")


@dataclass(frozen=True)
class Detector:
    """Terminating circular sensor. Its rear face is a black absorber."""

    id: str
    frame: Frame
    radius_mm: float
    pixels: int = 16  # per side of the bounding square

    def __post_init__(self):
        object.__setattr__(self, "radius_mm", _number(self.radius_mm, 1e-5))
        if type(self.pixels) is not int or not 1 <= self.pixels <= 256:
            raise ValueError("Use 1 to 256 pixels per side")


@dataclass(frozen=True)
class Absorber:
    """Explicit adapter. Preserve the finite closed-segment semantics of bench.first_hit."""

    id: str
    plate: Plate | ProfileBaffle

    def __post_init__(self):
        p = self.plate
        if type(p) is Plate:
            if not p.enabled:
                raise ValueError("Supply an enabled bench.Plate or baffle_profile.ProfileBaffle")
            # A legacy scene may contain mutable lists.
            object.__setattr__(
                self,
                "plate",
                replace(p, center=tuple(p.center), outer=tuple(p.outer), hole=tuple(p.hole)),
            )
        elif type(p) is ProfileBaffle:
            if not p.enabled:
                raise ValueError("Supply an enabled bench.Plate or baffle_profile.ProfileBaffle")
            object.__setattr__(
                self,
                "plate",
                replace(
                    p,
                    center=tuple(p.center),
                    profile=AxisymmetricProfile(p.profile.outer_radius, p.profile.stations),
                ),
            )
        else:
            raise ValueError("Supply an enabled bench.Plate or baffle_profile.ProfileBaffle")

    def _reach_mm(self, origins):
        p = self.plate
        # A segment extending past the bounding sphere covers every possible contact,
        # including profiles whose axial stations are not centered at z = 0.
        if type(p) is ProfileBaffle:
            prof = p.profile
            bound_r = hypot(prof.outer_radius, max(abs(prof.z_min), abs(prof.z_max)))
        else:
            bound_r = hypot(*p.outer, p.thickness / 2)
        return np.linalg.norm(origins - p.center, axis=1) + 2 * bound_r

    def distance_mm(self, origins, directions):
        reach = self._reach_mm(origins)
        return first_hit(self.plate, origins, origins + reach[:, None] * directions) * reach

    def surface_hit(self, origins, directions):
        """Return (distances_mm, hit_meta | None) using one intersect_profile call for profiles."""
        reach = self._reach_mm(origins)
        p = self.plate
        ends = origins + reach[:, None] * directions
        if type(p) is ProfileBaffle:
            res = intersect_profile(p, origins, ends)
            meta = AbsorberHitMeta(
                region_id=res.region_id,
                segment_index=res.segment_index,
                normal_kind=res.normal_kind,
                normal_local=res.normal_local,
                normal_world=res.normal_world,
            )
            return res.t * reach, meta
        # Defer Plate classification until winning hits are selected.
        return first_hit(p, origins, ends) * reach, None

    def classify_hits(self, origins, directions, distances_mm):
        """Classify winning hits on a Plate absorber without changing hit distances."""
        reach = self._reach_mm(origins)
        return classify_plate_hits(self.plate, origins, directions, distances_mm, reach)


@dataclass(frozen=True)
class Scene:
    laser: Laser
    surfaces: tuple[Mirror | Detector | Absorber, ...]

    def __post_init__(self):
        surfaces = tuple(self.surfaces)
        if not isinstance(self.laser, Laser) or not all(
            isinstance(s, (Mirror, Detector, Absorber)) for s in surfaces
        ):
            raise ValueError("Expected one Laser and supported trace surfaces")
        ids = set()
        for obj in (self.laser, *surfaces):
            if not isinstance(obj.id, str) or not obj.id.strip() or obj.id in ids:
                raise ValueError("Use unique, nonempty component IDs")
            if not isinstance(obj, Absorber) and not isinstance(obj.frame, Frame):
                raise ValueError("Expected a Frame")
            ids.add(obj.id)
        object.__setattr__(self, "surfaces", tuple(sorted(surfaces, key=lambda s: s.id)))


@dataclass(frozen=True)
class Settings:
    order: int = 15
    replicates: int = 8
    seed: int = 17
    max_specular: int = 4
    launch: str = "gaussian"
    examples_per_family: int = 1

    def __post_init__(self):
        for name, low, high in (
            ("order", 1, 18),
            ("replicates", 1, 64),
            ("seed", 0, 2**32 - 1),
            ("max_specular", 0, 16),
            ("examples_per_family", 0, 8),
        ):
            if type(getattr(self, name)) is not int or not low <= getattr(self, name) <= high:
                raise ValueError(f"{name} must be an integer in [{low}, {high}]")
        if self.launch not in ("gaussian", "chief"):
            raise ValueError("Launch must be gaussian or chief")
