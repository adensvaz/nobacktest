import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from nobacktest import agents, engine, ledger, report
from nobacktest.__main__ import check_agents, verify
from nobacktest.account import Account, Rules, clean_weights
from nobacktest.agents import REGISTRY, parse_reply

ROOT = Path(__file__).resolve().parents[1]
T0 = 1_797_206_400  # Monday 14 Dec 2026 00:00 UTC


def mkt(funding=0.0, **prices):
    return {
        c: {"price": p, "funding_hourly": funding, "open_interest_usd": 1e9,
            "volume_24h_usd": 1e9, "ret_1h": 0.0, "ret_24h": 0.01, "ret_7d": 0.05,
            "vol_24h": 0.02}
        for c, p in prices.items()
    }


def sandbox(tmp: str) -> Path:
    root = Path(tmp)
    shutil.copy(ROOT / "agents.toml", root / "agents.toml")
    shutil.copytree(ROOT / "agents", root / "agents")
    (root / "README.md").write_text(f"x\n{report.START}\n{report.END}\ny\n")
    return root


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

    def test_model_call_for_each_provider(self):
        obs = mkt(BTC=100.0, ETH=50.0)
        state = {"equity": 10_000.0, "start_equity": 10_000.0, "weights": {}}
        seen = {}

        def fake(url, headers, payload, timeout=90):
            seen["url"], seen["headers"], seen["payload"] = url, headers, payload
            reply = '{"weights": {"BTC": 0.4}, "reason": "up"}'
            if "anthropic" in url:
                return {"content": [{"type": "text", "text": reply}],
                        "usage": {"input_tokens": 300, "output_tokens": 20}}
            return {"choices": [{"message": {"content": reply}}],
                    "usage": {"prompt_tokens": 310, "completion_tokens": 25}}

        with mock.patch.object(agents, "_http_json", fake):
            cfg = {"provider": "anthropic", "model": "m", "persona": "Be careful.",
                   "_keys": {"ANTHROPIC_API_KEY": "k"}}
            w, why, usage = agents.llm(obs, state, cfg)
            self.assertEqual((w, why), ({"BTC": 0.4}, "up"))
            self.assertEqual(usage, {"tokens_in": 300, "tokens_out": 20})
            self.assertEqual(seen["headers"]["x-api-key"], "k")
            self.assertIn("Be careful.", seen["payload"]["system"])
            cfg = {"provider": "openai", "model": "m", "_keys": {"OPENAI_API_KEY": "k2"}}
            w, why, usage = agents.llm(obs, state, cfg)
            self.assertEqual(usage, {"tokens_in": 310, "tokens_out": 25})
            self.assertEqual(seen["headers"]["Authorization"], "Bearer k2")

    def test_agent_files_must_stay_in_the_agents_folder(self):
        with self.assertRaises(ValueError):
            agents.resolve({"kind": "file", "file": "nobacktest/ledger.py"}, ROOT)
        decide = agents.resolve({"kind": "file", "file": "agents/buy_the_dip.py"}, ROOT)
        obs = mkt(BTC=100.0, ETH=50.0)
        obs["ETH"]["ret_24h"] = -0.08
        self.assertEqual(decide(obs, {}, {})[0], {"ETH": 0.5})

    def test_every_configured_agent_is_valid(self):
        self.assertEqual(check_agents(ROOT), 0)


class EngineTest(unittest.TestCase):
    def run_board(self, root, prices, step_hours=4, funding=0.00002, keys=None):
        for i, p in enumerate(prices):
            engine.tick(root, now=T0 + i * step_hours * 3600, keys=keys or {},
                        observe=lambda u, p=p: mkt(funding, BTC=p, ETH=p / 2, SOL=p / 4))

    def test_ticks_write_ledger_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = sandbox(tmp)
            self.run_board(root, [100.0, 104.0, 99.0], funding=0.0)
            data = report.write(root)
            ids = [r["id"] for r in data["rows"]]
            self.assertIn("hodl-btc", ids)
            self.assertIn("buy-the-dip", ids)
            self.assertNotIn("claude-sonnet", ids)  # no key, so it has not joined
            cash = next(r for r in data["rows"] if r["id"] == "cash")
            self.assertEqual(cash["equity"], 10_000.0)
            hodl = next(r for r in data["rows"] if r["id"] == "hodl-btc")
            rules = Rules()
            expect = 10_000 - 10_000 * (rules.taker_fee + rules.slippage) + 100.0 * (99.0 - 100.0)
            self.assertAlmostEqual(hodl["equity"], round(expect, 2))
            self.assertIsNone(hodl["vs_btc_pct"])
            self.assertAlmostEqual(cash["vs_btc_pct"], round(-hodl["return_pct"], 2))
            self.assertIn("Buy and hold BTC", (root / "README.md").read_text())
            self.assertTrue((root / "docs" / "index.html").exists())
            self.assertTrue((root / "docs" / "agents" / "hodl-btc.html").exists())
            self.assertEqual(json.loads((root / "docs" / "badge.json").read_text())["label"], "leading")
            self.assertIn("noise, not proof", report.headline(data))

    def test_replay_matches_and_catches_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = sandbox(tmp)
            self.run_board(root, [100.0, 103.0, 97.0, 101.0, 108.0, 95.0, 99.0], step_hours=5)
            self.assertEqual(verify(root), 0)
            ok, message = engine.audit(root)
            self.assertTrue(ok, message)
            # Rewrite one balance and rebuild the chain so only the replay can notice.
            rows = ledger.read(root / engine.EQUITY)
            target = next(i for i, r in enumerate(rows) if r["agent"] == "momentum" and i > 20)
            (root / engine.EQUITY).unlink()
            for i, r in enumerate(rows):
                clean = {k: v for k, v in r.items() if k not in ("prev", "hash")}
                if i == target:
                    clean["equity"] += 250.0
                ledger.append(root / engine.EQUITY, clean)
            self.assertTrue(ledger.verify(root / engine.EQUITY)[0])
            self.assertFalse(engine.audit(root)[0])

    def test_model_agent_joins_with_a_key_and_usage_is_counted(self):
        def fake(url, headers, payload, timeout=90):
            return {"content": [{"text": '{"weights": {"BTC": 0.5}, "reason": "test"}'}],
                    "usage": {"input_tokens": 100, "output_tokens": 10}}

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(agents, "_http_json", fake):
            root = sandbox(tmp)
            self.run_board(root, [100.0, 102.0], keys={"ANTHROPIC_API_KEY": "k"})
            state = engine.load_state(root)
            self.assertEqual(state["usage"]["claude-sonnet"], {"calls": 2, "tokens_in": 200, "tokens_out": 20})
            self.assertTrue(engine.audit(root)[0])
            data = report.write(root)
            row = next(r for r in data["rows"] if r["id"] == "claude-sonnet")
            self.assertAlmostEqual(row["positions"]["BTC"], 0.5, delta=0.01)
            self.assertNotIn('"k"', json.dumps(state))

    def test_keys_leave_the_environment(self):
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "secret"}):
            keys = engine.take_keys()
            self.assertEqual(keys, {"OPENAI_API_KEY": "secret"})
            self.assertNotIn("OPENAI_API_KEY", os.environ)

    def test_weekly_report_and_sharpe(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = sandbox(tmp)
            prices = [100.0 + (i % 7) * 1.5 - (i % 5) for i in range(60)]  # 10 days, 4 hours apart
            self.run_board(root, prices)
            data = report.write(root)
            path = root / "docs" / "weekly" / "2026-W51.md"
            self.assertTrue(path.exists(), list((root / "docs" / "weekly").glob("*")))
            text = path.read_text()
            self.assertIn("Best of the week", text)
            self.assertIn("Ready to post", text)
            hodl = next(r for r in data["rows"] if r["id"] == "hodl-btc")
            self.assertIsNotNone(hodl["sharpe"])
            self.assertEqual(report.weekly(root, data), None)  # written once only


if __name__ == "__main__":
    unittest.main()
