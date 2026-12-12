"""Command line: python -m nobacktest [tick | report | verify | check-agents]"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import engine, ledger, report
from .account import Rules, clean_weights
from .agents import resolve


def sample_market(universe: list[str]) -> dict:
    """A fixed, fake market used only to test that agents return valid answers."""
    out = {}
    for i, coin in enumerate(universe):
        out[coin] = {
            "price": 100.0 * (i + 1), "funding_hourly": 0.00001 * (i - 3),
            "open_interest_usd": 1e9, "volume_24h_usd": 1e9,
            "ret_1h": 0.001 * (i - 2), "ret_24h": 0.01 * (i - 4), "ret_7d": 0.03 * (i - 3),
            "vol_24h": 0.02 + 0.002 * i,
        }
    return out


def check_agents(root: Path) -> int:
    """Run every non AI agent once on a fake market. No network, no keys."""
    cfg = engine.load_config(root)
    rules = Rules(**cfg.get("rules", {}))
    obs = sample_market(cfg["universe"])
    seen, bad = set(), 0
    for spec in cfg["agent"]:
        agent_id = spec["id"]
        if agent_id in seen:
            print(f"FAIL {agent_id}: this id is used twice")
            bad += 1
        seen.add(agent_id)
        if spec["kind"] == "llm":
            continue
        try:
            view = {"agent": agent_id, "tick_hour": 500_000, "equity": 10_000.0,
                    "start_equity": rules.start_equity, "weights": {}}
            result = resolve(spec, root)(json.loads(json.dumps(obs)), view, dict(spec))
            weights, reason = result[0], result[1]
            if not isinstance(weights, dict) or not isinstance(reason, str):
                raise TypeError("an agent must return (dict of weights, reason as text)")
            clean = clean_weights(weights, obs, rules)
            print(f"OK   {agent_id}: {len(clean)} positions")
        except Exception as exc:
            print(f"FAIL {agent_id}: {type(exc).__name__}: {exc}")
            bad += 1
    return 1 if bad else 0


def verify(root: Path) -> int:
    ok = True
    for name in (engine.TICKS, engine.DECISIONS, engine.EQUITY):
        good, message = ledger.verify(root / name)
        ok = ok and good
        print(f"{'OK  ' if good else 'FAIL'} {name}: {message}")
    good, message = engine.audit(root)
    print(f"{'OK  ' if good else 'FAIL'} replay: {message}")
    return 0 if ok and good else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="nobacktest")
    parser.add_argument("command", choices=["tick", "report", "verify", "check-agents"])
    parser.add_argument("--root", default=".", help="repository root")
    parser.add_argument("--repo", default="adensvaz/nobacktest")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()

    if args.command == "tick":
        print(json.dumps(engine.tick(root)))
        report.write(root, args.repo)
        return 0
    if args.command == "report":
        print(report.markdown_table(report.write(root, args.repo)))
        return 0
    if args.command == "check-agents":
        return check_agents(root)
    return verify(root)


if __name__ == "__main__":
    sys.exit(main())
