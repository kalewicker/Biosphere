"""E08 accounting audit using an independent scatter stencil and per-port sums."""

import json
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction as Q
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import itertools

from engines.coupled.ledger import Request, Transfer, commit, settle, spend
from engines.coupled.study import load, replay, verify


class Coupling(unittest.TestCase):
    def test_clear(self):
        requests = [Request(0, i, 0, 2) for i in range(2)]
        for width in (1, 2, 4):
            with ThreadPoolExecutor(width) as pool:
                for order in (requests, requests[::-1]):
                    field, stores, rows = settle([3], [0, 0], 2, order, pool)
                    self.assertEqual(field, (0,))
                    self.assertEqual(stores, (Q(3, 2), Q(3, 2)))
                    self.assertEqual(sum(field) + sum(stores) - 3, 0)
                    self.assertRaises(ValueError, spend, stores[0], 2)
        self.assertEqual(settle([0], [0, 0], 2, requests)[1], (0, 0))
        self.assertEqual(
            settle([2], [0, 0], 3, [requests[0], Request(0, 1, 0, 1)])[1], (Q(4, 3), Q(2, 3))
        )
        self.assertRaises(ValueError, settle, [3], [1, 0], 2, requests)
        self.assertRaises(ValueError, settle, [3], [0, 0], 5, requests * 2)
        for corrupt in (
            rows[:-1],
            rows + rows,
            [Transfer(requests[0], 2), Transfer(requests[1], 1)],
        ):
            self.assertRaises(ValueError, commit, [3], [0, 0], 2, requests, corrupt)

    def audit(self, arm, records, seen):
        self.assertEqual(len(records), 25)
        for t, (prev, row) in enumerate(itertools.pairwise(records), 1):
            state, old = row["state"], prev["state"]
            self.assertEqual(state["tick"], t)
            field = list(map(Q, old["field"]))
            credit = [Q(0)] * len(old["agents"])
            demand = [Q(0)] * 81
            rows = row["transfers"]
            self.assertEqual(len(rows), 0 if arm in ("no_transport", "empty") else 16)
            for r in rows:
                i, k = r["agent"], r["port"]
                self.assertIn(k, range(8))
                self.assertEqual(r["id"], f"{arm}/{t}/{i}/{k}")
                self.assertNotIn(r["id"], seen)
                seen.add(r["id"])
                a = old["agents"][i]
                dx, dy = [(-1, -1), (0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0)][k]
                cell = 39 + 2 * i + a["radius"] * (dx + 9 * dy)
                self.assertEqual(r["cell"], cell)
                amount = min(Q(a["command"]), (12 - Q(a["store"])) / 8)
                self.assertEqual(Q(r["requested"]), amount)
                demand[cell] += amount
            for r in rows:
                j = r["cell"]
                accepted = Q(r["accepted"])
                self.assertEqual(accepted * demand[j], Q(r["requested"]) * min(field[j], demand[j]))
                credit[r["agent"]] += accepted
            next_field = [Q(1, 16)] * 81
            for j, stock in enumerate(field):
                packet = max(0, stock - demand[j]) * Q(1, 16)
                y, x = divmod(j, 9)
                next_field[j] += 12 * packet
                for dest in (9 * y + (x + 1) % 9, 9 * y + (x - 1) % 9, (j + 9) % 81, (j - 9) % 81):
                    next_field[dest] += packet
            loss = sum(next_field) / 2 if t == 12 else 0
            if t == 12:
                next_field = [v / 2 for v in next_field]
            self.assertEqual(list(map(Q, state["field"])), next_field)
            processed = 0
            for i, agent in enumerate(state["agents"]):
                a = old["agents"][i]
                balance = Q(a["store"]) + credit[i]
                cost = min(2, int(balance)) if t % 2 == 0 else 0
                self.assertEqual(Q(agent["store"]), balance - cost)
                self.assertEqual(agent["tokens"], a["tokens"] + cost)
                radius = a["radius"]
                if arm != "frozen" and t % 4 == 0:
                    radius = 1 + int(a["tokens"] >= 4)
                self.assertEqual(agent["radius"], radius)
                if t % 3 or arm == "constant":
                    self.assertEqual(agent["command"], a["command"])
                else:
                    j = 1 - i if arm == "shuffled" else i
                    center = 39 + 2 * j
                    p = old["agents"][j]
                    local = sum(
                        field[center + p["radius"] * d] for d in [-10, -9, -8, -1, 1, 8, 9, 10]
                    )
                    self.assertEqual(
                        Q(agent["command"]),
                        Q(1, 4) if 2 * local - Q(p["store"]) >= 16 else Q(1, 16),
                    )
                processed += cost
            before = sum(field) + sum(Q(a["store"]) for a in old["agents"])
            after = sum(next_field) + sum(Q(a["store"]) for a in state["agents"])
            expected = {
                "before": before,
                "after": after,
                "processed": processed,
                "source": Q(81, 16),
                "transferred": sum(credit),
                "shock": loss,
                "residual": 0,
            }
            self.assertEqual({k: Q(v) for k, v in row["ledger"].items()}, expected)
            self.assertEqual(after - before, Q(81, 16) - loss - processed)

    def test_study(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "run"
            cli = [sys.executable, "-m", "engines.coupled"]
            subprocess.run([*cli, "run", path, "--width", "4"], cwd=ROOT, check=True)
            subprocess.run([*cli, "verify", path], cwd=ROOT, check=True)
            receipt = load(ROOT / "benchmarks/receipts/e08-cpu.json")
            self.assertEqual(load(path / "report.json"), receipt)
            runs = {arm: load(path / f"{arm}.json") for arm in receipt}
            seen = set()
            for arm, records in runs.items():
                self.audit(arm, records, seen)
            self.assertEqual(len(seen), 1536)
            for a, b in zip(runs["empty"], runs["no_transport"]):
                self.assertEqual(a["state"]["field"], b["state"]["field"])
            for arm in ("constant", "shuffled", "frozen", "no_transport"):
                self.assertGreater(Q(receipt[arm]["peak_field_l1"]), 0)
            bundle = ROOT / "tests/fixtures/e08-checkpoints.json"
            self.assertEqual(load(path / "checkpoints.json"), load(bundle))
            subprocess.run([*cli, "replay", bundle, "--width", "2"], cwd=ROOT, check=True)
            for key, value in [("tick", 13), ("agents", []), ("field", [])]:
                bad = load(bundle)
                bad["reference"]["state"][key] = value
                self.assertRaises(ValueError, replay, bad)
            bad = load(bundle)
            bad["reference"]["suffix_sha256"] = "0" * 64
            self.assertRaises(ValueError, replay, bad)
            runs["reference"][1]["transfers"][0]["accepted"] = "2"
            (path / "reference.json").write_text(json.dumps(runs["reference"]))
            self.assertRaises(ValueError, verify, path)


if __name__ == "__main__":
    unittest.main()
