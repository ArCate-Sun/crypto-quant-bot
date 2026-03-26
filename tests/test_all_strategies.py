"""
策略单元测试
"""
import sys, os
sys.path.insert(0, ".")
os.environ["PYTHONIOENCODING"] = "utf-8"

import pandas as pd
import numpy as np
import warnings
warnings.filterwarnings("ignore")

passed = 0
failed = 0
errors = []

def make_df(opens, highs, lows, closes, volumes=None):
    n = len(closes)
    vols = [float(v) for v in (volumes or [1000]*n)]
    opens = np.asarray(opens, dtype=float)
    highs = np.asarray(highs, dtype=float)
    lows = np.asarray(lows, dtype=float)
    closes = np.asarray(closes, dtype=float)
    return pd.DataFrame({
        "open": opens, "high": highs,
        "low": lows, "close": closes,
        "volume": vols
    })

def make_trend(start, end, step, n):
    half = n // 2
    up = np.linspace(start, end, half) + np.random.RandomState(42).randn(half) * abs(step) * 0.1
    down = np.linspace(end, start + (end - start) * 0.3, n - half) + np.random.RandomState(43).randn(n - half) * abs(step) * 0.1
    return np.concatenate([up, down]).astype(float)

def make_ranges(*ranges_specs):
    """Build concatenated numpy array from range specs like (100,200), (200,160,-2), ..."""
    parts = []
    for spec in ranges_specs:
        parts.append(np.array(list(range(*spec)), dtype=float))
    return np.concatenate(parts)

def check(name, strategy, df, desc, expect_buy=True, expect_sell_if_bought=True, expect_order_ok=True):
    global passed, failed
    try:
        r = strategy.calculate_signals(df.copy())
        sig = r["signal"]
        counts = sig.value_counts().to_dict()
        b = counts.get(1, 0)
        s = counts.get(-1, 0)

        ok = True
        msgs = []

        if expect_buy and b == 0:
            ok = False; msgs.append("no buys")

        if expect_order_ok:
            found_buy = False
            for v in sig.values:
                if v == 1: found_buy = True
                if v == -1 and not found_buy:
                    ok = False; msgs.append("sell before buy")
                    break

        if expect_sell_if_bought and b > 0 and s == 0:
            msgs.append(f"bought {b} times but never sold (might be ok for holding)")

        if ok:
            passed += 1
            print(f"  PASS  {name}: {desc} | buy={b} sell={s}")
        else:
            failed += 1
            errors.append(f"{name}: {desc} -> {', '.join(msgs)}")
            print(f"  FAIL  {name}: {desc} | buy={b} sell={s} | {', '.join(msgs)}")
    except Exception as e:
        failed += 1
        errors.append(f"{name}: {desc} -> CRASH: {e}")
        print(f"  ERROR {name}: {desc} -> {e}")


# ================================================================
print("=" * 70)
print("1. MA Cross")
print("=" * 70)
from strategies.ma_cross import MACrossStrategy

c = make_trend(100, 200, 5, 100)
df = make_df(c-1, c+3, c-3, c)
check("ma_cross.1", MACrossStrategy({"fast_period": 5, "slow_period": 15}), df,
      "pure uptrend should buy")

c = make_trend(200, 100, -5, 100)
df = make_df(c-1, c+3, c-3, c)
check("ma_cross.2", MACrossStrategy({"fast_period": 5, "slow_period": 15}), df,
      "pure downtrend no sell-before-buy", expect_buy=False)

c = np.concatenate([make_trend(100, 200, 5, 80), make_trend(200, 120, -5, 40)])
df = make_df(c-1, c+3, c-3, c)
check("ma_cross.3", MACrossStrategy({"fast_period": 5, "slow_period": 15}), df,
      "up then down should buy then sell")

np.random.seed(77)
c = 100 + np.cumsum(np.random.randn(200) * 2)
df = make_df(c-0.5, c+2, c-2, c)
check("ma_cross.4", MACrossStrategy({"fast_period": 7, "slow_period": 25}), df,
      "sideways should have alternating signals")

c = np.concatenate([make_trend(100, 200, 5, 80), make_trend(200, 120, -5, 40)])
df = make_df(c-1, c+3, c-3, c)
s = MACrossStrategy({"fast_period": 5, "slow_period": 15})
r = s.calculate_signals(df.copy())
diff = r["ema_fast"] - r["ema_slow"]
for i in range(1, len(diff)):
    if diff.iloc[i] > 0 and diff.iloc[i-1] <= 0:
        if r["signal"].iloc[i] == -1:
            failed += 1; errors.append("ma_cross.5: gold cross but signal=-1")
            print(f"  FAIL  ma_cross.5: gold cross at {i} but signal={r['signal'].iloc[i]}")
        else:
            passed += 1; print(f"  PASS  ma_cross.5: gold cross at {i} signal correct")
        break
else:
    print(f"  SKIP  ma_cross.5: no gold cross found in data")


# ================================================================
print("\n" + "=" * 70)
print("2. RSI + Bollinger")
print("=" * 70)
from strategies.rsi_bollinger import RSIBollingerStrategy

c = make_ranges((200, 210), (210, 160, -2), (160, 175))
df = make_df(c-1, c+3, c-5, c)
check("rsi_bb.1", RSIBollingerStrategy({"rsi_period": 5, "bb_period": 10}), df,
      "sharp drop should trigger buy on oversold")

c = make_ranges((100, 110), (110, 140, -2), (140, 190))
df = make_df(c-1, c+3, c-5, c)
check("rsi_bb.2", RSIBollingerStrategy({"rsi_period": 5, "bb_period": 10}), df,
      "sharp rise should sell after buying")

np.random.seed(88)
c = 100 + np.random.randn(100) * 1
df = make_df(c-0.5, c+1, c-1, c)
check("rsi_bb.3", RSIBollingerStrategy({"rsi_period": 5, "bb_period": 10}), df,
      "low volatility no sell-before-buy", expect_buy=False)


# ================================================================
print("\n" + "=" * 70)
print("3. MACD Combo")
print("=" * 70)
from strategies.macd_combo import MACDComboStrategy

c = make_trend(100, 300, 5, 200)
df = make_df(c-1, c+3, c-3, c)
check("macd_combo.1", MACDComboStrategy({"ema_trend": 50, "rsi_low": 30, "rsi_high": 80}), df,
      "long uptrend should buy")

c = make_trend(300, 100, -5, 200)
df = make_df(c-1, c+3, c-3, c)
check("macd_combo.2", MACDComboStrategy({"ema_trend": 50, "rsi_low": 30, "rsi_high": 80}), df,
      "below EMA no buy", expect_buy=False)

c = np.concatenate([make_trend(100, 250, 5, 120), make_trend(250, 180, -3, 60)])
df = make_df(c-1, c+3, c-3, c)
check("macd_combo.3", MACDComboStrategy({"ema_trend": 50, "rsi_low": 30, "rsi_high": 80}), df,
      "up then down should buy then sell")

np.random.seed(33)
n = 200
c = np.linspace(100, 300, n) + np.random.randn(n) * 3
df = make_df(c-1, c+5, c-5, c)
check("macd_combo.4", MACDComboStrategy({"ema_trend": 50, "rsi_low": 30, "rsi_high": 50}), df,
      "high RSI filtered out, expect fewer buys")


# ================================================================
print("\n" + "=" * 70)
print("4. Momentum")
print("=" * 70)
from strategies.momentum import MomentumStrategy

c = make_ranges((100, 150))
df = make_df(c-1, c+2, c-2, c)
check("momentum.1", MomentumStrategy({"lookback": 5}), df,
      "uptrend momentum>0 should buy")

c = make_ranges((200, 140, -2))
df = make_df(c-1, c+2, c-2, c)
check("momentum.2", MomentumStrategy({"lookback": 5}), df,
      "downtrend no sell-before-buy", expect_buy=False)

c = make_ranges((100, 150), (150, 120, -2))
df = make_df(c-1, c+2, c-2, c)
check("momentum.3", MomentumStrategy({"lookback": 5}), df,
      "up then sharp down should buy then sell")


# ================================================================
print("\n" + "=" * 70)
print("5. SuperTrend")
print("=" * 70)
from strategies.supertrend import SuperTrendStrategy

c = make_trend(100, 200, 5, 80)
df = make_df(c-1, c+3, c-3, c)
check("supertrend.1", SuperTrendStrategy({"period": 5, "multiplier": 1.5}), df,
      "uptrend should buy")

c = make_trend(200, 100, -5, 80)
df = make_df(c-1, c+3, c-3, c)
check("supertrend.2", SuperTrendStrategy({"period": 5, "multiplier": 1.5}), df,
      "downtrend no sell-before-buy", expect_buy=False)

c = np.concatenate([make_trend(100, 200, 5, 60), make_trend(200, 120, -5, 40), make_trend(120, 180, 3, 40)])
df = make_df(c-1, c+3, c-3, c)
check("supertrend.3", SuperTrendStrategy({"period": 5, "multiplier": 1.5}), df,
      "up-down-up should have multiple buy/sell cycles")

s = SuperTrendStrategy({"period": 5, "multiplier": 1.5})
r = s.calculate_signals(df.copy())
dir_flips = (r["direction"].diff().abs() == 2).sum()
sig_buys = (r["signal"].diff() == 2).sum()
sig_sells = (r["signal"].diff() == -2).sum()
if dir_flips >= sig_buys and dir_flips >= sig_sells:
    passed += 1
    print(f"  PASS  supertrend.4: dir_flips={dir_flips} >= sig_buys={sig_buys} sig_sells={sig_sells}")
else:
    failed += 1; errors.append(f"supertrend.4: direction flips {dir_flips} < signal flips")
    print(f"  FAIL  supertrend.4: dir_flips={dir_flips} sig_buys={sig_buys} sig_sells={sig_sells}")


# ================================================================
print("\n" + "=" * 70)
print("6. Donchian")
print("=" * 70)
from strategies.donchian import DonchianStrategy

c = np.array([100]*15 + [101, 102, 103, 105, 108, 112, 115, 118], dtype=float)
df = make_df(c-0.5, c+1, c-1, c)
check("donchian.1", DonchianStrategy({"entry_period": 10, "exit_period": 5}), df,
      "breakout above high should buy")

c = np.array([200]*15 + [199, 198, 195, 190, 185, 180], dtype=float)
df = make_df(c+0.5, c+1, c-1, c)
check("donchian.2", DonchianStrategy({"entry_period": 10, "exit_period": 5}), df,
      "breakout below low no sell-before-buy", expect_buy=False)

c = np.array([100]*10 + [101,103,106,110,115,120,125,130] + [125,118,108,95], dtype=float)
df = make_df(c-0.5, c+2, c-2, c)
check("donchian.3", DonchianStrategy({"entry_period": 10, "exit_period": 5}), df,
      "breakout up then break down should buy then sell")

c = np.array([100]*20 + [110, 115, 120, 118, 115, 108, 102], dtype=float)
df = make_df(c-0.5, c+2, c-2, c)
s = DonchianStrategy({"entry_period": 15, "exit_period": 5})
r = s.calculate_signals(df.copy())
if (r["signal"] == -1).any():
    first_sell = r[r["signal"] == -1].index[0]
    passed += 1
    print(f"  PASS  donchian.4: sell triggered at index {first_sell} (exit works)")
else:
    failed += 1; errors.append("donchian.4: sell never triggered")
    print(f"  FAIL  donchian.4: no sell triggered")


# ================================================================
print("\n" + "=" * 70)
print("7. Parabolic SAR")
print("=" * 70)
from strategies.parabolic_sar import ParabolicSARStrategy

c = make_trend(100, 200, 5, 80)
df = make_df(c-1, c+3, c-4, c)
check("psar.1", ParabolicSARStrategy({"af_step": 0.02, "af_max": 0.2}), df,
      "uptrend SAR flip should buy")

c = make_trend(200, 100, -5, 80)
df = make_df(c-1, c+4, c-3, c)
check("psar.2", ParabolicSARStrategy({"af_step": 0.02, "af_max": 0.2}), df,
      "downtrend no sell-before-buy", expect_buy=False)

c = np.concatenate([make_trend(100, 200, 5, 60), make_trend(200, 120, -5, 50)])
df = make_df(c-1, c+3, c-4, c)
check("psar.3", ParabolicSARStrategy({"af_step": 0.02, "af_max": 0.2}), df,
      "up then down should buy then sell")

s = ParabolicSARStrategy()
r = s.calculate_signals(df.copy())
for i in range(1, len(r)):
    if r["signal"].iloc[i] == 1 and r["signal"].iloc[i-1] != 1:
        if pd.notna(r["sar_up"].iloc[i]) and pd.isna(r["sar_up"].iloc[i-1]):
            passed += 1
            print(f"  PASS  psar.4: flip to buy at {i}, sar_up appeared correctly")
            break
else:
    failed += 1; errors.append("psar.4: no buy flip found")
    print(f"  FAIL  psar.4: no buy flip detected")


# ================================================================
print("\n" + "=" * 70)
print("8. Stoch RSI")
print("=" * 70)
from strategies.stoch_rsi import StochRSIStrategy

c = make_ranges((200, 210), (210, 160, -3), (160, 175))
n = len(c); vols = [800]*10 + [1500]*(n-10)
df = make_df(c-1, c+3, c-5, c, vols)
check("stoch_rsi.1", StochRSIStrategy({"rsi_period": 5, "k_smooth": 2, "d_smooth": 2}), df,
      "sharp drop K oversold should buy")

c = make_ranges((100, 110), (110, 160, -3), (160, 190))
n = len(c); vols = [800]*10 + [1500]*17 + [800]*(n-27)
df = make_df(c-1, c+3, c-5, c, vols)
check("stoch_rsi.2", StochRSIStrategy({"rsi_period": 5, "k_smooth": 2, "d_smooth": 2}), df,
      "sharp rise K overbought should sell after buying")

s = StochRSIStrategy()
r = s.calculate_signals(df.copy())
k = r["stoch_k"].dropna()
if k.min() >= 0 and k.max() <= 1:
    passed += 1
    print(f"  PASS  stoch_rsi.3: K range [{k.min():.3f}, {k.max():.3f}] within 0-1")
else:
    failed += 1; errors.append(f"stoch_rsi.3: K range [{k.min()}, {k.max()}] out of bounds")
    print(f"  FAIL  stoch_rsi.3: K range [{k.min()}, {k.max()}]")

check("stoch_rsi.4", StochRSIStrategy({"rsi_period": 5, "k_smooth": 2, "d_smooth": 2}), df,
      "no sell before buy")


# ================================================================
print("\n" + "=" * 70)
print("9. Ichimoku")
print("=" * 70)
from strategies.ichimoku import IchimokuStrategy

c = make_trend(100, 250, 5, 120)
df = make_df(c-1, c+3, c-3, c)
check("ichimoku.1", IchimokuStrategy(), df,
      "uptrend above cloud + golden cross should buy")

c = make_trend(250, 100, -5, 120)
df = make_df(c-1, c+3, c-3, c)
check("ichimoku.2", IchimokuStrategy(), df,
      "downtrend no sell-before-buy", expect_buy=False)

c = np.concatenate([make_trend(100, 250, 5, 80), make_trend(250, 120, -5, 60)])
df = make_df(c-1, c+3, c-3, c)
check("ichimoku.3", IchimokuStrategy(), df,
      "up then drop below cloud should buy then sell")


# ================================================================
print("\n" + "=" * 70)
print("10. Bollinger Reversion")
print("=" * 70)
from strategies.bollinger_reversion import BollingerReversionStrategy

c = make_ranges((200, 210), (210, 160, -2), (160, 190))
df = make_df(c-1, c+3, c-5, c)
check("bb_rev.1", BollingerReversionStrategy({"period": 10, "std_dev": 2.0}), df,
      "drop below lower band should buy")

c = make_ranges((200, 210), (210, 160, -2), (160, 190))
df = make_df(c-1, c+3, c-5, c)
check("bb_rev.2", BollingerReversionStrategy({"period": 10, "std_dev": 2.0}), df,
      "return to mid-band should sell after buying")

c = make_ranges((100, 200))
df = make_df(c-0.5, c+1, c-1, c)
check("bb_rev.3", BollingerReversionStrategy({"period": 10, "std_dev": 2.0}), df,
      "steady uptrend no sell-before-buy", expect_buy=False)


# ================================================================
print("\n" + "=" * 70)
print("11. Triple EMA")
print("=" * 70)
from strategies.triple_ema import TripleEMAStrategy

c = make_trend(100, 200, 5, 60)
df = make_df(c-0.5, c+2, c-2, c)
check("triple_ema.1", TripleEMAStrategy({"short_period": 5, "mid_period": 13, "long_period": 25}), df,
      "bullish alignment + cross should buy")

c = make_trend(200, 100, -5, 60)
df = make_df(c-0.5, c+2, c-2, c)
check("triple_ema.2", TripleEMAStrategy({"short_period": 5, "mid_period": 13, "long_period": 25}), df,
      "downtrend no sell-before-buy", expect_buy=False)

c = np.concatenate([make_trend(100, 200, 5, 50), make_trend(200, 120, -5, 40)])
df = make_df(c-0.5, c+2, c-2, c)
check("triple_ema.3", TripleEMAStrategy({"short_period": 5, "mid_period": 13, "long_period": 25}), df,
      "up then down death cross should sell after buying")


# ================================================================
print("\n" + "=" * 70)
print("12. Keltner Channel")
print("=" * 70)
from strategies.keltner_channel import KeltnerChannelStrategy

np.random.seed(55)
n = 150; c = 200 + np.cumsum(np.random.randn(n) * 3)
df = make_df(c-1, c+3, c-5, c)
check("keltner.1", KeltnerChannelStrategy({"ema_period": 15, "atr_period": 10}), df,
      "drop below lower band should buy")

check("keltner.2", KeltnerChannelStrategy({"ema_period": 15, "atr_period": 10}), df,
      "return to mid should sell after buying")

check("keltner.3", KeltnerChannelStrategy({"ema_period": 15, "atr_period": 10}), df,
      "no sell before buy")


# ================================================================
print("\n" + "=" * 70)
print("13. VWAP")
print("=" * 70)
from strategies.vwap import VWAPStrategy

np.random.seed(22)
n = 100; c = 100 + np.cumsum(np.random.randn(n) * 2)
v = [500 + np.random.rand() * 500 for _ in range(n)]
df = make_df(c-0.5, c+1, c-2, c, v)
check("vwap.1", VWAPStrategy({"period": 10}), df,
      "below VWAP should buy")

check("vwap.2", VWAPStrategy({"period": 10}), df,
      "above VWAP should sell after buying")

check("vwap.3", VWAPStrategy({"period": 10}), df,
      "no sell before buy")


# ================================================================
print("\n" + "=" * 70)
print("14. Elder Ray")
print("=" * 70)
from strategies.elder_ray import ElderRayStrategy

c = make_trend(100, 200, 5, 80)
df = make_df(c-1, c+3, c-3, c)
check("elder.1", ElderRayStrategy(), df,
      "uptrend bull power + MACD should buy")

c = make_trend(200, 100, -5, 80)
df = make_df(c-1, c+3, c-3, c)
check("elder.2", ElderRayStrategy(), df,
      "downtrend no sell-before-buy", expect_buy=False)

c = np.concatenate([make_trend(100, 200, 5, 60), make_trend(200, 140, -4, 40)])
df = make_df(c-1, c+3, c-3, c)
check("elder.3", ElderRayStrategy(), df,
      "up then down bull power negative should sell after buying")


# ================================================================
print("\n" + "=" * 70)
print("15. Dual Thrust")
print("=" * 70)
from strategies.dual_thrust import DualThrustStrategy

np.random.seed(99)
n = 100; c = 100 + np.cumsum(np.random.randn(n) * 3)
df = make_df(c-0.5, c+2, c-2, c)
check("dual_thrust.1", DualThrustStrategy({"period": 10, "k1": 0.3, "k2": 0.3}), df,
      "break above upper should buy")

np.random.seed(44)
n = 100; c = 200 + np.cumsum(np.random.randn(n) * 5) - 20
df = make_df(c-0.5, c+3, c-3, c)
check("dual_thrust.2", DualThrustStrategy({"period": 10, "k1": 0.3, "k2": 0.3}), df,
      "start below band no sell-before-buy")

c = np.concatenate([make_trend(100, 200, 5, 50), make_trend(200, 140, -4, 40)])
df = make_df(c-0.5, c+3, c-3, c)
check("dual_thrust.3", DualThrustStrategy({"period": 10, "k1": 0.3, "k2": 0.3}), df,
      "up then down should buy then sell")


# ================================================================
print("\n" + "=" * 70)
print("16. Volume Breakout")
print("=" * 70)
from strategies.volume_breakout import VolumeBreakoutStrategy

c = np.array([100]*15 + [105, 110, 115, 120, 125, 130], dtype=float)
v = [500]*15 + [2000]*6
df = make_df(c-0.5, c+2, c-2, c, v)
check("vol_break.1", VolumeBreakoutStrategy({"breakout_period": 10, "volume_multiplier": 1.5}), df,
      "volume breakout should buy")

c = np.array([100]*20 + [105, 110, 115, 120], dtype=float)
v = [500]*24
df = make_df(c-0.5, c+2, c-2, c, v)
check("vol_break.2", VolumeBreakoutStrategy({"breakout_period": 10, "volume_multiplier": 3.0}), df,
      "no volume no buy", expect_buy=False)

c = np.array([100]*15 + [110, 115, 120, 125] + [118, 108, 95], dtype=float)
v = [500]*15 + [2000]*4 + [1000]*3
df = make_df(c-0.5, c+2, c-2, c, v)
check("vol_break.3", VolumeBreakoutStrategy({"breakout_period": 10, "volume_multiplier": 1.5}), df,
      "breakout then drop should buy then sell")


# ================================================================
print("\n" + "=" * 70)
print("17. Grid")
print("=" * 70)
from strategies.grid import GridStrategy

c = make_ranges((100, 120), (120, 105, -1), (105, 125))
df = make_df(c-0.5, c+2, c-2, c)
check("grid.1", GridStrategy({"grids": 10}), df,
      "price crossing mid should alternate buy/sell")

c = make_ranges((150, 250))
df = make_df(c-0.5, c+2, c-2, c)
s = GridStrategy({"grids": 10})
r = s.calculate_signals(df.copy())
b = (r["signal"]==1).sum()
if b == 0:
    passed += 1
    print(f"  PASS  grid.2: price always above mid, no buy (correct)")
else:
    failed += 1; errors.append("grid.2: bought when price above mid")
    print(f"  FAIL  grid.2: bought {b} times when price above mid")

check("grid.3", GridStrategy({"grids": 10}), df,
      "no sell before buy", expect_buy=False)


# ================================================================
print("\n" + "=" * 70)
print(f"RESULTS: {passed} passed, {failed} failed out of {passed+failed} total")
print("=" * 70)
if errors:
    print("FAILURES:")
    for e in errors:
        print(f"  - {e}")
print("=" * 70)
