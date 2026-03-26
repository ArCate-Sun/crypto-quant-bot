"""布林带均值回归策略

买入条件：价格跌破布林带下轨（偏离过大，预期回归）
平仓条件：价格回归到中轨（exit_at_mid=True）或上轨（exit_at_mid=False）

原理：
- 价格围绕均线波动，偏离过大时倾向于回归
- 跌破下轨时买入做多，等待价格回归中轨/上轨后平仓
"""
from typing import Dict, Any

import pandas as pd
import ta

from strategies.base import BaseStrategy


class BollingerReversionStrategy(BaseStrategy):
    """布林带均值回归策略"""

    name = "bollinger_reversion"
    default_params: Dict[str, Any] = {
        "period": 20,
        "std_dev": 2.0,
        "exit_at_mid": True,
    }

    def calculate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算布林带均值回归信号"""
        result = df.copy()

        # 布林带
        bb = ta.volatility.BollingerBands(
            result["close"],
            window=self.params["period"],
            window_dev=self.params["std_dev"]
        )
        result["bb_mid"] = bb.bollinger_mavg()
        result["bb_upper"] = bb.bollinger_hband()
        result["bb_lower"] = bb.bollinger_lband()

        # 平仓目标
        if self.params["exit_at_mid"]:
            exit_target = result["bb_mid"]
        else:
            exit_target = result["bb_upper"]

        result["signal"] = 0

        # 跌破下轨买入
        result.loc[result["close"] < result["bb_lower"], "signal"] = 1

        # 先持续买入信号
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)

        # 只在持仓时平仓：回归到目标
        result.loc[(result["signal"] == 1) & (result["close"] >= exit_target), "signal"] = -1
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)

        return result
