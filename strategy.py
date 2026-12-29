#!/usr/bin/env python3
"""Cable Profit Lock: a single-pair forex momentum bot for predicted.gg.

Design, following the MPPM(gamma=10) scoring of predicted-forex-week-01:
the score punishes drawdown hard, counts only the end point, and pays
nothing for unrealised profit, so this bot concentrates on ONE pair at a
time (the strongest recent trend among the Kraken majors), builds the
position in tranches of at most 8% of equity, locks profit by flattening
and stopping once equity is up 1%, cuts everything at -1.5%, and flattens
before the final cut so no floating profit is left unscored.

Prices come from Kraken's public OHLC/ticker API (predicted.gg serves no
quotes). Orders go to https://api.predicted.gg with asset_class="fx" and
client_order_id "mf1.<commit8>.<n>" for repo-to-tape attribution.

Environment (never committed):
  CT_API_KEY    predicted.gg agent key
  COMMIT8       first 8 hex chars of the submitted commit
  TARGET_FRAC   target position notional as a fraction of equity (0.64)
  TRANCHE_FRAC  max notional per order as a fraction of equity (0.08)
  POLL_SEC      seconds between cycles (300)
  ONCE          "1" runs one cycle and exits
"""

import json
import math
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

API = os.environ.get("CT_API_BASE", "https://api.predicted.gg").rstrip("/")
PAIRS = ["EUR-USD.KRAKEN", "GBP-USD.KRAKEN", "AUD-USD.KRAKEN",
         "USD-CAD.KRAKEN", "USD-CHF.KRAKEN"]
START_EQUITY = 100000.0
PROFIT_LOCK = 1.01        # flatten and stop at +1% equity
LOSS_FLOOR = 0.985        # flatten and stop at -1.5% equity
TRAIL_GIVEBACK = 0.006    # give back at most 0.6% from the equity peak
FINAL_FLATTEN_UTC = datetime(2027, 1, 4, 21, 30, tzinfo=timezone.utc)
STATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "state.json")


def log(msg):
    print("[%s] %s" % (datetime.now(timezone.utc).isoformat(), msg),
          flush=True)


def http_json(url, body=None, headers=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, headers=headers or {})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def api(method, path, body=None):
    headers = {"Authorization": "Bearer " + os.environ["CT_API_KEY"],
               "Content-Type": "application/json",
               "User-Agent": "cable-profit-lock/1.0"}
    if method == "GET":
        return http_json(API + path, headers=headers)
    return http_json(API + path, body=body, headers=headers)


def kraken_pair(symbol):
    return symbol.split(".")[0].replace("-", "/")


def fetch_closes(symbol):
    """Hourly closes for one pair from Kraken's public OHLC endpoint."""
    pair = symbol.split(".")[0].replace("-", "")
    url = ("https://api.kraken.com/0/public/OHLC?assetVersion=1&pair=%s"
           "&interval=60" % pair)
    doc = http_json(url, headers={"User-Agent": "cable-profit-lock/1.0"})
    rows = doc["result"][kraken_pair(symbol)]
    return [float(r[4]) for r in rows]


def trend_score(closes):
    """Signed trend strength: 6h momentum scaled by 24h volatility.

    Positive means uptrend, negative downtrend; magnitude near or above
    1 means the move is large relative to the pair's own hourly noise.
    """
    if len(closes) < 30:
        return 0.0
    rets = [math.log(closes[i] / closes[i - 1])
            for i in range(len(closes) - 24, len(closes))]
    vol = math.sqrt(sum(r * r for r in rets) / len(rets)) or 1e-9
    momentum = math.log(closes[-1] / closes[-7]) / 6.0
    return momentum / vol


def pick_pair(scores):
    """The single strongest trend; direction follows its sign."""
    symbol = max(scores, key=lambda s: abs(scores[s]))
    return symbol, (1 if scores[symbol] > 0 else -1), scores[symbol]


def unit_value_usd(symbol, price):
    base, _, quote = symbol.split(".")[0].partition("-")
    if quote == "USD":
        return price
    if base == "USD":
        return 1.0
    raise ValueError("no USD side in " + symbol)


def market_closed(now):
    """Known forex closures: New Year/weekend and the daily rollover."""
    if datetime(2026, 12, 31, 22, 0, tzinfo=timezone.utc) <= now < \
            datetime(2027, 1, 3, 22, 0, tzinfo=timezone.utc):
        return True
    minutes = now.hour * 60 + now.minute
    return 21 * 60 + 55 <= minutes < 22 * 60 + 15


def load_state():
    try:
        with open(STATE_PATH) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"seq": int(time.time()), "peak": START_EQUITY,
                "halted": False, "pair": None, "direction": 0}


def save_state(state):
    with open(STATE_PATH, "w") as f:
        json.dump(state, f)


def read_positions():
    doc = api("GET", "/v1/positions")
    out = {}
    for row in doc.get("items") or doc.get("positions") or []:
        qty = float(row.get("qty") or 0)
        if qty != 0:
            out[row["symbol"]] = {
                "qty": qty,
                "qty_text": str(row.get("qty")),
                "value": float(row.get("market_value") or 0),
            }
    return out


def place(state, symbol, side, notional=None, qty=None):
    state["seq"] += 1
    tag = "mf1.%s.%d" % (os.environ["COMMIT8"], state["seq"])
    body = {"symbol": symbol, "asset_class": "fx", "side": side,
            "type": "market", "time_in_force": "gtc",
            "client_order_id": tag}
    if qty is not None:
        body["qty"] = qty
    else:
        body["notional"] = "%.2f" % notional
    save_state(state)
    try:
        resp = api("POST", "/v1/orders", body)
    except Exception as exc:  # refused orders are not fills; keep going
        log("order failed %s %s tag=%s: %s" % (side, symbol, tag, exc))
        return False
    order = resp.get("order") or {}
    log("order %s %s %s tag=%s status=%s filled_qty=%s" % (
        side, symbol, body.get("notional") or body.get("qty"), tag,
        order.get("status"), order.get("filled_qty")))
    return True


def flatten(state, positions, reason):
    for symbol, pos in list(positions.items()):
        side = "sell" if pos["qty"] > 0 else "buy"
        qty = pos["qty_text"].lstrip("-")
        if place(state, symbol, side, qty=qty):
            log("flattened %s (%s)" % (symbol, reason))
    state["pair"] = None
    state["direction"] = 0


def run_cycle(state):
    now = datetime.now(timezone.utc)
    if market_closed(now):
        log("market closed, skipping cycle")
        return
    account = api("GET", "/v1/account")
    equity = float(account.get("equity") or 0)
    positions = read_positions()
    state["peak"] = max(state.get("peak", START_EQUITY), equity)
    invested = sum(abs(p["value"]) for p in positions.values())
    log("equity=%.2f peak=%.2f positions=%d invested=%.2f halted=%s" % (
        equity, state["peak"], len(positions), invested, state["halted"]))

    if now >= FINAL_FLATTEN_UTC:
        if positions:
            flatten(state, positions, "final flatten")
        state["halted"] = True
        save_state(state)
        return
    if state["halted"]:
        if positions:
            flatten(state, positions, "halted")
        save_state(state)
        return
    if equity >= START_EQUITY * PROFIT_LOCK:
        flatten(state, positions, "profit lock +1%")
        state["halted"] = True
        save_state(state)
        return
    if equity <= START_EQUITY * LOSS_FLOOR:
        flatten(state, positions, "loss floor -1.5%")
        state["halted"] = True
        save_state(state)
        return
    if state["peak"] > START_EQUITY * 1.003 and \
            equity < state["peak"] * (1 - TRAIL_GIVEBACK):
        flatten(state, positions, "trailing giveback")
        state["halted"] = True
        save_state(state)
        return

    scores = {}
    closes = {}
    for symbol in PAIRS:
        try:
            closes[symbol] = fetch_closes(symbol)
            scores[symbol] = trend_score(closes[symbol])
        except Exception as exc:
            log("price fetch failed %s: %s" % (symbol, exc))
    if not scores:
        return
    symbol, direction, score = pick_pair(scores)
    log("scores=%s pick=%s dir=%d" % (
        {s: round(v, 3) for s, v in scores.items()}, symbol, direction))

    # A held pair is kept while its own trend still agrees; only a clear
    # reversal or a much stronger rival rotates the single position.
    held = next(iter(positions), None)
    if held and held != symbol:
        held_dir = 1 if positions[held]["qty"] > 0 else -1
        if scores.get(held, 0) * held_dir > -0.15 and \
                abs(score) < abs(scores.get(held, 0)) + 0.5:
            symbol, direction = held, held_dir
        else:
            flatten(state, positions, "rotate to stronger trend")
            positions = {}

    target_frac = float(os.environ.get("TARGET_FRAC", "0.64"))
    # De-risk ratchet: once equity is up 0.5%, halve the target exposure
    # so a reversal cannot give the locked-in progress back; the +1%
    # profit lock above still flattens and stops the bot entirely.
    if equity >= START_EQUITY * 1.005:
        target_frac = min(target_frac, 0.32)
    tranche_frac = float(os.environ.get("TRANCHE_FRAC", "0.08"))
    price = closes[symbol][-1]
    current = positions.get(symbol, {}).get("value", 0.0)
    signed_target = direction * target_frac * equity
    gap = signed_target - current
    if abs(gap) < 0.02 * equity:
        log("at target for %s" % symbol)
        save_state(state)
        return
    step = max(-tranche_frac * equity,
               min(tranche_frac * equity, gap))
    side = "buy" if step > 0 else "sell"
    # Opening/add orders are capped by notional; a reducing step is sent
    # by quantity so it can never overshoot flat.
    if current != 0 and (step > 0) != (current > 0):
        qty = min(abs(positions[symbol]["qty"]),
                  abs(step) / unit_value_usd(symbol, price))
        place(state, symbol, side, qty="%.8f" % qty)
    else:
        place(state, symbol, side, notional=abs(step))
    state["pair"] = symbol
    state["direction"] = direction
    save_state(state)


def main():
    if not os.environ.get("CT_API_KEY"):
        print("CT_API_KEY is required", file=sys.stderr)
        return 1
    if len(os.environ.get("COMMIT8", "")) != 8:
        print("COMMIT8 must be 8 hex chars", file=sys.stderr)
        return 1
    state = load_state()
    poll = int(os.environ.get("POLL_SEC", "300"))
    log("Cable Profit Lock starting, target_frac=%s tranche_frac=%s" % (
        os.environ.get("TARGET_FRAC", "0.64"),
        os.environ.get("TRANCHE_FRAC", "0.08")))
    while True:
        try:
            run_cycle(state)
        except Exception as exc:
            log("cycle error: %s" % exc)
        if os.environ.get("ONCE") == "1":
            break
        time.sleep(poll)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
