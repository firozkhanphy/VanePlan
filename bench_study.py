"""Reproduce the two-leg baffle trade study and write editable synthetic examples."""

import argparse
from dataclasses import replace
from pathlib import Path
from statistics import mean

from bench import (
    Beam,
    Bench,
    Disk,
    Plate,
    Source,
    analyse,
    apply_candidate,
    demo,
    sweep,
    write_csv,
)


def corner():
    """Two user-defined legs after an ideal right-angle fold in free space."""
    first = Beam("Launch", (0, 0, 10), (175, 0, 10), waist=1.5, waist_s=95)
    second = Beam("Folded", (175, 0, 10), (175, 155, 10), waist=1.5, waist_s=-80)
    return Bench(
        (first, second),
        (
            Plate(
                "Round stop",
                (80, 0, 10),
                az=15,
                el=12,
                outline="ellipse",
                outer=(21, 21),
                hole=(7, 7),
            ),
            Plate(
                "Slit",
                (175, 86, 10),
                az=75,
                el=-10,
                roll=23,
                opening="box",
                hole=(10, 6),
            ),
        ),
        (
            Source("Scatter near fold", (159, 5, 16), az=84, radius=3, power_mw=0.4),
            Source(
                "Elevated patch", (161, 32, 28), az=83, el=-12, radius=5, power_mw=0.9
            ),
        ),
        (Disk("Pickup", (175, 149, 10), az=-90, radius=9),),
    )


def study(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    base = demo()
    rows = sweep(base, 0, range(-45, 46, 5), [0.95, 1.0, 1.05], order=16, compare=True)
    write_csv(folder / "sweep.csv", rows)
    print(
        f"{sum(r['clear'] for r in rows)} of {len(rows)} candidates meet the clearance bound"
    )
    ellipse = [r for r in rows if r["shape"] == "ellipse"]

    def at(angle):
        return next(r for r in ellipse if r["degrees"] == angle and r["scale"] == 1.0)

    combined = next(r for r in ellipse if r["clear"])
    cases = [
        ("01-normal", at(0)),
        ("02-start", at(20)),
        ("03-angle", next(r for r in ellipse if r["clear"] and r["scale"] == 1.0)),
        ("04-combined", combined),
        ("05-recheck", at(combined["degrees"])),
        (
            "06-circle",
            next(
                r
                for r in rows
                if r["shape"] == "circle" and r["clear"] and r["scale"] == 1.0
            ),
        ),
        (
            "07-box",
            next(
                r
                for r in rows
                if r["shape"] == "box" and r["clear"] and r["scale"] == 1.0
            ),
        ),
    ]
    table = []
    for name, row in cases:
        plate = apply_candidate(base.plates[0], row)
        angle, scale = row["degrees"], row["scale"]
        scene = replace(base, plates=(plate,))
        (folder / (name + ".json")).write_text(scene.json(), encoding="utf-8")
        for order in [12, 16, 18]:
            samples = [analyse(scene, order, seed) for seed in [17, 21, 59, 86]]
            nw = [r["pairs"][0]["remaining_mw"] * 1e6 for r in samples]
            table.append(
                {
                    "case": name,
                    "shape": row["shape"],
                    "angle_deg": angle,
                    "scale": scale,
                    "samples_per_run": 2**order,
                    "bare_nw": mean(r["pairs"][0]["bare_mw"] * 1e6 for r in samples),
                    "min_nw": min(nw),
                    "mean_nw": mean(nw),
                    "max_nw": max(nw),
                    "margin_mm": samples[0]["min_margin_mm"],
                }
            )
        print(
            name,
            angle,
            scale,
            round(mean(nw), 3),
            "nW",
            round(table[-1]["margin_mm"], 4),
            "mm",
        )
    write_csv(folder / "comparison.csv", table)
    (folder / "08-folded.json").write_text(corner().json(), encoding="utf-8")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", nargs="?", default="results")
    study(cli.parse_args().folder)
