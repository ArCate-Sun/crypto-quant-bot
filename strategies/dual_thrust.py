"""Dual Thrust区间突破策略"""
from typing import Dict, Any

import pandas as pd

from strategies.base import BaseStrategy


class DualThrustStrategy(BaseStrategy):
    """Dual Thrust区间突破策略

    计算N日内的价格区间(range)和波动率，分别乘以系数k1/k2得到上下轨。
    做多条件：价格突破上轨
    平仓条件：价格跌破下轨

    经典日内突破策略，适合波动较大的行情。
    """

    name = "dual_thrust"
    default_params: Dict[str, Any] = {
        "k1": 0.5,
        "k2": 0.5,
        "period": 20,
    }

    def calculate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算Dual Thrust信号"""
        result = df.copy()
        period = self.params["period"]

        # 前一日收盘价
        prev_close = result["close"].shift(1)

        # N日最高/最低价（不包含当天）
        hh = result["high"].rolling(window=period).max().shift(1)
        lc = result["close"].rolling(window=period).min().shift(1)
        hc = result["close"].rolling(window=period).max().shift(1)
        ll = result["low"].rolling(window=period).min().shift(1)

        # Range = max(HH-LC, HC-LL)
        result["range"] = (hh - lc).combine(hc - ll, max)

        result["upper_band"] = prev_close + self.params["k1"] * result["range"]
        result["lower_band"] = prev_close - self.params["k2"] * result["range"]

        result["signal"] = 0
        # 只设置买入信号
        result.loc[result["close"] > result["upper_band"], "signal"] = 1

        # 持续买入
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)

        # 只在持仓时平仓
        result.loc[(result["signal"] == 1) & (result["close"] < result["lower_band"]), "signal"] = -1
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)
        return result
