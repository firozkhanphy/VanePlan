"""Vectorized physical ray splitting. Every leaf deposits its entire weight once."""

from dataclasses import dataclass

import numpy as np
from scipy.special import ndtri
from scipy.stats import qmc

from .model import Absorber, Detector


@dataclass
class Event:
    component: str | None
    face: str | None
    kind: str
    samples: np.ndarray  # sorted original launch indices, even after compaction
    points: np.ndarray | None
    outgoing: np.ndarray | None
    weight: float  # W per branch in ONE replicate, after this interaction

    @property
    def key(self):
        return self.component, self.face, self.kind


def launch(laser, settings, seed):
    # Cell midpoints avoid inverse-normal infinities at a digital endpoint.
    sobol = qmc.Sobol(6, scramble=True, bits=30, seed=seed)
    x = sobol.random_base2(settings.order) + 2.0**-31
    f = laser.frame
    origins = np.tile(f.center_mm, (len(x), 1))
    directions = np.tile(f.normal, (len(x), 1))
    if settings.launch == "gaussian":
        uv = np.array([f.u, f.v])
        waist = (laser.waist_mm / 2) * ndtri(x[:, :2])
        slope = (laser.divergence / 2) * ndtri(x[:, 2:4])
        origins += (waist - laser.waist_position_mm * slope) @ uv
        directions += slope @ uv
        directions /= np.linalg.norm(directions, axis=1)[:, None]
    event = Event(
        laser.id, None, "launch", np.arange(len(x)), origins, directions, laser.power_w / len(x)
    )
    return event, x[:, 4:]


def _disk(surface, origins, directions):
    f = surface.frame
    offset = np.asarray(f.center_mm) - origins
    denom = directions @ f.normal
    t = np.full(len(origins), np.inf)
    # Edge-on rays do not interact with a zero-thickness optical face.
    np.divide(offset @ f.normal, denom, out=t, where=denom != 0)
    forward = (t >= 0) & np.isfinite(t)
    miss = np.ones(len(t), dtype=bool)
    delta = t[forward, None] * directions[forward] - offset[forward]
    miss[forward] = np.linalg.norm(delta, axis=1) > surface.radius_mm
    t[miss] = np.inf
    return t


def _nearest(surfaces, last, surface_hits=None):
    """No origin nudges. A straight outgoing ray cannot re-hit its own plane."""
    origins, directions = last.points, last.outgoing
    distance = np.full(len(origins), np.inf)
    which = np.full(len(origins), -1)
    ambiguous = np.zeros(len(origins), dtype=bool)
    scale = np.maximum(1, np.max(np.abs(origins), axis=1))
    for index, obj in enumerate(surfaces):
        if obj.id == last.component:
            continue
        if isinstance(obj, Absorber):
            if surface_hits is not None:
                t, hit_meta = obj.surface_hit(origins, directions)
                surface_hits[index] = hit_meta
            else:
                t = obj.distance_mm(origins, directions)
        else:
            t = _disk(obj, origins, directions)
        hit = np.isfinite(t)
        nearer = hit & (t < distance)
        tol = 64 * np.finfo(float).eps * np.maximum(scale, np.minimum(t, distance))
        tied = (
            hit & np.isfinite(distance) & (np.maximum(t, distance) <= np.minimum(t, distance) + tol)
        )
        ambiguous[nearer] = False
        ambiguous |= tied
        # A legacy closed solid can absorb at launch, including a start in material.
        if not isinstance(obj, Absorber):
            ambiguous |= nearer & (t <= tol)
        distance[nearer] = t[nearer]
        which[nearer] = index
    if ambiguous.any():
        i = last.samples[np.flatnonzero(ambiguous)[0]]
        raise ValueError(f"Unresolved coincident contacts for launch {i}. Separate the surfaces.")
    return which, distance


def _cosine(frame, normal, uv):
    # Uniform projected disk -> cosine-weighted hemisphere, pdf = cos(theta)/pi.
    radius = np.sqrt(uv[:, 0])
    angle = 2 * np.pi * uv[:, 1]
    return (
        np.outer(radius * np.cos(angle), frame.u)
        + np.outer(radius * np.sin(angle), np.cross(normal, frame.u))
        + np.outer(np.sqrt(1 - uv[:, 0]), normal)
    )


def propagate(scene, settings, seed, record, *, absorber_callback=None):
    """Group rays sharing a history. record(path) receives each terminal batch."""
    root, scatter_uv = launch(scene.laser, settings, seed)

    def visit(path, reflections, scattered):
        last = path[-1]
        surface_hits = {} if absorber_callback is not None else None
        which, distance = _nearest(scene.surfaces, last, surface_hits)
        for index in np.unique(which):
            rows = np.flatnonzero(which == index)
            if index < 0:
                record(
                    path
                    + (Event(None, None, "escape", last.samples[rows], None, None, last.weight),)
                )
                continue
            obj = scene.surfaces[index]
            if isinstance(obj, Absorber):
                point = last.points[rows] + distance[rows, None] * last.outgoing[rows]
                terminal_path = path + (
                    Event(
                        obj.id,
                        "material",
                        "absorb",
                        last.samples[rows],
                        point,
                        None,
                        last.weight,
                    ),
                )
                record(terminal_path)
                if absorber_callback is not None:
                    raw_meta = surface_hits.get(index)
                    if raw_meta is not None:
                        hit_meta = raw_meta.take(rows)
                    else:
                        hit_meta = obj.classify_hits(
                            last.points[rows], last.outgoing[rows], distance[rows]
                        )
                    absorber_callback(terminal_path, hit_meta)
                continue
            f = obj.frame
            front = last.outgoing[rows] @ f.normal < 0
            for side, subset, sign in (("front", rows[front], 1), ("back", rows[~front], -1)):
                if not len(subset):
                    continue
                ids = last.samples[subset]
                direction = last.outgoing[subset]
                point = last.points[subset] + distance[subset, None] * direction
                normal = sign * np.asarray(f.normal)

                def branch(kind, fraction, outgoing=None):
                    event = Event(obj.id, side, kind, ids, point, outgoing, last.weight * fraction)
                    return path + (event,)

                if isinstance(obj, Detector):
                    record(branch("detect" if side == "front" else "absorb", 1))
                    continue
                face = getattr(obj, side)
                if face.absorbed:
                    record(branch("absorb", face.absorbed))
                if face.specular:
                    if reflections == settings.max_specular:
                        record(branch("specular_limit", face.specular))
                    else:
                        reflected = direction - 2 * np.outer(direction @ normal, normal)
                        reflected /= np.linalg.norm(reflected, axis=1)[:, None]
                        visit(
                            branch("specular", face.specular, reflected), reflections + 1, scattered
                        )
                if face.diffuse:
                    if scattered:
                        record(branch("scatter_limit", face.diffuse))
                    else:
                        outgoing = _cosine(f, normal, scatter_uv[ids])
                        visit(branch("lambertian", face.diffuse, outgoing), reflections, True)

    if root.weight:
        visit((root,), 0, False)
