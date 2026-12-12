"""Buy the dip. A community style agent, and the template for yours.

Copy this file, change the logic, add four lines to agents.toml, open a pull request.

obs    what every agent sees. One entry per coin:
       price, ret_1h, ret_24h, ret_7d, vol_24h, funding_hourly, volume_24h_usd
state  your account: equity, start_equity, weights (your current positions)
cfg    your own entry from agents.toml, so you can add settings there

Return target weights and one sentence saying why.
A weight is a fraction of equity. 0.5 is long half the account. -0.5 is short.
"""


def decide(obs, state, cfg):
    drop = float(cfg.get("drop", -0.05))
    dips = [c for c, row in obs.items() if (row["ret_24h"] or 0) <= drop]
    if not dips:
        return {}, "Nothing fell 5 percent in a day. Waiting in cash."
    size = min(1.0 / len(dips), 0.5)
    return {c: size for c in dips}, "Buying every coin that fell 5 percent in a day."
