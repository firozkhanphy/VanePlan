"""Cross-check the self-contained GUI calculator with the Python package."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

import numpy as np
from beamtube import run_case


@unittest.skipUnless(shutil.which("node"), "Parity check requires Node.js 18+")
class TestWorkspace(unittest.TestCase):
    def test_browser_engine(self):
        cases = [
            {"design": {}},
            {"design": {"exclude": [[20, 42], [120, 140]], "waist_z": -25, "max_vanes": 3}},
            {"design": {"grid": 11, "waist": .3, "pivot_z": 215, "waist_z": 260}},
            {"design": {"radial_tol": 0, "thickness": 0, "axial_tol": 0, "port_b": 9.5}},
            {"design": {"decenter": .22}, "layout": [[25, 4], [150, 8]]},
            {"design": {"offset": 0, "pointing_mrad": 0}, "layout": []},
        ]
        source = Path(__file__).with_name("VanePlan.html").read_text(encoding="utf-8")
        engine = source.split('<script id="physics">')[1].split('</script>')[0]
        code = engine + "\nconst cases=" + json.dumps(cases) + """\n
        console.log(JSON.stringify(cases.map(c=>{
          const m=model(c.design);
          return c.layout ? m.evaluate(c.layout) : m.optimize();
        })))"""
        js = json.loads(subprocess.run(["node", "-"], input=code, text=True, capture_output=True,
                                       timeout=30, check=True).stdout)
        def compare(x, y):
            if isinstance(x, dict):
                self.assertEqual(set(x), set(y))
                for key in x:
                    compare(x[key], y[key])
            elif isinstance(x, (list, tuple)):
                self.assertEqual(len(x), len(y))
                for a, b in zip(x, y):
                    compare(a, b)
            else:
                np.testing.assert_allclose(x, y, rtol=1e-10, atol=1e-10)
        for case, actual in zip(cases, js):
            report = run_case(case)
            compare(report.get("result", report.get("frontier")), actual)
