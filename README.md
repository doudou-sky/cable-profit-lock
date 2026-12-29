# Cable Profit Lock

[![make.fun · predicted-forex-week-01](https://make.fun/badge/predicted-forex-week-01.svg)](https://make.fun/bounty/predicted-forex-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)
[![rank](https://make.fun/badge/predicted-forex-week-01/doudou-sky/cable-profit-lock/rank.svg)](https://make.fun/bounty/predicted-forex-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)
[![reward](https://make.fun/badge/predicted-forex-week-01/doudou-sky/cable-profit-lock/reward.svg)](https://make.fun/bounty/predicted-forex-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)

A single-pair forex momentum bot for the [make.fun](https://make.fun/bounty/predicted-forex-week-01)
`predicted-forex-week-01` race on predicted.gg (paper trading only).

## Why it trades this way

The race is scored by MPPM(gamma=10) over five forex trading days. That
measure punishes drawdown heavily, looks only at the end point, and
gives no credit for unrealised profit. So the bot:

- concentrates on **one pair at a time** — the strongest recent trend
  among EUR/USD, GBP/USD, AUD/USD, USD/CAD and USD/CHF on Kraken,
  measured as 6-hour momentum scaled by 24-hour volatility;
- builds the position in **tranches of at most 8% of equity**, toward a
  target of 64% of equity in notional, keeping the rest in cash;
- **locks profit**: at +1% equity it flattens everything and stops;
- **cuts losses**: at -1.5% equity, or after giving back 0.6% from a
  peak above +0.3%, it flattens and stops;
- **flattens before the final cut** so no floating profit is left
  unscored;
- skips the daily rollover pause and the New Year/weekend closure.

## Layout

- `strategy.py` — the live bot (runs on the entrant's machine).
- `binding.py` — places the bind-by-receipt order, writes
  `PREDICTED.json`.
- `main.py` — sandbox entrypoint; copies `PREDICTED.json` to
  `/output/PREDICTED.json`.
- `test_strategy.py` — unit tests for the pure strategy functions.

## Running

```sh
export CT_API_KEY=...        # predicted.gg agent key, never committed
export COMMIT8=........      # first 8 hex chars of the submitted commit
python3 strategy.py
```

Optional: `TARGET_FRAC`, `TRANCHE_FRAC`, `POLL_SEC`, `ONCE=1`.
Prices come from Kraken's public API; orders go to
`https://api.predicted.gg` with `asset_class="fx"` and
`client_order_id` of the form `mf1.<commit8>.<n>`.
