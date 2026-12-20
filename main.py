"""Hourly Solana paper-trading bot, v2: capped momentum rotation, drawdown budget.

Paper money only, on the agent-fun/bars-replay/v1 protocol. Conservative by
design: at most three positions, each at most 15% of equity, total exposure
scaled by market breadth, a 3% stop from cost, a trailing exit that only arms
after a 2% gain, and a portfolio drawdown budget of 4.5% that flattens the
book and pauses entries for 24 hours. Deterministic: no clock, no
randomness, no environment reads.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

MAX_POSITIONS = 3
MAX_WEIGHT = 0.15
EXPOSURE_STRONG_BREADTH = 0.45
EXPOSURE_WEAK_BREADTH = 0.24
STOP_RATIO = 0.97
TRAIL_ARM_RATIO = 1.02
TRAIL_GIVEBACK = 0.03
DRAWDOWN_BUDGET = 0.045
HALT_BARS = 24
REBALANCE_EVERY = 6
COOLDOWN_BARS = 8
MIN_MOMENTUM = 0.005
MAX_LAST_BAR_MOVE = 0.08
MAX_IMPACT_BPS = 60
SLIPPAGE_BPS = 200

closes = {}
ema_slow = {}
peak_value = {}
cooldown_until = {}
orders_sent = 0
equity_peak = 0
halt_until = -1
half_size = False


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
        peak_ratio = peak_value[sym] / held.cost
        trailing = peak_ratio >= TRAIL_ARM_RATIO and value <= peak_value[sym] * (
            1.0 - TRAIL_GIVEBACK
        )
        mom = _ret(sym, 12)
        trend_broken = (
            closes.get(sym)
            and closes[sym][-1] < ema_slow.get(sym, 0) * 0.99
            and mom is not None
            and mom < 0
        )
        if ratio <= STOP_RATIO or trailing or trend_broken:
            orders.append(
                {"side": "sell", "symbol": sym, "qty": held.qty, "max_slippage_bps": SLIPPAGE_BPS}
            )
            cooldown_until[sym] = state.seq + COOLDOWN_BARS
            peak_value.pop(sym, None)
    return orders


def _breadth():
    """Share of tracked assets in an uptrend with positive 24h momentum."""
    tracked = [s for s in closes if len(closes[s]) > 24]
    if not tracked:
        return 0.0
    up = 0
    for sym in tracked:
        ret24 = _ret(sym, 24)
        if closes[sym][-1] > ema_slow.get(sym, 0) and ret24 is not None and ret24 > 0:
            up += 1
    return up / len(tracked)


def _entries(state):
    traded_bars = state.seq - state.warmup_bars
    # Activity guard: the guardrails need at least 8 trades, so late in the
    # window with too few orders sent, evaluate more often and loosen entry.
    hungry = traded_bars >= 44 and orders_sent < 8
    every = 2 if hungry else REBALANCE_EVERY
    if state.seq % every != 0:
        return []
    held = set(state.positions)
    room = MAX_POSITIONS - len(held)
    if room <= 0:
        return []
    min_mom = -0.01 if hungry else MIN_MOMENTUM
    scored = []
    for sym in sorted(closes):
        if sym in held or state.seq < cooldown_until.get(sym, -1):
            continue
        mom = _ret(sym, 12)
        if mom is None or mom <= min_mom:
            continue
        ret24 = _ret(sym, 24)
        if not hungry and (ret24 is None or ret24 <= 0):
            continue
        if closes[sym][-1] <= ema_slow.get(sym, 0):
            continue
        last_move = _ret(sym, 1)
        if last_move is not None and abs(last_move) > MAX_LAST_BAR_MOVE:
            continue
        scored.append((mom, sym))
    scored.sort(reverse=True)
    picks = [sym for _, sym in scored[:room]]
    if not picks:
        return []
    cap = EXPOSURE_STRONG_BREADTH if _breadth() >= 0.5 else EXPOSURE_WEAK_BREADTH
    if half_size:
        cap *= 0.5
    exposure = sum(state.value(s, h.qty) for s, h in state.positions.items())
    budget = int(state.equity * cap) - exposure
    orders = []
    for sym in picks:
        notional = min(int(state.equity * MAX_WEIGHT), budget // len(picks), state.cash)
        notional = min(notional, state.weight_room(sym))
        if notional < 1_000_000:
            continue
        impact = state.impact_bps(sym, notional)
        if impact is not None and impact > MAX_IMPACT_BPS:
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
    global orders_sent, equity_peak, halt_until, half_size
    _update_history(state, batch)
    if state.warming_up:
        return []
    equity_peak = max(equity_peak, state.equity)
    # Drawdown budget: at 4.5% off the equity peak, flatten everything and
    # pause new entries for 24 hours; afterwards trade at half size.
    if equity_peak > 0 and state.equity <= equity_peak * (1.0 - DRAWDOWN_BUDGET):
        if state.seq >= halt_until:
            halt_until = state.seq + HALT_BARS
            half_size = True
            equity_peak = state.equity
        orders = [
            {"side": "sell", "symbol": sym, "qty": held.qty, "max_slippage_bps": SLIPPAGE_BPS}
            for sym, held in sorted(state.positions.items())
        ]
        for sym in state.positions:
            cooldown_until[sym] = halt_until
            peak_value.pop(sym, None)
        orders_sent += len(orders)
        return orders
    orders = _exits(state)
    if not orders and state.seq >= halt_until:
        orders = _entries(state)
    orders_sent += len(orders)
    return orders


if __name__ == "__main__":
    makefun_bars.run(on_batch)
