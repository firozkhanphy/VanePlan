"""Optimize circular vane placements on a weighted set of ray crossings."""
import argparse
import csv
import json
from itertools import combinations
from math import comb

import numpy as np


def stations(z):
    z = np.asarray(z, float)
    if (z.ndim != 1 or z.size == 0 or not np.isfinite(z).all()
            or z[0] < 0 or np.any(np.diff(z) <= 0)):
        raise ValueError("Stations must be strictly increasing nonnegative distances")
    return z


def clear_radii(z, pupil_mm, field_deg, clearance_mm=0.):
    """Minimum bores for a pupil at z=0 with an unpowered, object-side tube."""
    z = stations(z)
    if (not np.isfinite([pupil_mm, field_deg, clearance_mm]).all()
            or pupil_mm <= 0 or not 0 <= field_deg < 90 or clearance_mm < 0):
        raise ValueError("Invalid pupil radius, field half-angle or radial clearance")
    return pupil_mm + z*np.tan(np.radians(field_deg)) + clearance_mm


def tube(z, *, n=4096, seed=13, pupil_mm=12., wall_mm=30., length_mm=200.,
         angles_deg=(11., 42.), reflectivity=.60):
    """Trace reciprocal rays through a specular cylinder using chord symmetry.

    Returns station crossing radii, ray weights and launch angles. Each sampled
    ray starts in the pupil. The angular prior is uniform in polar angle.
    """
    z = stations(z)
    a, b = angles_deg
    if not (0 < pupil_mm < wall_mm and 0 <= a < b < 90 and 0 <= reflectivity <= 1
            and n > 0 and length_mm >= z[-1] and np.isfinite([wall_mm, length_mm]).all()):
        raise ValueError("Invalid tube geometry, sampling, reflectivity or angular range")
    rng = np.random.default_rng(seed)
    rho = pupil_mm*np.sqrt(rng.random(n))
    phi = 2*np.pi*rng.random(n)
    x, y = rho*np.cos(phi), rho*np.sin(phi)
    theta = rng.uniform(a, b, n)
    slope = np.tan(np.radians(theta))
    # Rotate each transverse direction to +x. At a reflection the distance
    # of the chord from the axis is conserved, even for skew rays.
    half_chord = np.sqrt(wall_mm**2-y**2)
    s = (x+half_chord)[:, None] + slope[:, None]*z
    along = np.remainder(s, 2*half_chord[:, None])-half_chord[:, None]
    radii = np.hypot(y[:, None], along)
    hits = np.floor((x+half_chord+length_mm*slope)/(2*half_chord)).astype(int)
    return radii, np.power(float(reflectivity), hits)/n, theta


def validate(radii, weights, bores):
    r, w, b = (np.asarray(v, float) for v in (radii, weights, bores))
    if (r.ndim != 2 or r.shape != (w.size, b.size) or w.ndim != 1 or b.ndim != 1
            or not all(np.isfinite(v).all() for v in (r, w, b))
            or np.any(r < 0) or np.any(w < 0) or np.any(b <= 0)
            or not 0 < w.sum() < np.inf):
        raise ValueError("Check ray matrix, positive bores and nonnegative weights with positive sum")
    return r, w, b


def residual(radii, weights, bores, indices):
    """Fraction of baseline ray weight passing every selected ideal thin vane."""
    r, w, b = validate(radii, weights, bores)
    ix = list(indices)
    if any(not isinstance(i, (int, np.integer)) or not 0 <= i < len(b) for i in ix):
        raise ValueError("Invalid station index")
    return float(w[np.all(r[:, ix] < b[ix], axis=1)].sum()/w.sum())


def optimize(z, radii, weights, bores, *, max_vanes=2, spacing_mm=0., limit=100000):
    """Enumerate all allowed subsets up to max_vanes, retaining the best per size."""
    z = stations(z)
    r, w, b = validate(radii, weights, bores)
    if (b.size != z.size or not 0 <= max_vanes <= z.size
            or not 0 <= spacing_mm < np.inf):
        raise ValueError("Check station count, maximum vanes and spacing")
    if sum(comb(z.size, k) for k in range(max_vanes+1)) > limit:
        raise ValueError("Too many subsets. Reduce stations or vane count, or raise limit")
    passes = (r < b).T.copy()
    frontier = []
    for k in range(max_vanes+1):
        best, choice = np.inf, None
        for ix in combinations(range(z.size), k):
            if any(z[j]-z[i] < spacing_mm for i, j in zip(ix, ix[1:])):
                continue
            keep = np.ones(w.size, bool)
            for i in ix:
                keep &= passes[i]
            cost = w[keep].sum()
            if cost < best:
                best, choice = cost, ix
        if choice is None:
            break
        ids = list(choice)
        frontier.append(dict(count=k, indices=ids, z_mm=z[ids].tolist(),
                             radii_mm=b[ids].tolist(), residual=float(best/w.sum())))
    return frontier


def crossings(z, vertices):
    """Reduce one piecewise-linear path of [x,y,z] points to maximum radii.

    A missed station has zero radius, which passes any positive bore. For
    coplanar segments the farthest endpoint sets the maximum by convexity.
    """
    z = stations(z)
    points = np.asarray(vertices, float)
    if (points.ndim != 2 or points.shape[1] != 3 or len(points) < 2
            or not np.isfinite(points).all()):
        raise ValueError("Provide at least two finite XYZ points per ray")
    radius = np.zeros_like(z)
    for start, end in zip(points[:-1], points[1:]):
        delta = end-start
        if delta[2] == 0:
            at = z == start[2]
            far = max(np.linalg.norm(start[:2]), np.linalg.norm(end[:2]))
            radius[at] = np.maximum(radius[at], far)
            continue
        fraction = (z-start[2])/delta[2]
        at = (fraction >= 0) & (fraction <= 1)
        xy = start[:2]+fraction[at, None]*delta[:2]
        radius[at] = np.maximum(radius[at], np.linalg.norm(xy, axis=1))
    return radius


def convert_paths(path, output, z):
    """Convert grouped and ordered ray vertices to the station CSV format."""
    z = stations(z)
    with open(path, newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames != ["ray_id", "weight", "x_mm", "y_mm", "z_mm"]:
            raise ValueError("Expected ray_id,weight,x_mm,y_mm,z_mm")
        groups = {}
        for row in reader:
            key = row["ray_id"]
            w = float(row["weight"])
            weight, vertices = groups.setdefault(key, (w, []))
            if not key or not 0 <= w < np.inf or weight != w:
                raise ValueError("Each path needs a unique ID and constant nonnegative final weight")
            vertices.append([float(row[c]) for c in ("x_mm", "y_mm", "z_mm")])
    if not groups:
        raise ValueError("Empty vertex table")
    rows = [[weight, *crossings(z, vertices)] for weight, vertices in groups.values()]
    with open(output, "x", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["weight", *z])
        writer.writerows(rows)


def read_rays(path):
    with open(path, newline="", encoding="utf-8-sig") as file:
        reader = csv.reader(file)
        header = next(reader, [])
        if header[:1] != ["weight"] or len(header) < 2:
            raise ValueError("Expected weight followed by station positions in mm")
        z = stations(header[1:])
        table = np.asarray(list(reader), float)
        if table.ndim != 2 or table.shape[1] != len(header):
            raise ValueError("Ragged or empty ray table")
        return z, table[:, 1:], table[:, 0]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true")
    source.add_argument("--csv", help="Weighted ray crossings")
    p.add_argument("--pupil", type=float, default=12., help="Pupil radius in mm")
    p.add_argument("--field", type=float, default=2., help="Field half-angle in degrees")
    p.add_argument("--clearance", type=float, default=.5, help="Radial margin in mm")
    p.add_argument("--spacing", type=float, default=25., help="Minimum separation in mm")
    p.add_argument("--max-vanes", type=int, default=3)
    a = p.parse_args()
    try:
        if a.demo:
            z = np.arange(10., 200., 10.)
            r, w, _ = tube(z, pupil_mm=a.pupil)
        else:
            z, r, w = read_rays(a.csv)
        b = clear_radii(z, a.pupil, a.field, a.clearance)
        if a.demo and (b.max() >= 30 or a.field >= 11):
            raise ValueError("Demo needs bores below 30 mm and field below 11 degrees")
        rows = optimize(z, r, w, b, max_vanes=a.max_vanes, spacing_mm=a.spacing)
        if a.demo:
            rv, wv, _ = tube(z, n=32768, seed=91, pupil_mm=a.pupil)
            for row in rows:
                row["validation_residual"] = residual(rv, wv, b, row["indices"])
        print(json.dumps(rows, indent=2, allow_nan=False))
    except (ValueError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
