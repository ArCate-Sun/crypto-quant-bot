"""RSI + 布林带组合策略"""
from typing import Dict, Any

import pandas as pd
import ta


from strategies.base import BaseStrategy


class RSIBollingerStrategy(BaseStrategy):
    """RSI + 布林带组合策略

    做多条件：RSI超卖(低于阈值) + 价格触及布林带下轨
    平仓条件：RSI超买(高于阈值) + 价格触及布林带上轨
    """

    name = "rsi_bollinger"
    default_params: Dict[str, Any] = {
        "rsi_period": 14,
        "bb_period": 20,
        "bb_std": 2.0,
        "oversold": 30,
        "overbought": 70,
    }

    def calculate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算RSI+布林带信号"""
        result = df.copy()

        # RSI
        rsi = ta.momentum.rsi(result["close"], window=self.params["rsi_period"])
        result["rsi"] = rsi

        # 布林带
        bb = ta.volatility.BollingerBands(
            result["close"],
            window=self.params["bb_period"],
            window_dev=self.params["bb_std"]
        )
        result["bb_upper"] = bb.bollinger_hband()
        result["bb_lower"] = bb.bollinger_lband()
        result["bb_mid"] = bb.bollinger_mavg()

        oversold = self.params["oversold"]
        overbought = self.params["overbought"]

        result["signal"] = 0

        # 做多：RSI超卖 + 价格在布林下轨附近（低于下轨）
        buy_cond = (result["rsi"] < oversold) & (result["close"] <= result["bb_lower"])
        result.loc[buy_cond, "signal"] = 1

        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)

        # 平仓：RSI超买 + 价格在布林上轨附近（只在持仓时）
        sell_cond = (result["rsi"] > overbought) & (result["close"] >= result["bb_upper"])
        result.loc[(result["signal"] == 1) & sell_cond, "signal"] = -1
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)

        return result
