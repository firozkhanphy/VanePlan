"""Synthetic folded beam and a matched absorbing stop comparison."""

from math import sqrt

import numpy as np

from bench import Plate
from . import Absorber, Detector, Face, Frame, Laser, Mirror, Scene, Settings, trace
from .result import estimate


def experiment(stop=False, pixels=16):
    laser = Laser("L", Frame((0, 0, 0), (1, 0, 0), (0, 1, 0)))
    mirror = Mirror("M", Frame((100, 0, 0), (-1, 1, 0), (1, 1, 0)), 15, Face(0.990, 0.001))
    science = Detector("D1", Frame((100, 100, 0), (0, -1, 0), (1, 0, 0)), 10, pixels)
    stray = Detector("D2", Frame((50, 0, 50), (1, 0, -1), (0, 1, 0)), 10, pixels)
    surfaces = [mirror, science, stray]
    if stop:
        plate = Plate(
            "Stop",
            (75, 0, 25),
            az=180,
            el=45,
            outline="ellipse",
            outer=(20, 20),
            hole=(2, 2),
            thickness=0,
        )
        surfaces.append(Absorber("B", plate))
    return Scene(laser, tuple(surfaces))


def compare(settings=Settings(), pixels=16):
    before, after = [trace(experiment(stop, pixels), settings) for stop in (False, True)]

    def paired(detector, order):
        return [
            np.array(r["detectors"][detector]["by_scatter_order"][order]["replicate_w"])
            for r in (before, after)
        ]

    science, baffled_science = paired("D1", 0)
    stray, baffled_stray = paired("D2", 1)
    reduction = uncertainty = None
    if stray.mean() and baffled_stray.mean():
        ratio = baffled_stray.mean() / stray.mean()
        reduction = float(1 - ratio)
        if settings.replicates > 1:
            # First-order uncertainty for the ratio of means, retaining paired covariance.
            uncertainty = float(
                (baffled_stray - ratio * stray).std(ddof=1)
                / (sqrt(settings.replicates) * stray.mean())
            )
    return dict(
        model=before["model"],
        unbaffled=before,
        baffled=after,
        comparison=dict(
            d2_scattered_reduction_fraction=reduction,
            d2_reduction_standard_error=uncertainty,
            d2_scattered_decrease=estimate(stray - baffled_stray),
            d1_unscattered_loss=estimate(science - baffled_science),
        ),
    )
