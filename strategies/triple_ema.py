"""三重EMA策略 - 短中长三根EMA趋势排列"""
from typing import Dict, Any

import pandas as pd

from strategies.base import BaseStrategy


class TripleEMAStrategy(BaseStrategy):
    """三重EMA策略

    做多条件：EMA短 > EMA中 > EMA长（完美多头排列）+ 短线上穿中线
    平仓条件：EMA短下穿EMA中 或 EMA短下穿EMA长

    三重排列过滤噪音，适合趋势行情。
    """

    name = "triple_ema"
    default_params: Dict[str, Any] = {
        "short_period": 5,
        "mid_period": 13,
        "long_period": 34,
    }

    def calculate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算三重EMA信号"""
        result = df.copy()

        result["ema_short"] = result["close"].ewm(span=self.params["short_period"], adjust=False).mean()
        result["ema_mid"] = result["close"].ewm(span=self.params["mid_period"], adjust=False).mean()
        result["ema_long"] = result["close"].ewm(span=self.params["long_period"], adjust=False).mean()

        # 金叉：短线上穿中线
        result["cross_up"] = (result["ema_short"] > result["ema_mid"]) & (result["ema_short"].shift(1) <= result["ema_mid"].shift(1))

        # 死叉：短线下穿中线
        result["cross_down"] = (result["ema_short"] < result["ema_mid"]) & (result["ema_short"].shift(1) >= result["ema_mid"].shift(1))

        # 多头排列
        aligned = (result["ema_short"] > result["ema_mid"]) & (result["ema_mid"] > result["ema_long"])

        result["signal"] = 0
        # 只设置买入信号
        result.loc[result["cross_up"] & aligned, "signal"] = 1

        # 持续买入
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)

        # 平仓只在持仓时：死叉
        result.loc[(result["signal"] == 1) & result["cross_down"], "signal"] = -1
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)
        return result
