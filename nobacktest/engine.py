"""One tick: look at the live market, let every agent decide, write it down."""

from __future__ import annotations

import json
import os
import time
import tomllib
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from . import ledger, market
from .account import Account, Rules, clean_weights
from .agents import KEY_ENVS, llm_available, resolve

TICKS = "ledger/ticks.jsonl"
DECISIONS = "ledger/decisions.jsonl"
EQUITY = "ledger/equity.jsonl"
STATE = "ledger/state.json"


def load_config(root: Path) -> dict:
    with (root / "agents.toml").open("rb") as fh:
        return tomllib.load(fh)


def load_state(root: Path) -> dict:
    path = root / STATE
    state = json.loads(path.read_text()) if path.exists() else {}
    for key in ("accounts", "last_decision", "started", "usage"):
        state.setdefault(key, {})
    state.setdefault("rules", None)
    return state


def save_state(root: Path, state: dict) -> None:
    path = root / STATE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n")


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(text: str) -> float:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()


def take_keys() -> dict:
    """Move API keys out of the environment so agent code cannot read them there."""
    return {name: os.environ.pop(name) for name in list(KEY_ENVS) if os.environ.get(name)}


def tick(root: Path, now: float | None = None, observe=market.observe, keys: dict | None = None) -> dict:
    cfg = load_config(root)
    rules = Rules(**cfg.get("rules", {}))
    state = load_state(root)
    keys = take_keys() if keys is None else keys
    ts = float(int(now if now is not None else time.time()))  # whole seconds, so replays match
    obs = observe(cfg["universe"])
    if not obs:
        raise RuntimeError("no market data, tick skipped")
    prices = {c: m["price"] for c, m in obs.items()}
    summary = {"ts": iso(ts), "agents": 0, "decisions": 0, "errors": 0}

    # Raw market data for this tick. With it, anyone can replay the whole board.
    tick_row = {
        "ts": iso(ts),
        "market": {c: [m["price"], m["funding_hourly"]] for c, m in sorted(obs.items())},
    }
    if state["rules"] != asdict(rules):
        tick_row["rules"] = asdict(rules)
        state["rules"] = asdict(rules)
    ledger.append(root / TICKS, tick_row)

    # Agents that follow the field (kind "darwin") decide last, after everyone else has moved.
    ordered = [s for s in cfg["agent"] if s["kind"] != "darwin"] + [s for s in cfg["agent"] if s["kind"] == "darwin"]
    field: dict[str, dict] = {}
    for spec in ordered:
        agent_id, kind = spec["id"], spec["kind"]
        if kind == "llm" and not llm_available(spec, keys):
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
            if kind == "darwin":
                view["field"] = field
            weights, reason, error, fills, usage = None, "", None, [], None
            try:
                agent_cfg = dict(spec)
                if kind == "llm":
                    agent_cfg["_keys"] = keys  # only the built in model caller sees keys
                result = resolve(spec, root)(obs, view, agent_cfg)
                weights, reason = result[0], str(result[1])[:240]
                usage = result[2] if len(result) > 2 else None
                weights = {c: round(w, 4) for c, w in clean_weights(weights, obs, rules).items()}
                fills = acct.rebalance(weights, obs, rules)
            except Exception as exc:  # a failed agent holds its positions
                weights = None
                error = f"{type(exc).__name__}: {exc}"[:200]
                summary["errors"] += 1
            if usage:
                total = state["usage"].setdefault(agent_id, {"calls": 0, "tokens_in": 0, "tokens_out": 0})
                total["calls"] += 1
                total["tokens_in"] += int(usage.get("tokens_in", 0))
                total["tokens_out"] += int(usage.get("tokens_out", 0))
            ledger.append(
                root / DECISIONS,
                {
                    "ts": iso(ts),
                    "agent": agent_id,
                    "kind": kind,
                    "model": spec.get("model"),
                    "weights": weights,
                    "reason": reason,
                    "error": error,
                    "fills": fills,
                    "usage": usage,
                },
            )
            state["last_decision"][agent_id] = ts
            summary["decisions"] += 1

        ledger.append(
            root / EQUITY, {"ts": iso(ts), "agent": agent_id, "equity": round(acct.equity, 2)}
        )
        state["accounts"][agent_id] = acct.to_dict()
        if kind != "darwin":
            field[agent_id] = {"equity": acct.equity, "weights": acct.weights(prices)}
        summary["agents"] += 1

    save_state(root, state)
    return summary


def audit(root: Path) -> tuple[bool, str]:
    """Replay the whole board from raw ticks and decisions. Compare every equity figure."""
    rules = Rules()
    decisions = {(r["ts"], r["agent"]): r for r in ledger.read(root / DECISIONS)}
    recorded: dict[str, list] = {}
    for row in ledger.read(root / EQUITY):
        recorded.setdefault(row["ts"], []).append((row["agent"], row["equity"]))
    accounts: dict[str, Account] = {}
    checked = 0
    for tick_row in ledger.read(root / TICKS):
        if "rules" in tick_row:
            rules = Rules(**tick_row["rules"])
        ts = parse_iso(tick_row["ts"])
        mkt = {c: {"price": v[0], "funding_hourly": v[1]} for c, v in tick_row["market"].items()}
        for agent, equity in recorded.get(tick_row["ts"], []):
            acct = accounts.setdefault(agent, Account.new(rules))
            acct.mark(mkt, ts, rules)
            row = decisions.get((tick_row["ts"], agent))
            if row and row.get("weights") is not None:
                acct.rebalance(row["weights"], mkt, rules)
            if abs(round(acct.equity, 2) - equity) > 0.011:
                return False, (
                    f"{agent} at {tick_row['ts']}: ledger says {equity}, replay gives {acct.equity:.2f}"
                )
            checked += 1
    return True, f"{checked} equity figures recomputed from raw prices, all match"
