from pathlib import Path
import unittest
import numpy as np
from vaneplan import tube, optimize, clear_radii, read_rays, residual


class TestPlan(unittest.TestCase):
    def test_science_envelope(self):
        z = np.arange(1., 201.)
        rng = np.random.default_rng(4)
        az = rng.uniform(0, 2*np.pi, (500, 2))
        edge = 12*np.exp(1j*az[:, :1])+np.tan(np.radians(2))*z*np.exp(1j*az[:, 1:])
        self.assertTrue(np.all(abs(edge) < clear_radii(z, 12, 2, .5)))

    def test_independent_vector_trace(self):
        # Trace intersections and reflect vectors explicitly in the transverse plane.
        z = np.arange(10., 201., 10.)
        r, w, theta = tube(z, n=80, seed=1)
        rng = np.random.default_rng(1)
        rho, phi = 12*np.sqrt(rng.random(80)), 2*np.pi*rng.random(80)
        for i in range(len(r)):
            pos = rho[i]*np.array([np.cos(phi[i]), np.sin(phi[i])])
            direction = np.array([1., 0.])
            traveled, hits = 0., 0
            for j, distance in enumerate(z*np.tan(np.radians(theta[i]))):
                while True:
                    dot = pos @ direction
                    step = -dot + np.sqrt(dot**2 + 30**2-pos@pos)
                    if traveled+step > distance:
                        break
                    pos += step*direction
                    normal = pos/30
                    direction -= 2*(direction@normal)*normal
                    traveled += step
                    hits += 1
                self.assertAlmostEqual(r[i, j], np.linalg.norm(pos+(distance-traveled)*direction))
            self.assertAlmostEqual(w[i], .6**hits/80)

    def test_overlap(self):
        z, r, w = read_rays(Path(__file__).with_name("rays.csv"))
        b = clear_radii(z, 12, 2, .5)
        rows = optimize(z, r, w, b)
        self.assertAlmostEqual(rows[1]["residual"], .3)
        self.assertAlmostEqual(rows[2]["residual"], .1)
        self.assertEqual(rows[2]["indices"], [1, 2])

    def test_separation(self):
        rows = optimize([1, 2, 4], [[4, 0, 0], [0, 4, 0]], [4, 2], [1]*3,
                        max_vanes=3, spacing_mm=3)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[2]["indices"], [0, 2])
        self.assertAlmostEqual(rows[2]["residual"], 1/3)

    def test_edge(self):
        self.assertEqual(residual([[3]], [1], [3], [0]), 0)
        self.assertEqual(residual([[3]], [1], [3], []), 1)

    def test_invalid(self):
        for weight in (0, -1, np.inf, np.nan):
            with self.assertRaises(ValueError):
                residual([[1]], [weight], [1], [0])
        with self.assertRaises(ValueError):
            optimize([1, 2], [[1, 1]], [1], [1, 1], limit=2)
        with self.assertRaises(ValueError):
            clear_radii([3, 1], 12, 3)

    def test_holdout(self):
        z = np.arange(10., 200., 10.)
        r, w, _ = tube(z)
        b = clear_radii(z, 12, 2, .5)
        best = optimize(z, r, w, b, spacing_mm=25)[-1]
        rv, wv, _ = tube(z, seed=91)
        self.assertLess(residual(rv, wv, b, best["indices"]), .1)

    def test_return_path(self):
        from vaneplan import crossings
        # The second pass at z=1 is farther out. At z=0 a coplanar segment
        # reaches radius 5. No segment ever visits z=3.
        points = [[0, 0, 0], [0, 0, 2], [4, 0, 0], [4, 3, 0]]
        np.testing.assert_allclose(crossings([0, 1, 2, 3], points), [5, 2, 0, 0])

    def test_convert(self):
        from tempfile import TemporaryDirectory
        from vaneplan import convert_paths
        with TemporaryDirectory() as d:
            output = Path(d)/"crossings.csv"
            convert_paths(Path(__file__).with_name("paths.csv"), output, [20, 60, 100, 140])
            for actual, expected in zip(read_rays(output), read_rays(Path(__file__).with_name("rays.csv"))):
                np.testing.assert_allclose(actual, expected)
