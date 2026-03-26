"""艾尔德射线策略 - 多头力道/空头力道"""
from typing import Dict, Any

import pandas as pd
import ta

from strategies.base import BaseStrategy


class ElderRayStrategy(BaseStrategy):
    """艾尔德射线策略

    做多条件：多头力道(Bull Power) > 0 且上升 + MACD方向向上
    平仓条件：多头力道 < 0

    Bull Power = 最高价 - EMA，反映多头推升力度。
    """

    name = "elder_ray"
    default_params: Dict[str, Any] = {
        "ema_period": 13,
        "bull_power_period": 13,
        "macd_fast": 12,
        "macd_slow": 26,
        "macd_signal": 9,
    }

    def calculate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算艾尔德射线信号"""
        result = df.copy()

        # 多头力道 = High - EMA
        result["ema"] = result["close"].ewm(span=self.params["ema_period"], adjust=False).mean()
        result["bull_power"] = result["high"] - result["ema"]

        # MACD过滤方向
        macd = ta.trend.MACD(
            result["close"],
            window_fast=self.params["macd_fast"],
            window_slow=self.params["macd_slow"],
            window_sign=self.params["macd_signal"]
        )
        result["macd_diff"] = macd.macd_diff()

        # 多头力道上升
        result["bp_rising"] = result["bull_power"] > result["bull_power"].shift(1)

        result["signal"] = 0
        # Bull Power > 0 且上升 且 MACD > 0
        buy_cond = (result["bull_power"] > 0) & result["bp_rising"] & (result["macd_diff"] > 0)
        result.loc[buy_cond, "signal"] = 1

        # 先持续买入信号
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)

        # 只在持仓时平仓：Bull Power < 0
        result.loc[(result["signal"] == 1) & (result["bull_power"] < 0), "signal"] = -1
        # 持续信号（含平仓）
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)
        return result
