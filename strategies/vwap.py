"""VWAP策略 - 成交量加权平均价回归"""
from typing import Dict, Any

import pandas as pd

from strategies.base import BaseStrategy


class VWAPStrategy(BaseStrategy):
    """VWAP策略

    做多条件：价格低于VWAP（成交均价）
    平仓条件：价格回到VWAP上方

    注意：真实VWAP需要逐笔数据，这里用周期内成交量加权平均价近似。
    """

    name = "vwap"
    default_params: Dict[str, Any] = {
        "period": 20,
    }

    def calculate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算VWAP信号"""
        result = df.copy()
        period = self.params["period"]

        # 典型价格
        tp = (result["high"] + result["low"] + result["close"]) / 3
        # 累积成交量加权
        result["vwap"] = (tp * result["volume"]).rolling(window=period).sum() / result["volume"].rolling(window=period).sum()

        result["signal"] = 0
        # 价格在VWAP下方买入
        result.loc[result["close"] < result["vwap"], "signal"] = 1

        # 先持续买入信号
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)

        # 只在持仓时平仓：回到VWAP上方
        result.loc[(result["signal"] == 1) & (result["close"] >= result["vwap"]), "signal"] = -1
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)
        return result
