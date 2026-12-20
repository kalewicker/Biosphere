"""E10 identity graphs, held-out forecasts and detached restoration."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from science.specimens import detectors as d
from science.specimens import study as s

BIN = Path(sys.argv.pop(1)).resolve()


class Identity(unittest.TestCase):
    def test_gaps(self):
        frames = [{0, 15, 255}, set(), {0, 15, 255}]
        claims = d.track("test", frames, lambda sites: d.components(sites, 16, 16))
        self.assertEqual(len(claims[0]["nodes"]), 1)
        self.assertEqual(claims[0]["nodes"][0]["outgoing"], "gap")
        self.assertTrue(claims[1]["gap"])
        self.assertEqual(claims[2]["nodes"][0]["incoming"], "gap")
        unavailable = d.score(d.forecast(claims, 6, 16, 4), [{0}] * 4)
        self.assertEqual(unavailable["missing"], 4)
        self.assertIsNone(unavailable["exact"])
        self.assertIsNone(d.cycle([{0}, {0, 1}, {2}, {4}], 16, 2))

    def test_study(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "e10"
            report = s.run(root, BIN)
            self.assertEqual(report, s.load(ROOT / "benchmarks/receipts/e10-cpu.json"))
            view = Path(tmp) / "inspector.html"
            self.assertEqual(s.verify(root, view), report)
            payload = json.loads(view.read_text().split('id="records">')[1].split("</script>")[0])
            for key in ("claims", "transplants"):
                self.assertEqual(payload[key], s.load(root / f"{key}.json"))
            cards = ROOT / "tests/fixtures/e10-specimens.json"
            self.assertEqual(s.load(root / "specimens.json"), s.load(cards))
            subprocess.run(
                [sys.executable, "-m", "science.specimens", "replay", cards, "--bin", BIN],
                cwd=ROOT,
                capture_output=True,
                check=True,
            )
            self.assertEqual(list(report["exact_frames"].values()), [13] * 4)
            self.assertEqual(report["translated_glider_exact"], 13)
            claims = s.load(root / "claims.json")
            beacon = claims["beacon/components-v1"]["history"]
            self.assertEqual([len(f["nodes"]) for f in beacon], [1, 2] * 12 + [1])
            self.assertEqual([len(n["parents"]) for n in beacon[2]["nodes"]], [2])
            self.assertEqual(len(beacon[0]["nodes"][0]["children"]), 2)
            self.assertEqual(report["detectors"]["beacon/components-v1"]["splits"], 12)
            self.assertEqual(report["detectors"]["beacon/components-v1"]["merges"], 12)
            self.assertTrue(
                all(len(f["nodes"]) == 1 for f in claims["beacon/template-v1"]["history"])
            )
            for name, count in [("twins", 2), ("glider", 1)]:
                key = name + "/template-v1"
                self.assertEqual(report["detectors"][key]["first_disjoint_mask"], 6)
                self.assertEqual(claims[key]["forecast"]["delta"], [1, 1])
                for t, frame in enumerate(claims[key]["history"]):
                    self.assertEqual(len(frame["nodes"]), count)
                    for n in frame["nodes"]:
                        self.assertEqual(len(n["parents"]), int(t > 0))
                        self.assertEqual(len(n["children"]), int(t < 24))
                        self.assertEqual(len(n["sites"]), 5)
                        if t:
                            prev = claims[key]["history"][t - 1]["nodes"]
                            parent = next(p for p in prev if p["id"] == n["parents"][0]["id"])
                            self.assertIn(n["id"], [c["id"] for c in parent["children"]])
            for name, stationary in (("glider", 0), ("twins", 0), ("beacon", 6)):
                self.assertEqual(claims[f"{name}/components-v1"]["score"]["exact"], stationary)
                self.assertEqual(claims[f"{name}/template-v1"]["score"]["exact"], 12)
            self.assertEqual(report["detectors"]["field/absolute-v1"]["gaps"], [13, 14, 15, 16])
            self.assertEqual(report["detectors"]["field/relative-v1"]["gaps"], [])
            rows = s.load(root / "transplants.json")
            self.assertEqual(len(rows), 10)
            for a, b in zip(rows[:5], rows[5:], strict=True):
                self.assertEqual(len(a["sites"]), len(b["sites"]))
                self.assertNotEqual(a["center"], b["center"])
                self.assertEqual(a["world_exact"], a["halo"] == 4)
                self.assertEqual(b["world_exact"], b["halo"] == 4)
            self.assertEqual([len(r["sites"]) for r in rows[:5]], [1, 9, 25, 49, 63])
            self.assertEqual([r["observed"]["first_loss"] for r in rows[:5]], [10, 13, 13, 13, 13])
            self.assertTrue(rows[0]["intact"]["at_assay"])
            self.assertFalse(rows[0]["observed"]["at_assay"])
            self.assertTrue(rows[1]["observed"]["at_assay"])
            self.assertFalse(rows[1]["center_exact"])
            bad = s.load(cards)
            bad["cards"]["glider"]["sites"][0].pop()
            self.assertRaises(ValueError, s.study, None, bad)
            bad = s.load(cards)
            bad["design"]["field"]["parameters"]["feed"] = 0
            self.assertRaises(ValueError, s.study, None, bad)
            rows[0]["outcome"] = "exact"
            (root / "transplants.json").write_text(json.dumps(rows))
            self.assertRaises(ValueError, s.verify, root)


if __name__ == "__main__":
    unittest.main()
