"""Reduction from complete terminal batches to physical power and inspectable histories."""

from collections import Counter
from dataclasses import dataclass, field
from math import sqrt

import numpy as np

from .model import Detector


def estimate(watts):
    mean = float(watts.mean())
    return {
        "power_w": mean,
        "replicate_w": watts.tolist(),
        "standard_error_w": (
            float(watts.std(ddof=1) / sqrt(len(watts))) if watts.any() and len(watts) > 1 else None
        ),
    }


def _pixel_area(detector):
    """Intersection of each square with the disk, by differencing its signed area CDF."""
    n = detector.pixels
    edges = np.arange(-n, n + 1, 2)
    u, v = np.meshgrid(edges / n, edges / n)
    x, y = abs(u), abs(v)

    def integral(a):
        return 0.5 * (np.arcsin(a) + a * np.sqrt(1 - a * a))

    # From the origin to (x,y). Beyond the circle, the two outside strips don't overlap.
    area = np.where(x * x + y * y <= 1, x * y, integral(x) + integral(y) - np.pi / 4)
    cells = np.diff(np.diff(np.sign(u * v) * area, axis=0), axis=1)
    near = np.minimum(abs(edges[:-1]), abs(edges[1:]))
    if n % 2:
        near[n // 2] = 0
    cells[near[:, None] ** 2 + near**2 >= n * n] = 0
    return cells * (detector.radius_mm * 1e-3) ** 2


def _pixels(detector, points):
    f = detector.frame
    local = (points - f.center_mm) @ np.array([f.u, f.v]).T
    uv = local / detector.radius_mm
    if np.any(abs(uv) > 1 + 1e-10):
        raise ArithmeticError("Detector hit outside the pixel grid")
    n = detector.pixels
    i, j = np.clip(np.floor((uv + 1) * n / 2).astype(int), 0, n - 1).T
    # An exact rim at a grid vertex can land in a cell with zero active area.
    # Assign it to the incident cell on the inside of the circle instead.
    near_u = np.maximum(0, abs(2 * i + 1 - n) - 1)
    near_v = np.maximum(0, abs(2 * j + 1 - n) - 1)
    tangent = near_u**2 + near_v**2 >= n * n
    for indices in (i, j):
        indices[tangent] -= np.sign(2 * indices[tangent] + 1 - n)
    return j * n + i  # row V, column U. Include the positive rim in the final bin.


def _example(path, replicate, sample):
    steps = []
    previous = parent = None
    length = 0.0
    branch = f"{replicate}/{sample}"
    for event in path:
        pos = np.searchsorted(event.samples, sample)
        point = event.points[pos] if event.points is not None else None
        segment = 0.0
        if previous is not None and point is not None:
            segment = float(np.linalg.norm(point - previous))
            length += segment
        branch += "/" + event.kind
        steps.append(
            dict(
                component=event.component,
                face=event.face,
                event=event.kind,
                branch=branch,
                parent=parent,
                weight_w=event.weight,
                position_mm=point.tolist() if point is not None else None,
                outgoing=event.outgoing[pos].tolist() if event.outgoing is not None else None,
                segment_mm=segment,
            )
        )
        parent = branch
        previous = point
    return dict(replicate=replicate, launch=int(sample), path_length_mm=length, steps=steps)


@dataclass
class _Family:
    watts: np.ndarray
    hits: int = 0
    pixels: Counter = field(default_factory=Counter)
    examples: list = field(default_factory=list)


class Ledger:
    def __init__(self, scene, settings):
        self.scene = scene
        self.settings = settings
        self.families = {}
        self.detectors = {s.id: s for s in scene.surfaces if isinstance(s, Detector)}
        self.sinks = {
            s: np.zeros(settings.replicates)
            for s in ("detect", "absorb", "escape", "specular_limit", "scatter_limit")
        }

    def record(self, replicate, path):
        terminal = path[-1]
        key = tuple(e.key for e in path)
        if key not in self.families:
            self.families[key] = _Family(np.zeros(self.settings.replicates))
        family = self.families[key]
        samples = terminal.samples
        power = len(samples) * terminal.weight
        self.sinks[terminal.kind][replicate] += power
        family.watts[replicate] += power
        family.hits += len(samples)
        if terminal.kind == "detect":
            detector = self.detectors[terminal.component]
            bins = _pixels(detector, terminal.points)
            occupied, counts = np.unique(bins, return_counts=True)
            for cell, count in zip(occupied, counts):
                family.pixels[int(cell)] += float(
                    count * terminal.weight / self.settings.replicates
                )
        left = self.settings.examples_per_family - len(family.examples)
        for i, sample in enumerate(samples[:left]):
            example = _example(path, replicate, sample)
            if terminal.kind == "detect":
                example["pixel_vu"] = list(divmod(int(bins[i]), detector.pixels))
            family.examples.append(example)

    def detector_result(self, detector):
        n = detector.pixels
        power = np.zeros((2, self.settings.replicates))
        image = np.zeros((2, n * n))
        counts = [0, 0]
        for key, family in self.families.items():
            if key[-1] != (detector.id, "front", "detect"):
                continue
            order = sum(kind == "lambertian" for _, _, kind in key)
            power[order] += family.watts
            counts[order] += family.hits
            for index, value in family.pixels.items():
                image[order, index] += value
        area = _pixel_area(detector)
        total = image.sum(axis=0).reshape(n, n)
        if not np.allclose(image.sum(axis=1), power.mean(axis=1), atol=0, rtol=1e-10):
            raise ArithmeticError("Detector map does not balance with physical hits")
        if np.any((area <= 0) & (total > 0)):
            raise ArithmeticError("Rim hit in a zero-area pixel")
        irradiance = np.divide(total, area, out=np.zeros_like(total), where=area > 0)
        return {
            **estimate(power.sum(axis=0)),
            "hits": sum(counts),
            "by_scatter_order": [
                dict(
                    order=k,
                    hits=counts[k],
                    **estimate(power[k]),
                    pixel_w=image[k].reshape(n, n).tolist(),
                )
                for k in range(2)
            ],
            "pixel_w": total.tolist(),
            "area_m2": area.tolist(),
            "irradiance_w_m2": np.where(area > 0, irradiance, None).tolist(),
            "overflow_w": 0.0,
        }

    def result(self):
        emitted = self.scene.laser.power_w
        residual = emitted - sum(self.sinks.values())
        if np.max(abs(residual)) > 1e-10 * emitted:
            raise ArithmeticError("Unbalanced optical power")
        families = []
        for key, f in self.families.items():
            families.append(
                dict(
                    path=[dict(component=obj, face=side, event=kind) for obj, side, kind in key],
                    specular_count=sum(kind == "specular" for _, _, kind in key),
                    scatter_order=sum(kind == "lambertian" for _, _, kind in key),
                    **estimate(f.watts),
                    branches=f.hits,
                    examples=f.examples,
                    pixel_w_by_index={str(i): p for i, p in sorted(f.pixels.items())},
                )
            )
        detectors = {name: self.detector_result(d) for name, d in self.detectors.items()}
        notes = []
        if not emitted:
            notes.append("Laser off.")
        elif all(len(k) == 2 and k[-1][-1] == "escape" for k in self.families):
            notes.append("No sampled launch hit any surface.")
        for name, data in detectors.items():
            if any(k[-1] == (name, "back", "absorb") for k in self.families):
                notes.append(f"{name} received light on its inactive back.")
            if not data["hits"]:
                notes.append(f"{name} has no detected samples. This does not establish extinction.")
        if self.sinks["specular_limit"].any() or self.sinks["scatter_limit"].any():
            notes.append("Interaction limits truncated power. Review the energy ledger.")
        return dict(
            accounting=dict(
                emitted_w=emitted,
                sinks={k: estimate(v) for k, v in self.sinks.items()},
                residual_w=residual.tolist(),
            ),
            detectors=detectors,
            families=families,
            diagnostics=notes,
        )
