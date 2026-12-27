"""Independent geometry and optical checks for the beam-tube model."""
import json
from dataclasses import replace
from math import exp, pi
import unittest

import numpy as np
from scipy.integrate import quad
from scipy.special import i0e

import beamtube as bt
import vaneplan


def sees(u, faces, R, port):
    # Independent reference: project every intermediate disk from the
    # wall onto the end plane. Check if these intervals intersect the port.
    lo, hi = -port, port
    for z, a in faces:
        if z < u:
            lo = max(lo, (-a*u-R*z)/(u-z))
            hi = min(hi, (a*u-R*z)/(u-z))
    return lo < hi


def visible(u, rings, d):
    h = d.thickness/2
    if any(abs(u-z) <= h for z, _ in rings):
        return False
    faces = [(z+dz, a) for z, a in rings for dz in [-h, h]]
    return (sees(u, faces, d.radius, d.port_a)
            and sees(d.length-u, [(d.length-z, a) for z, a in faces], d.radius, d.port_b))


class BeamTest(unittest.TestCase):
    def setUp(self):
        self.d = bt.Design()

    def test_rayleigh_and_units(self):
        d = self.d
        self.assertAlmostEqual(d.rayleigh, pi*2.2**2/.001064)
        self.assertAlmostEqual(d.width(d.waist_z+d.rayleigh), d.waist*2**.5)
        self.assertAlmostEqual(bt.aperture_loss_ppm(2, 2*d.factor), d.clip_ppm)

    def test_offset_integral(self):
        w, a, shift = 2., 4.2, .8
        def density(r):
            return 4*r/w**2*exp(-2*((r-shift)/w)**2)*i0e(4*r*shift/w**2)
        ref = quad(density, a, np.inf, epsabs=1e-14)[0]
        self.assertAlmostEqual(bt.aperture_loss_ppm(w, a, shift)/(ref*1e6), 1, places=10)

    def test_full_slab(self):
        d = replace(self.d, thickness=12., axial_tol=4., waist=.28, pivot_z=130, waist_z=220)
        for z in [80., 130., 250.]:
            a = d.bore(z)
            row = bt.evaluate(d, [(z, a)])["vanes"][0]
            self.assertLessEqual(row["clip_bound_ppm"], d.clip_ppm)
            for x in np.linspace(z-d.pad, z+d.pad, 51):
                loss = bt.aperture_loss_ppm(d.width(x), a-d.radial_tol, d.walk(x)+d.decenter)
                self.assertLessEqual(loss, row["clip_bound_ppm"]+1e-12)

    def test_interval_reference(self):
        rng = np.random.default_rng(42)
        for _ in range(35):
            d = replace(self.d, port_a=rng.uniform(.1,10), port_b=rng.uniform(.1,10))
            rings = list(zip([27., 101., 186., 277.], rng.uniform(.7,9.,4).tolist()))
            result = bt.evaluate(d, rings)
            for u in rng.uniform(0, d.length, 200):
                actual = any(a < u < b for a,b in result["nominal_spans"])
                self.assertEqual(actual, visible(u, rings, d))
            self.assertLessEqual(result["nominal_mm"], result["exposed_bound_mm"]+1e-9)

    def test_perturbations_contained(self):
        rng = np.random.default_rng(28)
        d = self.d
        rings = [(65., 7.), (187., 7.2), (266., 6.9)]
        conservative = bt.evaluate(d, rings)["spans"]
        for _ in range(20):
            perturbed = [(z+rng.uniform(-d.axial_tol, d.axial_tol),
                          a+rng.uniform(-d.radial, d.radial)) for z, a in rings]
            for u in rng.uniform(0, d.length, 250):
                if visible(u, perturbed, d):
                    self.assertTrue(any(a < u < b for a,b in conservative))

    def test_reciprocity(self):
        d = self.d
        a = bt.evaluate(d, [(50, 7), (150, 7.5), (260, 6.5)])
        b = bt.evaluate(replace(d, port_a=d.port_b, port_b=d.port_a),
                        [(60, 6.5), (170, 7.5), (270, 7)])
        self.assertAlmostEqual(a["exposed_bound_mm"], b["exposed_bound_mm"])

    def test_demo(self):
        rows = bt.optimize(self.d)["frontier"]
        np.testing.assert_allclose([r["exposed_bound_mm"] for r in rows],
                                   [320, 237.361409, 154.734873, 72.159873, 0], atol=1e-6)
        self.assertEqual([v["z"] for v in rows[-1]["vanes"]], [64,128,192,256])
        self.assertTrue(all(r["clearance_ok"] for r in rows))

    def test_ray_engine_interop(self):
        d = self.d
        z = [40., 160., 280.]
        rays = np.array([vaneplan.crossings(z, [[0,0,0],[9,0,160],[0,0,320]])])
        plans = vaneplan.optimize(z, rays, [1.], [d.bore(t) for t in z], max_vanes=1)
        self.assertEqual(plans[-1]["z_mm"], [160.])
        self.assertEqual(plans[-1]["residual"], 0)

    def test_bad_cases(self):
        for changes in (dict(radius=5), dict(clip_ppm=0), dict(waist=-1),
                        dict(port_a=15), dict(wavelength_nm=np.inf),
                        dict(axial_tol=.6), dict(exclude=[[20, 10]]), dict(grid=3)):
            with self.assertRaises(ValueError):
                replace(self.d, **changes)
        with self.assertRaises(ValueError):
            bt.optimize(self.d, limit=1)
        for layout in [[(3, 5)], [(100, 4), (120, 4)], [(80, 9.99)]]:
            with self.assertRaises(ValueError):
                bt.evaluate(self.d, layout)
        self.assertFalse(bt.evaluate(self.d, [(100, 5)])["clearance_ok"])

    def test_keepout_and_case(self):
        d = replace(self.d, exclude=[[79.4, 100]])
        self.assertFalse(d.usable(80))
        self.assertFalse(d.usable(100.5))
        self.assertTrue(d.usable(101))
        self.assertEqual(bt.optimize(replace(d, exclude=[[0, 320]]))["candidate_count"], 0)
        data = json.loads(json.dumps(dict(design=bt.asdict(d), layout=[[150, 7]])))
        self.assertTrue(bt.run_case(data)["result"]["clearance_ok"])

    def test_thin_stop_analytic(self):
        d = replace(self.d, axial_tol=0, thickness=0, port_a=5, port_b=5)
        # With one stop of radius 5 at z=160 the wall thresholds are at 240
        # from either end. The first and last 80 mm have a common sightline.
        self.assertAlmostEqual(bt.evaluate(d, [(160, 5)])["nominal_mm"], 160)
