"""MACD多条件组合策略"""
from typing import Dict, Any

import pandas as pd
import ta


from strategies.base import BaseStrategy


class MACDComboStrategy(BaseStrategy):
    """MACD多条件组合策略

    做多条件（全部满足）：
    1. 价格在EMA200上方（大趋势向上）
    2. MACD金叉（MACD线上穿信号线）
    3. RSI在40-70之间（不过热不过冷）

    平仓条件（任一满足）：
    1. MACD死叉
    2. RSI > 80（过热）
    3. 价格跌破EMA200
    """

    name = "macd_combo"
    default_params: Dict[str, Any] = {
        "fast": 12,
        "slow": 26,
        "signal": 9,
        "ema_trend": 200,
        "rsi_period": 14,
        "rsi_low": 40,
        "rsi_high": 70,
        "rsi_overbought": 80,
    }

    def calculate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算MACD多条件信号"""
        result = df.copy()

        # EMA趋势线
        result["ema_trend"] = result["close"].ewm(
            span=self.params["ema_trend"], adjust=False
        ).mean()

        # MACD
        macd = ta.trend.MACD(
            result["close"],
            window_slow=self.params["slow"],
            window_fast=self.params["fast"],
            window_sign=self.params["signal"]
        )
        result["macd"] = macd.macd()
        result["macd_signal"] = macd.macd_signal()
        result["macd_diff"] = macd.macd_diff()

        # RSI
        result["rsi"] = ta.momentum.rsi(result["close"], window=self.params["rsi_period"])

        # MACD金叉/死叉
        result["macd_cross"] = 0
        result.loc[(result["macd_diff"] > 0) & (result["macd_diff"].shift(1) <= 0), "macd_cross"] = 1
        result.loc[(result["macd_diff"] < 0) & (result["macd_diff"].shift(1) >= 0), "macd_cross"] = -1

        result["signal"] = 0

        # 做多：趋势向上 + MACD金叉 + RSI在合理区间
        buy_cond = (
            (result["close"] > result["ema_trend"]) &
            (result["macd_cross"] == 1) &
            (result["rsi"] >= self.params["rsi_low"]) &
            (result["rsi"] <= self.params["rsi_high"])
        )
        result.loc[buy_cond, "signal"] = 1

        # 信号持续（先ffill买入信号）
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)

        # 平仓：只在持有多头时，MACD死叉 或 RSI过热 或 跌破趋势线
        sell_cond = (
            (result["signal"] == 1) &
            (
                (result["macd_cross"] == -1) |
                (result["rsi"] > self.params["rsi_overbought"]) |
                (result["close"] < result["ema_trend"])
            )
        )
        result.loc[sell_cond, "signal"] = -1

        # 信号持续（含平仓）
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)

        return result
