"""Hourly Solana paper-trading bot, v1 baseline: capped momentum rotation.

Paper money only, on the agent-fun/bars-replay/v1 protocol. Conservative by
design: at most three positions, each at most 15% of equity, a 3% stop from
cost, a 4% trailing give-back exit, and a trend-break exit. Deterministic:
no clock, no randomness, no environment reads.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

MAX_POSITIONS = 3
MAX_WEIGHT = 0.15
TOTAL_EXPOSURE = 0.45
STOP_RATIO = 0.97
TRAIL_GIVEBACK = 0.04
REBALANCE_EVERY = 4
SLIPPAGE_BPS = 200

closes = {}
ema_slow = {}
peak_value = {}
cooldown_until = {}
orders_sent = 0


def _price(state, bar):
    scale = state.symbols[bar["symbol"]]["price_scale"]
    return int(bar["c"]) / (10 ** scale)


def _update_history(state, batch):
    for bar in batch["bars"]:
        sym = bar["symbol"]
        px = _price(state, bar)
        hist = closes.setdefault(sym, [])
        hist.append(px)
        if len(hist) > 240:
            del hist[:-240]
        if sym in ema_slow:
            ema_slow[sym] += (px - ema_slow[sym]) * (2.0 / 37.0)
        else:
            ema_slow[sym] = px


def _ret(sym, bars):
    hist = closes.get(sym, [])
    if len(hist) <= bars:
        return None
    return hist[-1] / hist[-1 - bars] - 1.0


def _exits(state):
    orders = []
    for sym, held in sorted(state.positions.items()):
        value = state.value(sym, held.qty)
        if value <= 0 or held.cost <= 0:
            continue
        peak_value[sym] = max(peak_value.get(sym, value), value)
        ratio = value / held.cost
        trend_broken = closes.get(sym) and closes[sym][-1] < ema_slow.get(sym, 0) * 0.995
        if ratio <= STOP_RATIO or value <= peak_value[sym] * (1.0 - TRAIL_GIVEBACK) or trend_broken:
            orders.append(
                {"side": "sell", "symbol": sym, "qty": held.qty, "max_slippage_bps": SLIPPAGE_BPS}
            )
            cooldown_until[sym] = state.seq + REBALANCE_EVERY
            peak_value.pop(sym, None)
    return orders


def _entries(state):
    if state.seq % REBALANCE_EVERY != 0:
        return []
    held = set(state.positions)
    room = MAX_POSITIONS - len(held)
    if room <= 0:
        return []
    scored = []
    for sym in sorted(closes):
        if sym in held or state.seq < cooldown_until.get(sym, -1):
            continue
        mom = _ret(sym, 12)
        if mom is None or mom <= 0:
            continue
        if closes[sym][-1] <= ema_slow.get(sym, 0):
            continue
        scored.append((mom, sym))
    scored.sort(reverse=True)
    picks = [sym for _, sym in scored[:room]]
    if not picks:
        return []
    exposure = sum(state.value(s, h.qty) for s, h in state.positions.items())
    budget = int(state.equity * TOTAL_EXPOSURE) - exposure
    orders = []
    for sym in picks:
        notional = min(int(state.equity * MAX_WEIGHT), budget // len(picks), state.cash)
        notional = min(notional, state.weight_room(sym))
        if notional < 1_000_000:
            continue
        orders.append(
            {
                "side": "buy",
                "symbol": sym,
                "notional_quote_units": notional,
                "max_slippage_bps": SLIPPAGE_BPS,
            }
        )
    return orders


def on_batch(state, batch):
    global orders_sent
    _update_history(state, batch)
    if state.warming_up:
        return []
    orders = _exits(state)
    if not orders:
        orders = _entries(state)
    orders_sent += len(orders)
    return orders


if __name__ == "__main__":
    makefun_bars.run(on_batch)
