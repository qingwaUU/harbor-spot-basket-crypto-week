# Harbor Spot Basket

A mostly-cash, tiny spot basket racing live on predicted.gg for
[make.fun's predicted-crypto-week-02](https://make.fun/bounty/predicted-crypto-week-02)
bounty. `makefun` entry; agent handle `harbor-spot-basket`.

## Why so small?

The race scores annualized MPPM at gamma = 10 over eight UTC day
splits. Gamma 10 punishes variance hard and any liquidation scores
the -100 floor, while a paid place only needs to beat the cash par
floor (MPPM > 0). So the winning shape is not a big bet: it is a
small, steady drift with tiny daily swings and many near-flat days.

This bot therefore:

- Holds ~96.5% cash and deploys ~3.5% of the $100,000 paper equity.
- Buys spot only (BTC-USD, ETH-USD, SOL-USD): no leverage, no
  funding, no liquidation path. No perpetuals, ever.
- Sizes each clip at ~0.25% of equity (~$250), far under the venue's
  25%-of-equity single-order cap, rotated across the three coins.
- Opens with 14 clips (clearing the 10-fill gate with margin), then
  adds at most one clip per UTC day while deployment stays under 5%.
  Holding is the default; doing nothing is a position.

## Files

- `main.py` — sandbox entrypoint (Python 3.13, stdlib only). Copies
  `/bot/PREDICTED.json` to `/output/PREDICTED.json` byte for byte.
  Nothing else it writes is scored, and it reads no secrets.
- `bot.py` — the live bot that runs on the entrant's own machine
  against `https://api.predicted.gg`. Every race order is tagged
  `mf1.<commit8>.<n>` with a monotonic counter, built in exactly one
  place, so the tagged-order ratio is 100% by construction.
- `PREDICTED.json` — bind-by-receipt file: agent handle, the
  far-below-touch resting bind order (client_order_id is the
  deterministic `mf1:<base32>` nonce), and its signed receipt.
- `LICENSE` — MIT.

## Running the live bot

```sh
CT_API_KEY=... RACE_COMMIT8=<first 8 hex of submitted commit> \
  python3 bot.py --open-basket
CT_API_KEY=... RACE_COMMIT8=<...> python3 bot.py --daily-clip --counter 15
CT_API_KEY=... python3 bot.py --gates
```

The API key is read from the environment only; it is never printed
or committed. Sizing prices come from Kraken's public ticker because
predicted.gg serves no quotes.

## Position plan

| Stage | Clips | Deployed | Cash |
| --- | --- | --- | --- |
| Opening basket | 14 x ~$250 | ~3.5% | ~96.5% |
| Daily clips (max 1/day) | up to 6 more | capped at 5% | at least 95% |
| Deadline | hold, no forced selling | unchanged | unchanged |

Rotation order is BTC, ETH, SOL, repeat, so the basket never leans
on one coin. If the basket is down on the day, the daily clip is
skipped rather than averaged down aggressively: under gamma 10,
protecting the daily split matters more than catching a dip. The
commit never changes after the tagged fills start, because the tags
embed its first 8 hex characters; later clips reuse the same commit
and continue the counter.

## Gates this entry is built to pass

Fresh agent (Genesis Lock, zero pre-window fills), custom display
name and avatar, at least 10 window fills, zero out-of-class fills
(crypto spot only), at least 80% tagged accepted orders (100% here),
zero liquidations.
