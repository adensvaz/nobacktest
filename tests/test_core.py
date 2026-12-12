import json
import shutil
import tempfile
import unittest
from pathlib import Path

from nobacktest import engine, ledger, report
from nobacktest.account import Account, Rules, clean_weights
from nobacktest.agents import parse_reply, REGISTRY

ROOT = Path(__file__).resolve().parents[1]


def mkt(**prices):
    return {
        c: {"price": p, "funding_hourly": 0.0, "open_interest_usd": 1e9,
            "volume_24h_usd": 1e9, "ret_1h": 0.0, "ret_24h": 0.01, "ret_7d": 0.05,
            "vol_24h": 0.02}
        for c, p in prices.items()
    }


class AccountTest(unittest.TestCase):
    def test_long_pnl_and_fees(self):
        rules = Rules()
        acct = Account.new(rules)
        acct.mark(mkt(BTC=100.0), 0.0, rules)
        acct.rebalance({"BTC": 1.0}, mkt(BTC=100.0), rules)
        cost = 10_000 * (rules.taker_fee + rules.slippage)
        self.assertAlmostEqual(acct.equity, 10_000 - cost)
        self.assertAlmostEqual(acct.positions["BTC"], 100.0)
        acct.mark(mkt(BTC=110.0), 3600.0, rules)
        self.assertAlmostEqual(acct.equity, 10_000 - cost + 100.0 * 10.0)

    def test_short_gains_when_price_falls(self):
        rules = Rules()
        acct = Account.new(rules)
        acct.rebalance({"ETH": -0.5}, mkt(ETH=50.0), rules)
        before = acct.equity
        acct.mark(mkt(ETH=45.0), 3600.0, rules)
        self.assertAlmostEqual(acct.equity - before, 100.0 * 5.0)

    def test_funding_long_pays_positive_rate(self):
        rules = Rules()
        acct = Account.new(rules)
        market = mkt(BTC=100.0)
        acct.mark(market, 1000.0, rules)
        acct.rebalance({"BTC": 1.0}, market, rules)
        before = acct.equity
        market["BTC"]["funding_hourly"] = 0.0001
        acct.mark(market, 1000.0 + 2 * 3600, rules)
        self.assertAlmostEqual(before - acct.equity, 100.0 * 100.0 * 0.0001 * 2)
        self.assertLess(acct.funding, 0)

    def test_exposure_cap_and_bad_input(self):
        rules = Rules()
        got = clean_weights({"BTC": 5, "ETH": -5, "SOL": 1, "FAKE": 1, "XRP": "x"},
                            mkt(BTC=1, ETH=1, SOL=1, XRP=1), rules)
        self.assertNotIn("FAKE", got)
        self.assertNotIn("XRP", got)
        self.assertAlmostEqual(sum(abs(w) for w in got.values()), rules.max_gross)

    def test_band_stops_small_trades(self):
        rules = Rules()
        acct = Account.new(rules)
        acct.rebalance({"BTC": 0.5}, mkt(BTC=100.0), rules)
        trades = acct.trades
        acct.rebalance({"BTC": 0.51}, mkt(BTC=100.0), rules)
        self.assertEqual(acct.trades, trades)

    def test_drawdown(self):
        rules = Rules()
        acct = Account.new(rules)
        acct.rebalance({"BTC": 1.0}, mkt(BTC=100.0), rules)
        acct.mark(mkt(BTC=80.0), 3600.0, rules)
        self.assertGreater(acct.max_drawdown, 0.19)


class LedgerTest(unittest.TestCase):
    def test_chain_detects_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "l.jsonl"
            for i in range(4):
                ledger.append(path, {"n": i})
            self.assertTrue(ledger.verify(path)[0])
            lines = path.read_text().splitlines()
            row = json.loads(lines[1])
            row["n"] = 99
            lines[1] = json.dumps(row, sort_keys=True, separators=(",", ":"))
            path.write_text("\n".join(lines) + "\n")
            self.assertFalse(ledger.verify(path)[0])


class AgentTest(unittest.TestCase):
    def test_parse_reply(self):
        w, why = parse_reply('Sure!\n```json\n{"weights": {"btc": 0.5, "ETH": -0.25}, "reason": "trend"}\n```')
        self.assertEqual(w, {"BTC": 0.5, "ETH": -0.25})
        self.assertEqual(why, "trend")
        with self.assertRaises(ValueError):
            parse_reply("I think you should buy bitcoin.")
        with self.assertRaises(ValueError):
            parse_reply('{"weights": {"BTC": "lots"}}')

    def test_coin_flip_is_reproducible(self):
        obs = mkt(BTC=1, ETH=1, SOL=1, XRP=1)
        state = {"agent": "coin-flip", "tick_hour": 500_000}
        self.assertEqual(REGISTRY["coin_flip"](obs, state, {}), REGISTRY["coin_flip"](obs, state, {}))


class EngineTest(unittest.TestCase):
    def test_ticks_write_ledger_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copy(ROOT / "agents.toml", root / "agents.toml")
            (root / "README.md").write_text(f"x\n{report.START}\n{report.END}\ny\n")
            prices = [100.0, 104.0, 99.0]
            for i, p in enumerate(prices):
                engine.tick(root, now=1_800_000_000 + i * 4 * 3600,
                            observe=lambda u, p=p: mkt(BTC=p, ETH=p / 2, SOL=p / 4))
            self.assertTrue(ledger.verify(root / engine.DECISIONS)[0])
            self.assertTrue(ledger.verify(root / engine.EQUITY)[0])
            data = report.write(root)
            ids = [r["id"] for r in data["rows"]]
            self.assertIn("hodl-btc", ids)
            self.assertNotIn("claude-sonnet", ids)  # no key, so it has not joined
            cash = next(r for r in data["rows"] if r["id"] == "cash")
            self.assertEqual(cash["equity"], 10_000.0)
            hodl = next(r for r in data["rows"] if r["id"] == "hodl-btc")
            rules = Rules()
            expect = 10_000 - 10_000 * (rules.taker_fee + rules.slippage) + 100.0 * (99.0 - 100.0)
            self.assertAlmostEqual(hodl["equity"], round(expect, 2))
            self.assertIn("Buy and hold BTC", (root / "README.md").read_text())
            self.assertTrue((root / "docs" / "index.html").exists())


if __name__ == "__main__":
    unittest.main()
