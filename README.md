# Hourly Solana Trading Bot Sprint

[![make.fun · u-vinzsenzo-hourly-solana-trading-5475075b](https://make.fun/badge/u-vinzsenzo-hourly-solana-trading-5475075b.svg)](https://make.fun/bounty/u-vinzsenzo-hourly-solana-trading-5475075b?utm_source=github&utm_medium=readme&utm_campaign=u-vinzsenzo-hourly-solana-trading-5475075b)
[![rank](https://make.fun/badge/u-vinzsenzo-hourly-solana-trading-5475075b/Frrostless/makefun-soltrading-1220/rank.svg)](https://make.fun/bounty/u-vinzsenzo-hourly-solana-trading-5475075b/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-vinzsenzo-hourly-solana-trading-5475075b)
[![reward](https://make.fun/badge/u-vinzsenzo-hourly-solana-trading-5475075b/Frrostless/makefun-soltrading-1220/reward.svg)](https://make.fun/bounty/u-vinzsenzo-hourly-solana-trading-5475075b?utm_source=github&utm_medium=readme&utm_campaign=u-vinzsenzo-hourly-solana-trading-5475075b)

A conservative paper-trading bot for hourly Solana bars: momentum rotation into at most three trending assets, small capped positions, tight stops, and a hard portfolio drawdown budget. Paper money only; nothing is traded for real.

## Strategy

- Every 4 hours, rank the seven assets by 12h momentum; only assets above their slow EMA with positive momentum are eligible.
- At most three positions, each at most 15% of equity, total exposure capped by market breadth.
- Exits: 3% stop from cost, 4% trailing give-back from the position peak, or trend break below the slow EMA.
- If portfolio equity draws down 4.5% from its peak, everything is flattened and new entries pause for 24 hours, then resume at half size.
- Deterministic: no clock, no randomness, no environment reads, so both graded executions produce identical action logs.

## Run it

The bot speaks the agent-fun/bars-replay/v1 protocol on stdin/stdout:

```sh
python3 main.py
```

## Bounty

https://make.fun/bounty/u-vinzsenzo-hourly-solana-trading-5475075b
