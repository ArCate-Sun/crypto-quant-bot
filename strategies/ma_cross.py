"""双均线交叉策略 - EMA快慢线交叉产生信号"""
from typing import Dict, Any

import pandas as pd


from strategies.base import BaseStrategy


class MACrossStrategy(BaseStrategy):
    """双均线交叉策略

    快速EMA上穿慢速EMA → 做多信号(1)
    快速EMA下穿慢速EMA → 平仓信号(-1)
    其他 → 持有(0)

    注意：合约模式，只做多不做空（新手友好）
    """

    name = "ma_cross"
    default_params: Dict[str, Any] = {
        "fast_period": 7,
        "slow_period": 25,
    }

    def calculate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算双均线交叉信号"""
        fast_period = self.params["fast_period"]
        slow_period = self.params["slow_period"]

        result = df.copy()
        result["ema_fast"] = result["close"].ewm(span=fast_period, adjust=False).mean()
        result["ema_slow"] = result["close"].ewm(span=slow_period, adjust=False).mean()

        # 计算交叉：快线 - 慢线 的差值变化
        result["diff"] = result["ema_fast"] - result["ema_slow"]
        result["diff_shift"] = result["diff"].shift(1)

        # 金叉：差值从负变正 → 1
        result["signal"] = 0
        result.loc[(result["diff"] > 0) & (result["diff_shift"] <= 0), "signal"] = 1

        # 信号持续（买入信号）
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)

        # 死叉平仓：只在持仓时
        result.loc[(result["signal"] == 1) & (result["diff"] < 0) & (result["diff_shift"] >= 0), "signal"] = -1

        # 信号持续（含平仓）
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)

        return result
