"""Reproducible direct-transfer comparison for parametric axisymmetric baffles.

Runs the four fixed-sample (order=12, seed=17) reference profiles against the
existing ``bench.illuminate()`` source-to-receiver model and reports transmitted
sample counts, estimated power (uW), fallback counts and median timings.

These are fixed-sample numerical reference values (not continuous integrals or
experimentally validated optical powers).
"""

from __future__ import annotations

import json
import platform
import time

import numpy as np
import scipy

import baffle_profile as bp
from baffle_profile import AxisymmetricProfile, ProfileBaffle
from bench import Disk, Plate, Source, first_hit, illuminate


def run_benchmark(order: int = 12, seed: int = 17, reps: int = 10) -> dict:
    src = Source("S", (-10, 6, 0), radius=2, power_mw=1)
    rec = Disk("R", (10, -2, 0), az=180, radius=2)
    a, b, w = illuminate(src, rec, order=order, seed=seed)
    bare_uw = float(w.sum() * 1e3)

    specs = [
        ("Straight cylinder", AxisymmetricProfile.cylinder(20, 2, 4), 469, 0.86297055998),
        ("Expanding cone", AxisymmetricProfile.cone(20, 2, 4, 4), 469, 0.86297055998),
        ("Contracting cone", AxisymmetricProfile.cone(20, 4, 2, 4), 3240, 5.785212843),
        (
            "Double bevel (0.5 mm land)",
            AxisymmetricProfile.double_bevel(20, 2, 4, 4, 4, land_thickness=0.5),
            1549,
            2.789890269,
        ),
    ]

    orig_exact = bp._exact_profile_hit
    rows = []
    for name, prof, ref_samples, ref_uw in specs:
        baf = ProfileBaffle(name, (0, 0, 0), prof)
        calls = 0

        def count_exact(*args, **kwargs):
            nonlocal calls
            calls += 1
            return orig_exact(*args, **kwargs)

        bp._exact_profile_hit = count_exact
        try:
            t = first_hit(baf, a, b)
        finally:
            bp._exact_profile_hit = orig_exact
        vis = np.isinf(t)
        est_uw = float(w[vis].sum() * 1e3)

        timings = []
        for _ in range(reps):
            t0 = time.perf_counter()
            first_hit(baf, a, b)
            timings.append((time.perf_counter() - t0) * 1e3)

        rows.append(
            {
                "profile": name,
                "stations_mm": [list(s) for s in prof.stations],
                "transmitted_samples": int(vis.sum()),
                "reference_samples": ref_samples,
                "power_uw": est_uw,
                "reference_power_uw": ref_uw,
                "transmission": est_uw / bare_uw,
                "exact_fallbacks": calls,
                "total_samples": len(a),
                "median_ms": float(np.median(timings)),
                "min_ms": float(np.min(timings)),
                "max_ms": float(np.max(timings)),
            }
        )

    cyl_plate = Plate("CylPlate", (0, 0, 0), outline="ellipse", outer=(20, 20), hole=(2, 2), thickness=4)
    first_hit(cyl_plate, a, b)
    plate_ms = []
    for _ in range(reps):
        t0 = time.perf_counter()
        tp = first_hit(cyl_plate, a, b)
        plate_ms.append((time.perf_counter() - t0) * 1e3)

    return {
        "order": order,
        "seed": seed,
        "samples": len(a),
        "bare_power_uw": bare_uw,
        "environment": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "numpy": np.__version__,
            "scipy": scipy.__version__,
        },
        "plate_equivalent": {
            "transmitted_samples": int(np.isinf(tp).sum()),
            "power_uw": float(w[np.isinf(tp)].sum() * 1e3),
            "median_ms": float(np.median(plate_ms)),
        },
        "profiles": rows,
    }


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    args = parser.parse_args()
    data = run_benchmark()
    if args.json:
        print(json.dumps(data, indent=2))
        return
    env = data["environment"]
    print(f"Environment: {env['platform']}, Python {env['python']}, NumPy {env['numpy']}, SciPy {env['scipy']}")
    print(f"Sampling: order={data['order']} ({data['samples']} samples), seed={data['seed']}, bare={data['bare_power_uw']:.11f} uW")
    print()
    print("| Profile | Transmitted | Ref | Power (uW) | Ref (uW) | Fallbacks | Median (ms) |")
    print("| --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for r in data["profiles"]:
        print(
            f"| {r['profile']} | {r['transmitted_samples']} | {r['reference_samples']} | "
            f"{r['power_uw']:.11f} | {r['reference_power_uw']:.9f} | "
            f"{r['exact_fallbacks']}/{r['total_samples']} | {r['median_ms']:.2f} |"
        )
    pe = data["plate_equivalent"]
    print(
        f"| Plate equivalent (2 mm circle, 4 mm thick) | {pe['transmitted_samples']} | 469 | "
        f"{pe['power_uw']:.11f} | 0.86297055998 | n/a | {pe['median_ms']:.2f} |"
    )


if __name__ == "__main__":
    main()
