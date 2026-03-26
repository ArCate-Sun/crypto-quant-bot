"""放量突破策略 - 价格突破+成交量确认"""
from typing import Dict, Any

import pandas as pd

from strategies.base import BaseStrategy


class VolumeBreakoutStrategy(BaseStrategy):
    """放量突破策略

    做多条件：价格突破N日最高价 + 成交量超过平均成交量N倍
    平仓条件：价格跌破N日最低价

    放量突破确认趋势有效性，避免假突破。
    """

    name = "volume_breakout"
    default_params: Dict[str, Any] = {
        "breakout_period": 20,
        "volume_multiplier": 2.0,
        "volume_ma_period": 20,
    }

    def calculate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算放量突破信号"""
        result = df.copy()

        bp = self.params["breakout_period"]
        vmp = self.params["volume_ma_period"]

        # N日最高/最低价（用shift(1)避免用到当前bar）
        result["high_break"] = result["high"].rolling(window=bp).max().shift(1)
        result["low_break"] = result["low"].rolling(window=bp).min().shift(1)

        # 平均成交量
        result["vol_ma"] = result["volume"].rolling(window=vmp).mean()

        result["signal"] = 0

        # 放量突破上轨
        buy_cond = (
            (result["close"] > result["high_break"]) &
            (result["volume"] > result["vol_ma"] * self.params["volume_multiplier"])
        )
        result.loc[buy_cond, "signal"] = 1

        # 信号持续
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)

        # 跌破下轨平仓（只在持仓时）
        result.loc[(result["signal"] == 1) & (result["close"] < result["low_break"]), "signal"] = -1
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)
        return result
