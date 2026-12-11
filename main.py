# BTC Ledger bot (Mira): selective cross-sectional trend following in BTC terms.
# One alt at a time (ETH/SOL/RAY vs BTC), BTC is the default holding.
# Entry: 32-candle return above a volatility-scaled threshold, close above the
# 48-candle EMA, near the 24-candle high, at least 2 of 3 alts above their EMA,
# the asset is (near) the volatility-adjusted momentum leader, and the move
# is efficient (efficiency ratio > 0.2) rather than two-way chop.
# Sizing: 60% of holdings, 100% when all three alts confirm and momentum is
# strong; pyramid +20% after a +2% move. Exit: volatility-scaled trailing stop
# (floor 3.2%), 2.5% hard stop, or portfolio drawdown guard (halve size past
# 2% drawdown, flatten and halt past 3.5%). No new entries in the last 26
# steps; if nothing ever traded, a minimum 20% buy near the end guarantees
# the required filled trade. Deterministic, standard library only.
import json
import math
import sys

STEP_MS = 900_000
ASSETS = ("ETH", "SOL", "RAY")
WARM = 49
LOOK = 32
EMA_N = 48
BRK = 24
THR = 0.010
Z_MIN = 0.3
SIZE = 60
SIZE_UP = 40
TRAIL_MIN = 0.032
TRAIL_VOL = 3.5
HARD = 0.025
COOL = 6
DD_HALF = 0.02
DD_HALT = 0.035
LAST_ENTRY = 262
FORCE_STEP = 278
HOLD = {"action": "hold"}


class Bot:
    def __init__(self):
        self.hist = {a: [] for a in ASSETS}
        self.ema = {a: None for a in ASSETS}
        self.first_t = None
        self.cash = 1.0
        self.qty = {a: 0.0 for a in ASSETS}
        self.latest = {}
        self.pending = {}  # asset -> (side, pct, t, equity_at_decision)
        self.pos = None
        self.entry_step = 0
        self.entry_px = 0.0
        self.peak_px = 0.0
        self.scaled = False
        self.cooldown_until = -1
        self.trades = 0
        self.eq_peak = 1.0
        self.halted = False

    def equity(self):
        return self.cash + sum(self.qty[a] * self.latest.get(a, 0.0) for a in ASSETS)

    def features(self, a):
        h = self.hist[a]
        if len(h) < WARM:
            return None
        ret = h[-1] / h[-1 - LOOK] - 1.0
        rets = [math.log(h[i] / h[i - 1]) for i in range(len(h) - 32, len(h))]
        mean = sum(rets) / len(rets)
        vol = math.sqrt(max(0.0, sum(r * r for r in rets) / len(rets) - mean * mean)) or 0.004
        high = max(h[-BRK - 1:-1])
        er = abs(math.log(h[-1] / h[-1 - LOOK])) / (sum(abs(r) for r in rets) + 1e-12)
        return ret, vol, high, er

    def breadth(self):
        return sum(1 for a in ASSETS
                   if len(self.hist[a]) >= 16 and self.ema[a] is not None
                   and self.hist[a][-1] > self.ema[a])

    def resolve_pending(self, a, t, open_px, step):
        pend = self.pending.pop(a, None)
        if pend is None:
            return
        side, pct, pt, eq = pend
        if t != pt + STEP_MS:
            return  # no candle at the next step: order was rejected
        if side == "buy":
            spend = eq * pct / 100.0
            if spend > self.cash:
                spend = self.cash
            if spend <= 0:
                return
            self.cash -= spend
            self.qty[a] += spend * 0.997 / open_px
            self.trades += 1
            if self.pos != a:
                self.pos = a
                self.entry_step = step
                self.entry_px = open_px
                self.peak_px = open_px
                self.scaled = False
        else:
            amt = self.qty[a]
            if amt <= 0:
                return
            self.qty[a] = 0.0
            self.cash += amt * open_px * 0.997
            self.trades += 1
            if self.pos == a:
                self.pos = None
                self.cooldown_until = step + COOL

    def decide(self, line):
        try:
            c = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(c, dict):
            return HOLD
        a, t = c.get("asset"), c.get("t")
        o, k = c.get("open"), c.get("close")
        if a not in ASSETS or type(t) is not int:
            return HOLD
        if not (isinstance(o, str) and o.isascii() and o.isdigit() and len(o) <= 20
                and isinstance(k, str) and k.isascii() and k.isdigit() and len(k) <= 20):
            return HOLD
        open_px = int(o) / 1e12
        px = int(k) / 1e12
        if open_px <= 0 or px <= 0:
            return HOLD
        if self.first_t is None:
            self.first_t = t
        step = round((t - self.first_t) / STEP_MS)
        self.resolve_pending(a, t, open_px, step)
        self.hist[a].append(px)
        self.latest[a] = px
        kk = 2.0 / (EMA_N + 1)
        self.ema[a] = px if self.ema[a] is None else px * kk + self.ema[a] * (1 - kk)
        eq = self.equity()
        self.eq_peak = max(self.eq_peak, eq)
        dd = 1.0 - eq / self.eq_peak if self.eq_peak > 0 else 0.0
        f = self.features(a)

        if self.pos == a and a not in self.pending:
            self.peak_px = max(self.peak_px, px)
            vol = f[1] if f else 0.004
            trail = max(TRAIL_MIN, TRAIL_VOL * vol)
            if (px < self.peak_px * (1 - trail) or px < self.entry_px * (1 - HARD)
                    or dd > DD_HALT):
                if dd > DD_HALT:
                    self.halted = True
                self.pending[a] = ("sell", 100, t, eq)
                return {"action": "sell", "pct": 100}
            if (not self.scaled and px > self.entry_px * 1.02 and f
                    and f[0] > THR and self.cash > 0.15 * eq):
                self.scaled = True
                self.pending[a] = ("buy", 20, t, eq)
                return {"action": "buy", "pct": 20}
            return HOLD

        if self.pos is None and not self.pending and f:
            if dd > DD_HALT:
                self.halted = True
            if self.trades == 0 and step >= FORCE_STEP and a == "SOL":
                self.pending[a] = ("buy", 20, t, eq)
                return {"action": "buy", "pct": 20}
            if step > LAST_ENTRY or self.halted or step < self.cooldown_until:
                return HOLD
            ret, vol, high, er = f
            thr = THR * (vol / 0.0037)
            if self.trades == 0 and step > 180:
                thr *= 0.6
            z = ret / (vol * math.sqrt(LOOK))
            if (ret > thr and er > 0.2 and z > Z_MIN and px > self.ema[a]
                    and px >= high * 0.998 and self.breadth() >= 2):
                zs = {}
                for x in ASSETS:
                    fx = self.features(x)
                    zs[x] = fx[0] / (fx[1] * math.sqrt(LOOK)) if fx else -9.0
                if zs[a] < max(zs.values()) - 0.15:
                    return HOLD
                size = SIZE
                if z > Z_MIN + 0.7 and self.breadth() == 3:
                    size = min(100, size + SIZE_UP)
                if dd > DD_HALF:
                    size = max(20, size // 2)
                self.pending[a] = ("buy", size, t, eq)
                return {"action": "buy", "pct": size}
        return HOLD


def main():
    bot = Bot()
    out = sys.stdout
    while True:
        raw = sys.stdin.buffer.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(bot.decide(line), separators=(",", ":")) + "\n")
        out.flush()


main()
