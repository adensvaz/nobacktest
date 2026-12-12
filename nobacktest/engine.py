"""One tick: look at the live market, let every agent decide, write it down."""

from __future__ import annotations

import json
import time
import tomllib
from datetime import datetime, timezone
from pathlib import Path

from . import ledger, market
from .account import Account, Rules, clean_weights
from .agents import REGISTRY, llm_available

DECISIONS = "ledger/decisions.jsonl"
EQUITY = "ledger/equity.jsonl"
STATE = "ledger/state.json"


def load_config(root: Path) -> dict:
    with (root / "agents.toml").open("rb") as fh:
        return tomllib.load(fh)


def load_state(root: Path) -> dict:
    path = root / STATE
    if path.exists():
        return json.loads(path.read_text())
    return {"accounts": {}, "last_decision": {}, "started": {}}


def save_state(root: Path, state: dict) -> None:
    path = root / STATE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n")


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def tick(root: Path, now: float | None = None, observe=market.observe) -> dict:
    cfg = load_config(root)
    rules = Rules(**cfg.get("rules", {}))
    state = load_state(root)
    ts = float(now if now is not None else time.time())
    obs = observe(cfg["universe"])
    if not obs:
        raise RuntimeError("no market data, tick skipped")
    prices = {c: m["price"] for c, m in obs.items()}
    summary = {"ts": iso(ts), "agents": 0, "decisions": 0, "errors": 0}

    for spec in cfg["agent"]:
        agent_id, kind = spec["id"], spec["kind"]
        if kind == "llm" and not llm_available(spec):
            continue  # waits until its key is configured, then starts fresh
        acct = (
            Account.from_dict(state["accounts"][agent_id])
            if agent_id in state["accounts"]
            else Account.new(rules)
        )
        state["started"].setdefault(agent_id, ts)
        acct.mark(obs, ts, rules)

        every = float(spec.get("every_hours", 1)) * 3600
        if ts - state["last_decision"].get(agent_id, 0) >= every - 300:
            view = {
                "agent": agent_id,
                "tick_hour": int(ts // 3600),
                "equity": acct.equity,
                "start_equity": rules.start_equity,
                "weights": {c: round(w, 3) for c, w in acct.weights(prices).items()},
            }
            weights, reason, error, fills = None, "", None, []
            try:
                weights, reason = REGISTRY[kind](obs, view, spec)
                weights = clean_weights(weights, obs, rules)
                fills = acct.rebalance(weights, obs, rules)
            except Exception as exc:  # a failed agent holds its positions
                error = f"{type(exc).__name__}: {exc}"[:200]
                summary["errors"] += 1
            ledger.append(
                root / DECISIONS,
                {
                    "ts": iso(ts),
                    "agent": agent_id,
                    "kind": kind,
                    "model": spec.get("model"),
                    "weights": None if weights is None else {c: round(w, 4) for c, w in weights.items()},
                    "reason": reason,
                    "error": error,
                    "fills": fills,
                    "prices": prices,
                },
            )
            state["last_decision"][agent_id] = ts
            summary["decisions"] += 1

        ledger.append(
            root / EQUITY, {"ts": iso(ts), "agent": agent_id, "equity": round(acct.equity, 2)}
        )
        state["accounts"][agent_id] = acct.to_dict()
        summary["agents"] += 1

    save_state(root, state)
    return summary
