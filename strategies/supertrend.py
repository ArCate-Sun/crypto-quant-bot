"""SuperTrend策略 - 基于ATR的自适应趋势跟踪

买入条件：SuperTrend线翻绿（价格上穿SuperTrend，趋势转多）
平仓条件：SuperTrend线翻红（价格下穿SuperTrend，趋势转空）

SuperTrend计算方法：
- ATR = average_true_range(period)
- 基础上轨 = (high+low)/2 + multiplier * ATR
- 基础下轨 = (high+low)/2 - multiplier * ATR
- 最终SuperTrend值根据价格与上下轨关系动态调整
"""
from typing import Dict, Any

import pandas as pd
import numpy as np
import ta

from strategies.base import BaseStrategy


class SuperTrendStrategy(BaseStrategy):
    """SuperTrend策略 - 基于ATR的自适应趋势跟踪"""

    name = "supertrend"
    default_params: Dict[str, Any] = {
        "period": 10,
        "multiplier": 3.0,
    }

    def calculate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算SuperTrend信号"""
        result = df.copy()

        # ATR
        result["atr"] = ta.volatility.average_true_range(
            result["high"], result["low"], result["close"],
            window=self.params["period"]
        )

        # 基础上轨和下轨
        hl2 = (result["high"] + result["low"]) / 2
        result["upper_band"] = hl2 + self.params["multiplier"] * result["atr"]
        result["lower_band"] = hl2 - self.params["multiplier"] * result["atr"]

        # SuperTrend计算（标准算法）- 使用numpy数组避免CoW问题
        n = len(result)
        supertrend_arr = np.zeros(n)
        direction_arr = np.ones(n)
        upper_arr = result["upper_band"].values.copy()
        lower_arr = result["lower_band"].values.copy()
        close_arr = result["close"].values
        atr_arr = result["atr"].values

        for i in range(1, n):
            if pd.isna(atr_arr[i]):
                supertrend_arr[i] = upper_arr[i]
                direction_arr[i] = -1
                continue

            prev_upper = upper_arr[i - 1]
            prev_lower = lower_arr[i - 1]

            # 调整上轨：上轨只能下移或保持
            upper = upper_arr[i]
            if prev_upper < upper and close_arr[i - 1] < prev_upper:
                upper = prev_upper

            # 调整下轨：下轨只能上移或保持
            lower = lower_arr[i]
            if prev_lower > lower and close_arr[i - 1] > prev_lower:
                lower = prev_lower

            prev_direction = direction_arr[i - 1]
            prev_st = supertrend_arr[i - 1]

            if prev_direction == 1:
                if close_arr[i] < lower:
                    direction_arr[i] = -1
                    supertrend_arr[i] = upper
                else:
                    direction_arr[i] = 1
                    supertrend_arr[i] = lower if lower > prev_st else prev_st
            else:
                if close_arr[i] > upper:
                    direction_arr[i] = 1
                    supertrend_arr[i] = lower
                else:
                    direction_arr[i] = -1
                    supertrend_arr[i] = upper if upper < prev_st else prev_st

            upper_arr[i] = upper
            lower_arr[i] = lower

        result["supertrend"] = supertrend_arr
        result["direction"] = direction_arr

        result["signal"] = 0

        # 方向翻转做多
        result.loc[
            (result["direction"] == 1) & (result["direction"].shift(1) == -1), "signal"
        ] = 1

        # 信号持续（买入）
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)

        # 方向翻转为空则平仓（只在持仓时）
        result.loc[
            (result["signal"] == 1) & (result["direction"] == -1) & (result["direction"].shift(1) == 1), "signal"
        ] = -1

        # 信号持续（含平仓）
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)

        return result
