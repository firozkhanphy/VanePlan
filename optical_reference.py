"""Independent D2 quadrature for the fixed 1 W experiment. No tracer imports.

Use a projected solid angle contour integral over the intersecting circular pupils.
See docs/optical-trace.md for the geometry and Gaussian footprint density.
"""

import numpy as np
from scipy.special import roots_hermitenorm, roots_legendre


def _arc(radius, half_angle, offset, axis_cos, axial, quadrature):
    """Lambertian fraction on a symmetric oriented arc, including its opposite half."""
    nodes, weights = quadrature
    theta = half_angle[..., None] * (nodes + 1) / 2
    cos = np.cos(theta)
    b = offset[..., None]
    z = axial[..., None]
    numerator = radius[..., None] * (
        0.5 * (radius[..., None] + b * cos) - z * axis_cos[..., None] * cos
    )
    denominator = z * z + b * b + radius[..., None] ** 2 + 2 * radius[..., None] * b * cos
    return (numerator / denominator @ weights) * half_angle / (2 * np.pi)


def _fraction(y, z, stop, quadrature):
    # Mirror footprint H=(100+y,y,z). c points from M to D2, n.c=1/2, n.(H-M)=0.
    distance = np.sqrt(5000)
    s = (z - y) / np.sqrt(2)
    a = np.sqrt(2 * y * y + z * z - s * s)
    axial = distance - s
    cosine = np.divide(-0.5 * s, a, out=np.zeros_like(a), where=a > 0)
    disk = np.full_like(a, 10.0)
    if not stop:
        return _arc(disk, np.full_like(a, np.pi), a, -cosine, axial, quadrature)
    # Project the bore from H onto D2. Its center is opposite the transverse displacement.
    q = (distance / 2 - s) / axial
    bore = 2 / q
    separation = (1 / q - 1) * a

    def extent(r, other):
        # A concentric bore is strictly smaller than D2.
        cos = np.divide(
            separation**2 + r * r - other * other,
            2 * separation * r,
            out=np.sign(r - other),
            where=separation > 0,
        )
        return np.arccos(np.clip(cos, -1, 1))

    return _arc(bore, extent(bore, disk), -separation - a, cosine, axial, quadrature) + _arc(
        disk, extent(disk, bore), a, -cosine, axial, quadrature
    )


def gaussian_d2(nodes=96, arc_nodes=24):
    """Watts at D2, before and after the stop. Integrate over mirror coordinates."""
    # The waist standard deviation is exactly 1 mm in this example.
    x, w = roots_hermitenorm(nodes)
    y, z = np.meshgrid(x, x)
    on_mirror = 2 * y * y + z * z <= 15**2
    weight = np.outer(w, w)[on_mirror] / (2 * np.pi)
    y, z = y[on_mirror], z[on_mirror]
    station = 100 + y
    slope_var = (0.001064 / (4 * np.pi)) ** 2
    variance = 1 + slope_var * station**2
    flux = 1 - slope_var * station * y / variance
    density_ratio = np.exp(0.5 * (y * y + z * z) * (1 - 1 / variance)) * flux / variance
    quadrature = roots_legendre(arc_nodes)
    return tuple(
        float(1e-3 * weight @ (density_ratio * _fraction(y, z, stop, quadrature)))
        for stop in (False, True)
    )


if __name__ == "__main__":
    print("Hermite nodes per axis | D2 without / with stop (uW)")
    for n in (24, 48, 96, 192, 384):
        print(n, *(f"{value*1e6:.10f}" for value in gaussian_d2(n)))
