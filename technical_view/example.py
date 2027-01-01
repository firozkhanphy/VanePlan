"""Second, coplanar example for inspecting a real trace against the artwork."""

import numpy as np

from bench import Plate, frame
from optical_trace import Absorber, Detector, Face, Frame, Laser, Mirror, Scene


def drawing_bench():
    # Physical placements in a horizontal plane, turned 25 degrees about Z.
    u, _, n = frame(25, 0).T

    def horizontal(x, y):
        return x * n + y * u

    def unit(v):
        return v / np.linalg.norm(v)

    def pose(p, normal):
        normal = unit(normal)
        return Frame(p, normal, np.cross((0, 0, 1), normal))

    start = horizontal(-62, -75)
    d1 = horizontal(155, 85)
    d2 = horizontal(160, -78)
    mirror_normal = unit(d1) + unit(start)
    laser = Laser("L1", pose(start, -start))
    mirror = Mirror("M1", pose((0, 0, 0), mirror_normal), 15, Face(0.99, 0.001))
    science = Detector("D1", pose(d1, horizontal(-1, -0.77)), 11, 32)
    stray = Detector("D2", pose(d2, horizontal(-1, -0.74)), 11, 16)
    stop = Absorber(
        "S1",
        Plate(
            "S1",
            tuple((d2 * 0.49).tolist()),
            az=149,
            outline="ellipse",
            outer=(16, 16),
            hole=(3, 3),
            thickness=2,
        ),
    )
    return Scene(laser, (mirror, science, stray, stop))
