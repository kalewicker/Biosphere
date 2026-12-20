"""E09 fixed schedule, learning-state replay and independent held-out accounting."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from engines.neural import study
from engines.neural.model import initial, split

WORKER = Path(sys.argv.pop(1)).resolve()


class Learning(unittest.TestCase):
    def test_forward_update(self):
        state = initial(901, "developmental")
        state["sensors"] = list(range(12))
        for unit in state["units"]:
            unit["weight"] = 1
        # Cue 0011 gives +,+,-,-. Zero readout predicts +, negative feedback corrects it.
        job = {"state": state, "cues": [3], "feedback": [-1]}
        result = study.execute([job], WORKER)[0]
        self.assertEqual(result["actions"], [1])
        units = result["state"]["units"]
        self.assertEqual([u["weight"] for u in units], [0, 0, 2, 2])
        self.assertEqual([u["usage"] for u in units], [1] * 4)
        frozen = result["state"]
        evaluation = study.execute([{"state": frozen, "cues": [3, 12, 3]}], WORKER)[0]
        self.assertEqual(evaluation, {"state": frozen, "actions": [-1, 1, -1]})
        for invalid in (dict(job, feedback=[0]), dict(job, cues=[4096]), dict(job, feedback=[])):
            proc = subprocess.run(
                [WORKER], input=json.dumps([invalid]), text=True, capture_output=True, check=False
            )
            self.assertEqual(proc.returncode, 2)

    def test_deck(self):
        data = split()
        self.assertEqual(len(set().union(*data.values())), 672)
        for name, cues in data.items():
            for i in range(0, len(cues), 32):
                self.assertEqual(sorted(x % 32 for x in cues[i : i + 32]), list(range(32)))
            if name.startswith("test"):
                self.assertEqual(len(cues), 256)
                self.assertRaises(
                    ValueError, study.train, study.founders(), cues[:64], name[-1], WORKER
                )

    def test_schedule(self):
        with TemporaryDirectory() as temp:
            root = Path(temp) / "learning"
            result = study.run(root, WORKER)
            self.assertEqual(result, study.load(ROOT / "benchmarks/receipts/e09-cpu.json"))
            self.assertEqual(study.verify(root), result)
            self.assertRaises(ValueError, study.run, root, WORKER)
            checkpoint = study.load(root / "checkpoint.json")
            suffix = study.replay(checkpoint, WORKER)
            states = study.load(root / "states.json")
            self.assertEqual(study.states(suffix["after_B"]), states["after_B"])
            self.assertEqual(len(checkpoint["states"]), 40)
            for key in ("usage", "weight", "id"):
                altered = study.load(root / "checkpoint.json")
                altered["states"][0]["units"][0][key] += 1
                self.assertRaises(ValueError, study.replay, altered, WORKER)
            checkpoint["states"][0]["episode"] = 41
            self.assertRaises(ValueError, study.replay, checkpoint, WORKER)
            points = study.load(root / "founders.json")
            predictions = study.load(root / "predictions.json")
            deck = study.load(root / "splits.json")
            for i, row in enumerate(points):
                base = states["initial"][i]
                arm = base["arm"]
                trained = states["after_B"][i]
                self.assertEqual(trained["work"], 512 if arm == "static4" else 768)
                self.assertEqual(len(trained["units"]), 4 if arm == "static4" else 6)
                if arm in ("developmental", "random_prune"):
                    self.assertEqual(len(checkpoint["states"][i]["units"]), 8)
                if arm == "frozen6":
                    self.assertEqual(base["units"], trained["units"])
                    self.assertEqual(row["scores"]["initial"], row["scores"]["after_B"])
                removed = min(trained["units"], key=lambda u: (-abs(u["weight"]), u["id"]))
                self.assertEqual(
                    states["lesion"][i]["units"], [u for u in trained["units"] if u != removed]
                )
                self.assertEqual(row["sham_work"] - row["repair_work"], 32)
                for phase, answers in predictions.items():
                    # Direct popcount majority, independently of study.targets.
                    self.assertEqual(len(answers[i]), 512)
                    for task, offset, mask in (("A", 0, 7), ("B", 256, 28)):
                        correct = sum(
                            (answers[i][offset + j] == 1) == ((cue & mask).bit_count() >= 2)
                            for j, cue in enumerate(deck[f"test_{task}"])
                        )
                        self.assertEqual(correct, row["scores"][phase][task])
            predictions["after_B"][0][0] *= -1
            (root / "predictions.json").write_text(json.dumps(predictions))
            self.assertRaises(ValueError, study.verify, root)


if __name__ == "__main__":
    unittest.main()
