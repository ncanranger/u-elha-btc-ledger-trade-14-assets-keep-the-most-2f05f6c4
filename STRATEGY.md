# Strategy — Breadth-Confirmed Trend Keeper

The final replays 288 future 15-minute candles (ETH, SOL, RAY quoted in BTC)
that do not exist yet when entries close, and scores
`final BTC x (1 - worst drawdown)`. A schedule fitted to the practice window
therefore has no edge in the final; this bot instead reacts causally to the
candles it is shown, keeps BTC as the default holding, and only takes
concentrated alt exposure when several independent signals agree.

## Entry (all must hold, one position at a time)

- Warm-up: at least 49 candles seen for the asset.
- Momentum: 32-candle return above a volatility-scaled threshold
  (1.0% at 0.37% per-candle volatility, scaled linearly with the asset's own
  32-candle return volatility, so RAY must move further than ETH).
- Trend: close above the 48-candle EMA.
- Breakout: close within 0.2% of the prior 24-candle high.
- Breadth: at least 2 of the 3 alts above their own 48-candle EMA.
- Efficiency: Kaufman efficiency ratio over 32 candles above 0.2, so
  two-way chop (large path, small net move) does not trigger entries.
- Leadership: the asset's volatility-adjusted momentum (return divided by
  volatility) is within 0.15 of the best asset's — the bot buys the leader,
  not a laggard, and does not chase raw returns of the most volatile asset.

## Sizing and pyramiding

- 60% of total holdings normally; 100% when all three alts confirm breadth
  and momentum z-score exceeds 1.0.
- Pyramid: +20% once the position is up 2% and momentum still passes, so
  exposure grows only into proven winners.
- Drawdown guard: past 2% portfolio drawdown (marked to market in BTC) new
  entries are halved; past 3.5% the bot flattens and halts for the window,
  because the score multiplies final BTC by (1 - worst drawdown).

## Exits

- Volatility-scaled trailing stop: exit on a fall of
  max(3.2%, 3.5 x per-candle volatility) from the highest close since entry.
- Hard stop: 2.5% below the fill price.
- 6-candle cooldown after any exit before re-entry.
- No new entries after step 262 of 288 (fees need time to be earned back);
  a winning position is left to the forced final sale, which charges the
  same fee as an explicit exit.
- If nothing has traded by step 278, a minimum 20% buy guarantees the
  required filled trade instead of ranking below every traded entry.

## Validation

Parameters were chosen on a plateau across block-bootstrap resamples of the
practice window and synthetic regime-switching paths (mean, 10th/85th/95th
percentile score), not by maximising the practice score. On the official
practice window (kit grade-local) the bot finishes with 1.0148 BTC,
3.26% worst drawdown, 5 trades, score 0.9818 BTC. The bot is deterministic:
no randomness, no clock, no network, standard library only.
