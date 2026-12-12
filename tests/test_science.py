import random
import shutil
import tempfile
import unittest
from pathlib import Path

from nobacktest import engine, report, science
from nobacktest.agents import REGISTRY

ROOT = Path(__file__).resolve().parents[1]
T0 = 1_797_206_400


def mkt(funding=0.0, **prices):
    return {c: {"price": p, "funding_hourly": funding, "open_interest_usd": 1e9, "volume_24h_usd": 1e9,
                "ret_1h": 0.0, "ret_24h": 0.01, "ret_7d": 0.05, "vol_24h": 0.02} for c, p in prices.items()}


class EvidenceTest(unittest.TestCase):
    def test_no_edge_rarely_looks_like_proof(self):
        """Under the null, the evidence should reach 20 in at most 5 percent of histories."""
        rng = random.Random(11)
        for drift, fat in ((0.0, False), (-0.0005, False), (0.0, True)):
            crossed = 0
            paths = 1500
            for _ in range(paths):
                xs = []
                for _ in range(400):
                    x = rng.gauss(drift, 0.004)
                    if fat and rng.random() < 0.02:
                        x *= 8  # occasional violent hours, still zero mean
                    xs.append(x)
                if science.betting_evidence(xs)["peak"] >= 20:
                    crossed += 1
            self.assertLessEqual(crossed / paths, 0.05, (drift, fat, crossed))

    def test_a_real_edge_is_found(self):
        rng = random.Random(5)
        xs = [rng.gauss(0.002, 0.004) for _ in range(2000)]
        self.assertGreater(science.betting_evidence(xs)["e"], 20)
        flat = science.betting_evidence([0.0] * 500)
        self.assertEqual(flat["e"], 1.0)

    def test_bets_use_the_past_only(self):
        xs = [0.01, -0.02, 0.015, 0.03, -0.01, 0.02]
        a = science.betting_evidence(xs[:4])["e"]
        b = science.betting_evidence(xs)["e"]
        partial = science.betting_evidence(xs[:4] + [0.0, 0.0])["e"]
        self.assertEqual(a, partial)  # later data cannot change earlier wealth
        self.assertNotEqual(a, b)

    def test_violent_ticks_are_clipped_and_counted(self):
        out = science.betting_evidence([0.5, -0.9, 0.01])
        self.assertEqual(out["clipped"], 2)
        self.assertGreater(out["e"], 0)

    def test_discovery_control(self):
        self.assertEqual(science.e_bh({"a": 100, "b": 25, "c": 1, "d": 1}), {"a"})
        self.assertEqual(science.e_bh({"a": 100, "b": 45}), {"a", "b"})
        self.assertEqual(science.e_bh({"a": 19, "b": 3}), set())

    def test_days_to_proof(self):
        self.assertIsNone(science.days_to_proof(0.8, 30, 100))
        self.assertIsNone(science.days_to_proof(2.0, 3, 100))
        self.assertAlmostEqual(science.days_to_proof(10.0, 10, 100), 10.0)


class LuckTest(unittest.TestCase):
    def test_monkeys_are_reproducible(self):
        coins = ["BTC", "ETH", "SOL", "XRP"]
        a = science.monkey_weights(7, 123, coins)
        self.assertEqual(a, science.monkey_weights(7, 123, coins))
        self.assertEqual(len(a), 3)
        self.assertAlmostEqual(sum(abs(w) for w in a.values()), 1.0)
        self.assertNotEqual(a, science.monkey_weights(8, 123, coins))

    def test_cone_and_percentile(self):
        rng = random.Random(3)
        price, ticks = 100.0, []
        for i in range(60):
            price *= 1 + rng.gauss(0, 0.01)
            ticks.append({"ts": engine.iso(T0 + i * 3600),
                          "market": {"BTC": [price, 0.0], "ETH": [price / 2, 0.0], "SOL": [price / 3, 0.0]}})
        crowd = science.luck_cone(ticks, engine.parse_iso, {ticks[10]["ts"]}, n=60)
        self.assertEqual(len(crowd["cone"]), 60)
        for _, lo, mid, hi in crowd["cone"]:
            self.assertLessEqual(lo, mid)
            self.assertLessEqual(mid, hi)
        self.assertEqual(len(crowd["snapshots"][ticks[10]["ts"]]), 60)
        self.assertEqual(science.luck_percentile(9.0, None, crowd["final"], 10_000.0), 1.0)
        self.assertEqual(science.luck_percentile(-9.0, None, crowd["final"], 10_000.0), 0.0)
        again = science.luck_cone(ticks, engine.parse_iso, set(), n=60)
        self.assertEqual(crowd["final"], again["final"])


class DarwinTest(unittest.TestCase):
    def test_shares_follow_wealth(self):
        field = {"a": {"equity": 30_000.0, "weights": {"BTC": 1.0}},
                 "b": {"equity": 10_000.0, "weights": {"BTC": -1.0, "ETH": 0.5}}}
        mix, why = REGISTRY["darwin"]({}, {"field": field}, {})
        self.assertAlmostEqual(mix["BTC"], 0.75 * 1.0 + 0.25 * -1.0)
        self.assertAlmostEqual(mix["ETH"], 0.125)
        self.assertIn("a 75.0%", why)
        self.assertEqual(REGISTRY["darwin"]({}, {"field": {}}, {})[0], {})

    def test_board_with_evidence_luck_and_darwin(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copy(ROOT / "agents.toml", root / "agents.toml")
            shutil.copytree(ROOT / "agents", root / "agents")
            (root / "README.md").write_text(f"x\n{report.START}\n{report.END}\ny\n")
            rng = random.Random(9)
            p = 100.0
            for i in range(40):
                p *= 1 + rng.gauss(0.001, 0.01)
                engine.tick(root, now=T0 + i * 3600, keys={},
                            observe=lambda u, p=p: mkt(0.00001, BTC=p, ETH=p / 2, SOL=p / 4))
            self.assertTrue(engine.audit(root)[0])
            data = report.write(root)
            by_id = {r["id"]: r for r in data["rows"]}
            self.assertIn("darwin", by_id)
            self.assertGreater(by_id["darwin"]["trades"], 0)
            self.assertEqual(by_id["cash"]["evidence_vs_cash"], 1.0)
            self.assertEqual(by_id["hodl-btc"]["evidence_vs_btc"], 1.0)
            for r in data["rows"]:
                self.assertGreater(r["evidence"], 0)
                self.assertTrue(0 <= r["luck_pct"] <= 100)
                self.assertFalse(r["proven"])  # forty hours cannot prove anything
            self.assertEqual(data["monkeys"], science.MONKEYS)
            text = (root / "README.md").read_text()
            self.assertIn("Evidence", text)
            self.assertIn("no agent has statistical proof of skill yet", report.headline(data).lower())
            self.assertIn("polygon", (root / "docs" / "equity.svg").read_text())


if __name__ == "__main__":
    unittest.main()
