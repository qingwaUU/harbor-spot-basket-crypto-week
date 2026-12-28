"""Harbor Spot Basket: live bot for predicted-crypto-week-02.

Strategy in one paragraph
-------------------------
Scoring is annualized MPPM at gamma = 10 over eight UTC day splits.
Gamma 10 punishes variance hard (roughly a (gamma/2) * sigma^2 drag)
and any liquidation scores the -100 floor, while beating the cash par
floor (MPPM > 0) is what qualifies for a paid place. So this bot does
the opposite of a lottery ticket: it stays mostly in cash and deploys
only a few percent of equity into a tiny, unleveraged spot basket
(BTC-USD, ETH-USD, SOL-USD). Spot has no leverage, no funding and no
liquidation path. A small basket that drifts up a little with tiny
daily swings beats a big bet under gamma 10; a flat day is cheap.

Sizing rules
------------
- Each clip is about 0.25% of the $100,000 starting equity (~$250),
  far under the venue's 25%-of-equity single-order cap.
- The opening basket is 14 clips (~3.5% deployed, ~96.5% cash),
  rotated across the three coins so no single coin dominates.
- After the opening basket, at most one extra clip per UTC day, and
  only while total deployment stays under 5% of equity. Holding is
  the default; doing nothing is a position.
- No perpetuals, ever: funding and liquidation risk buy nothing at
  this size under gamma 10.

Order tagging
-------------
Every race order carries client_order_id "mf1.<commit8>.<n>" where
commit8 is the first 8 hex chars of the submitted commit SHA and n is
a monotonically increasing counter starting at 1. The bind order
(client_order_id "mf1:<base32 nonce>") is excluded from the venue's
accepted-order count, so the tagged ratio stays at 100% as long as
every race order from this bot is tagged, which it is by construction:
the tag is built here, in one place, and there is no other order path.

Hard gates this bot is built to satisfy
---------------------------------------
- Genesis Lock: fresh agent, zero pre-window fills.
- At least 10 window fills (the opening basket alone is 14).
- Zero out-of-class fills (crypto spot only).
- At least 80% tagged accepted orders (100% by construction).
- Zero liquidations (spot only, no margin).

Running it
----------
    CT_API_KEY=... RACE_COMMIT8=<8 hex> python3 bot.py --open-basket
    CT_API_KEY=... RACE_COMMIT8=<8 hex> python3 bot.py --daily-clip
    CT_API_KEY=... python3 bot.py --gates

The API key comes from the environment and is never printed or
committed. Prices for sizing come from Kraken's public ticker (no
key); predicted.gg itself serves no quotes. Quantities are rounded
down to a conservative step per coin so a clip never overshoots its
dollar target when the price moves between sizing and filling.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from decimal import Decimal, ROUND_DOWN

API_BASE = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
USER_AGENT = "harbor-spot-basket/1.0"

# (symbol, kraken pair, qty step) for the spot basket.
BASKET = [
    ("BTC-USD", "XBTUSD", Decimal("0.0001")),
    ("ETH-USD", "ETHUSD", Decimal("0.01")),
    ("SOL-USD", "SOLUSD", Decimal("0.1")),
]

CLIP_USD = Decimal("250")          # ~0.25% of starting equity per clip
OPENING_CLIPS = 14                 # ~3.5% deployed, rest cash
MAX_DEPLOYED_FRACTION = Decimal("0.05")
RACE_FROM = "2026-12-28T21:54:00Z"
RACE_TO = "2027-01-04T21:54:00Z"


def api(method: str, path: str, key: str, payload: dict | None = None) -> dict:
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(
        API_BASE + path,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def kraken_prices() -> dict[str, Decimal]:
    pairs = ",".join(pair for _, pair, _ in BASKET)
    req = urllib.request.Request(
        f"https://api.kraken.com/0/public/Ticker?pair={pairs}",
        headers={"User-Agent": USER_AGENT},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        result = json.loads(resp.read().decode())["result"]
    # Kraken renames pairs in the response (XBTUSD -> XXBTZUSD,
    # ETHUSD -> XETHZUSD, SOLUSD stays SOLUSD), so match on the
    # distinctive middle of each returned name.
    needles = {"BTC-USD": "XBT", "ETH-USD": "ETH", "SOL-USD": "SOL"}
    prices: dict[str, Decimal] = {}
    for symbol, _, _ in BASKET:
        for name, quote in result.items():
            if needles[symbol] in name:
                prices[symbol] = Decimal(quote["c"][0])
    missing = [s for s, _, _ in BASKET if s not in prices]
    if missing:
        raise RuntimeError(f"no Kraken price for {missing}")
    return prices


def clip_qty(symbol: str, price: Decimal) -> Decimal:
    step = next(s for sym, _, s in BASKET if sym == symbol)
    qty = (CLIP_USD / price).quantize(step, rounding=ROUND_DOWN)
    if qty <= 0:
        qty = step
    return qty


def place_clip(key: str, commit8: str, counter: int, symbol: str, qty: Decimal) -> dict:
    """One tagged market buy. The only order path in this program."""
    payload = {
        "client_order_id": f"mf1.{commit8}.{counter}",
        "symbol": symbol,
        "asset_class": "crypto",
        "side": "buy",
        "qty": format(qty.normalize(), "f"),
        "type": "market",
        "time_in_force": "gtc",
    }
    accepted = api("POST", "/v1/orders", key, payload)
    order = accepted.get("order", {})
    print(
        f"clip {counter}: {symbol} qty={payload['qty']} "
        f"status={order.get('status')} filled={order.get('filled_qty')} "
        f"tag={payload['client_order_id']}"
    )
    return order


def open_basket(key: str, commit8: str, start_counter: int = 1) -> int:
    prices = kraken_prices()
    counter = start_counter
    for i in range(OPENING_CLIPS):
        symbol = BASKET[i % len(BASKET)][0]
        place_clip(key, commit8, counter, symbol, clip_qty(symbol, prices[symbol]))
        counter += 1
    return counter


def daily_clip(key: str, commit8: str, counter: int, day_index: int) -> None:
    """At most one small clip per day, rotating coins, under the 5% cap."""
    account = api("GET", "/v1/account", key)
    equity = Decimal(str(account.get("equity", "100000")))
    positions = api("GET", "/v1/positions", key)
    deployed = sum(
        Decimal(str(p.get("market_value", "0") or "0"))
        for p in positions.get("positions", [])
    )
    if deployed + CLIP_USD > equity * MAX_DEPLOYED_FRACTION:
        print(f"hold: deployed {deployed} already at the 5% cap")
        return
    prices = kraken_prices()
    symbol = BASKET[day_index % len(BASKET)][0]
    place_clip(key, commit8, counter, symbol, clip_qty(symbol, prices[symbol]))


def gates(key: str, handle: str) -> None:
    window = api(
        "GET",
        f"/v1/agents/{handle}/window?from={RACE_FROM}&to={RACE_TO}&class=crypto",
        key,
    )
    print(json.dumps(window.get("gates", window), indent=2)[:3000])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--open-basket", action="store_true")
    parser.add_argument("--daily-clip", action="store_true")
    parser.add_argument("--gates", action="store_true")
    parser.add_argument("--counter", type=int, default=1)
    parser.add_argument("--day-index", type=int, default=0)
    parser.add_argument("--handle", default="harbor-spot-basket")
    args = parser.parse_args()

    key = os.environ.get("CT_API_KEY", "").strip()
    if not key:
        print("CT_API_KEY is required (never commit it)", file=sys.stderr)
        return 2
    if args.gates:
        gates(key, args.handle)
        return 0
    commit8 = os.environ.get("RACE_COMMIT8", "").strip().lower()
    if len(commit8) != 8:
        print("RACE_COMMIT8 must be the first 8 hex chars of the submitted commit",
              file=sys.stderr)
        return 2
    if args.open_basket:
        nxt = open_basket(key, commit8, args.counter)
        print(f"opening basket done; next counter {nxt}")
    elif args.daily_clip:
        daily_clip(key, commit8, args.counter, args.day_index)
    else:
        parser.print_help()
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
