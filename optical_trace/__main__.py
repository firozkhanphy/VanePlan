"""Run the two synthetic configurations and optionally save their complete results."""

import argparse
import json
from pathlib import Path

from . import Settings
from .example import compare


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--order", type=int, default=15, help="log2 launches per scramble")
    parser.add_argument("--replicates", type=int, default=8)
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--pixels", type=int, default=16, help="pixels per side")
    parser.add_argument("--chief", action="store_true", help="axial point illumination check")
    parser.add_argument("--output", type=Path, help="new JSON report path")
    args = parser.parse_args()
    settings = Settings(
        args.order, args.replicates, args.seed, launch="chief" if args.chief else "gaussian"
    )
    report = compare(settings, args.pixels)
    print(
        f"{report['model']} | {settings.launch} | {settings.replicates} independent scrambles"
        f" x {2**settings.order:,} launches | seed {settings.seed}"
    )
    for name in ("unbaffled", "baffled"):
        r = report[name]
        d1, d2 = r["detectors"]["D1"], r["detectors"]["D2"]
        stray = d2["by_scatter_order"][1]
        se = stray["standard_error_w"]
        error = f"{se*1e6:.5f}" if se is not None else "unavailable"
        print(
            f"{name:10}  D1 total {d1['power_w']:.9g} W"
            f"  unscattered {d1['by_scatter_order'][0]['power_w']:.9g} W"
            f"  D2 scattered {stray['power_w']*1e6:.6g} uW"
            f"  SE {error} uW  ({stray['hits']} hits)"
        )
        for note in r["diagnostics"]:
            print("  ", note)
    change = report["comparison"]
    reduction = change["d2_scattered_reduction_fraction"]
    if reduction is not None:
        print(f"D2 sampled scatter reduction {reduction:.3%}")
    print(f"D1 sampled unscattered loss {change['d1_unscattered_loss']['power_w']:.7g} W")
    print("Zero sampled power or loss does not establish a physical zero.")
    if args.output:
        payload = json.dumps(report, indent=2, allow_nan=False)
        with args.output.open("x", encoding="utf-8") as output:
            output.write(payload + "\n")


if __name__ == "__main__":
    main()
