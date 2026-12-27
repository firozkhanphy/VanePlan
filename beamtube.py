"""VanePlan beam-tube screening. All dimensions in mm unless labelled otherwise."""
from dataclasses import asdict, dataclass, fields
from itertools import combinations
from math import ceil, comb, exp, hypot, isfinite, log, pi, sqrt, tan
import argparse
import json
from pathlib import Path
from numbers import Real

from scipy.stats import ncx2


def _numbers(values):
    if any(not isinstance(x, Real) or isinstance(x, bool) or not isfinite(x) or abs(x) > 1e9 for x in values):
        raise ValueError("Use finite numeric inputs within ±1e9")


@dataclass(frozen=True)
class Design:
    """Straight, circular tube and one circular Gaussian in a common axial frame."""
    length: float = 320
    radius: float = 10
    port_a: float = 4
    port_b: float = 5
    wavelength_nm: float = 1064
    waist: float = 2.2
    waist_z: float = 80
    offset: float = 0.25
    pivot_z: float = 0
    pointing_mrad: float = 0.6
    clip_ppm: float = 0.1
    thickness: float = 1
    radial_tol: float = 0.05
    decenter: float = 0.10
    axial_tol: float = 0.2
    reserve: float = 0.15
    radius_step: float = 0.05
    min_web: float = 0.5
    end_gap: float = 10
    spacing: float = 25
    grid: int = 19
    max_vanes: int = 4
    exclude: tuple = ()

    def __post_init__(self):
        _numbers(getattr(self, f.name) for f in fields(self) if f.name != "exclude")
        if min(self.length, self.radius, self.waist, self.wavelength_nm, self.radius_step) < 1e-6:
            raise ValueError("Length, tube radius, waist, wavelength and rounding step must be positive")
        if not (0 < self.port_a <= self.radius and 0 < self.port_b <= self.radius):
            raise ValueError("Both visibility disks must fit inside the tube")
        if not 1e-12 <= self.clip_ppm < 1e6 or not 0 <= self.pointing_mrad <= 100:
            raise ValueError("Check clipping target and paraxial pointing range")
        if min(self.offset, self.thickness, self.radial_tol, self.decenter, self.axial_tol,
               self.reserve, self.min_web, self.end_gap, self.spacing) < 0:
            raise ValueError("Margins, tolerances, spacing and thickness cannot be negative")
        if self.axial_tol > self.thickness/2:
            raise ValueError("Axial tolerance must not exceed half the thickness")
        if pi*self.waist < 10*self.wavelength_nm*1e-6:
            raise ValueError("Beam divergence exceeds 0.1 rad. Check waist and wavelength")
        if (type(self.grid) is not int or type(self.max_vanes) is not int
                or not 1 <= self.grid <= 100 or not 1 <= self.max_vanes <= min(8, self.grid)):
            raise ValueError("Use 1–100 stations and 1–8 vanes within the grid count")
        if not isinstance(self.exclude, (tuple, list)):
            raise ValueError("Keep-outs must be a list of axial intervals")
        for pair in self.exclude:
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                raise ValueError("Keep-outs require [start, end] pairs")
            _numbers(pair)
            if not 0 <= pair[0] <= pair[1] <= self.length:
                raise ValueError("Keep-outs must lie within the tube")
        if max(self.envelope(0), self.envelope(self.length)) + self.reserve > self.radius:
            raise ValueError("Beam envelope plus reserve exceeds tube radius")

    @property
    def rayleigh(self):
        return pi*self.waist**2/(self.wavelength_nm*1e-6)

    @property
    def factor(self):
        return sqrt(-log(self.clip_ppm*1e-6)/2)

    @property
    def pad(self):
        return self.thickness/2 + self.axial_tol

    @property
    def radial(self):
        return self.radial_tol + self.decenter

    def width(self, z):
        return self.waist*hypot(1, (z-self.waist_z)/self.rayleigh)

    def walk(self, z):
        return self.offset + abs(z-self.pivot_z)*tan(self.pointing_mrad/1000)

    def envelope(self, z):
        return self.walk(z) + self.factor*self.width(z)

    def usable(self, z):
        lo, hi = z-self.pad, z+self.pad
        return (0 < lo and hi < self.length and lo >= self.end_gap
                and hi <= self.length-self.end_gap
                and all(hi < a or lo > b for a, b in self.exclude))

    def bore(self, z):
        """Minimum nominal radius rounded upward to the machining grid."""
        edge = max(self.envelope(z-self.pad), self.envelope(z+self.pad))
        return self.radius_step*ceil((edge+self.radial+self.reserve)/self.radius_step)


def aperture_loss_ppm(width, bore, shift=0.):
    """Single circular stop under a displaced, unperturbed Gaussian intensity."""
    _numbers([width, bore, shift])
    if width <= 0 or min(bore, shift) < 0:
        raise ValueError("Invalid Gaussian radius, stop radius or radial shift")
    if shift == 0:
        return 1e6*exp(-2*(bore/width)**2)
    return float(1e6*ncx2.sf((2*bore/width)**2, 2, (2*shift/width)**2))


def _thresholds(radius, port, rings, half):
    # At axial wall coordinate u, the line x(z) = R - s*(u-z) must
    # pass through every prior disk. Intersect the slope intervals
    # analytically. A finite bore is tested at both of its faces.
    history = [(0., port)]
    result = [0.]
    for z, bore in rings:
        edge = result[-1]
        for face in (z-half, z+half):
            for old_z, old_bore in history:
                edge = max(edge, face+(radius-bore)*(face-old_z)/(bore+old_bore))
            history.append((face, bore))
        result.append(edge)
    return result


def _visibility(d, layout, bounded):
    # Enclose every displaced bore by a concentric one. Retain only the
    # common axial core that all allowed axial translations must cover.
    half = d.thickness/2 - (d.axial_tol if bounded else 0)
    extra = d.radial if bounded else 0
    rings = [(z, a+extra) for z, a in layout]
    left = _thresholds(d.radius, d.port_a, rings, half)
    right = _thresholds(d.radius, d.port_b,
                        [(d.length-z, a) for z, a in reversed(rings)], half)
    gaps = [(lo, d.length-hi) for lo, hi in zip(left, reversed(right))]
    spans = [(lo, hi) for lo, hi in gaps if hi > lo]
    return (sum((hi-lo for lo, hi in spans), 0.), max(hi-lo for lo, hi in gaps), spans)


def _fits(d, bore):
    return bore+d.radial < d.radius and d.radius-bore-d.radial >= d.min_web-1e-12


def _separated(d, gap):
    return gap > 0 and gap >= max(d.spacing, 2*d.pad)-1e-12


def evaluate(d, layout):
    """Check a sorted list of (centre z, nominal bore radius) pairs."""
    rows = []
    if not isinstance(layout, (tuple, list)) or len(layout) > 100:
        raise ValueError("Limit manual layouts to 100 vanes")
    for i, (z, a) in enumerate(layout):
        _numbers([z, a])
        if not d.usable(z) or not _fits(d, a) or a <= d.radial:
            raise ValueError(f"Vane {i+1} violates end, keep-out, bore or web limits")
        if i and not _separated(d, z-layout[i-1][0]):
            raise ValueError("Check ordering, spacing or overlapping tolerance bands")
        ends = [z-d.pad, z+d.pad]
        margin = a-d.radial-max(d.envelope(t) for t in ends)
        # For k >= 0, walk(z) + k*w(z) is convex. A disk that fits
        # at both ends fits at every intermediate plane too.
        k = min((a-d.radial-d.walk(t))/d.width(t) for t in ends)
        bound = 1e6*exp(-2*max(k, 0.)**2)
        rows.append(dict(z=z, bore=a, diameter=2*a, margin=margin,
                         clip_bound_ppm=bound, width=d.width(z), required=d.bore(z)))
    nominal, _, nominal_spans = _visibility(d, layout, False)
    total, gap, spans = _visibility(d, layout, True)
    return dict(vanes=rows, nominal_mm=nominal, nominal_spans=nominal_spans,
                exposed_bound_mm=total, spans=spans, signed_gap_mm=gap,
                clearance_ok=all(r["margin"] >= d.reserve-1e-12 for r in rows))


def optimize(d, *, limit=150000):
    """Best feasible grid layout per count, including the unbaffled reference."""
    candidates = []
    for i in range(1, d.grid+1):
        z = d.length*i/(d.grid+1)
        if d.usable(z) and _fits(d, d.bore(z)):
            candidates.append((z, d.bore(z)))
    if sum(comb(len(candidates), k) for k in range(d.max_vanes+1)) > limit:
        raise ValueError("Too many combinations. Reduce grid or maximum vanes")
    frontier = []
    for k in range(d.max_vanes+1):
        best, chosen, count = None, None, 0
        for layout in combinations(candidates, k):
            if any(not _separated(d, b[0]-a[0]) for a, b in zip(layout, layout[1:])):
                continue
            count += 1
            total, gap, _ = _visibility(d, layout, True)
            if best is None or total < best[0]-1e-9 or (abs(total-best[0]) <= 1e-9 and gap < best[1]-1e-9):
                best, chosen = (total, gap), layout
        if not count:
            break
        frontier.append(dict(**evaluate(d, chosen), count=k, searched=count))
    return dict(design=asdict(d), candidate_count=len(candidates), frontier=frontier)


def run_case(data):
    """Read the same design and optional manual layout as the offline workbook."""
    if not isinstance(data, dict) or set(data)-{"design", "layout", "version"} or "design" not in data:
        raise ValueError("Expected a design object and optional layout")
    if data.get("version", 1) != 1 or not isinstance(data["design"], dict):
        raise ValueError("Unsupported design format")
    d = Design(**data["design"])
    if "layout" in data:
        return dict(design=asdict(d), result=evaluate(d, data["layout"]))
    return optimize(d)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true", help="Run the synthetic benchmark")
    source.add_argument("--case", type=Path, help="Local design JSON with optional layout")
    source.add_argument("--template", action="store_true", help="Print editable example JSON")
    args = parser.parse_args()
    try:
        if args.template:
            result = dict(version=1, design=asdict(Design()))
        elif args.demo:
            result = optimize(Design())
        else:
            result = run_case(json.loads(args.case.read_text(encoding="utf-8")))
        print(json.dumps(result, indent=2, allow_nan=False))
    except (OSError, ValueError, TypeError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
