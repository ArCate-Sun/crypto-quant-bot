"""随机RSI策略 - StochRSI超买超卖"""
from typing import Dict, Any

import pandas as pd
import ta

from strategies.base import BaseStrategy


class StochRSIStrategy(BaseStrategy):
    """随机RSI策略

    做多条件：StochRSI %K从超卖区(20以下)上穿
    平仓条件：StochRSI %K从超买区(80以上)下穿

    StochRSI将RSI映射到0-100范围，比普通RSI更灵敏。
    """

    name = "stoch_rsi"
    default_params: Dict[str, Any] = {
        "rsi_period": 14,
        "stoch_period": 14,
        "k_smooth": 3,
        "d_smooth": 3,
        "oversold": 20,
        "overbought": 80,
    }

    def calculate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算StochRSI信号"""
        result = df.copy()

        stoch_rsi = ta.momentum.StochRSIIndicator(
            result["close"],
            window=self.params["rsi_period"],
            smooth1=self.params["k_smooth"],
            smooth2=self.params["d_smooth"],
        )
        result["stoch_k"] = stoch_rsi.stochrsi_k()
        result["stoch_d"] = stoch_rsi.stochrsi_d()

        oversold = self.params["oversold"] / 100.0  # ta库返回0-1范围
        overbought = self.params["overbought"] / 100.0

        # %K上穿超卖线（K从超卖区穿出）
        result["cross_up"] = (result["stoch_k"] > oversold) & (result["stoch_k"].shift(1) <= oversold)
        # %K下穿超买线 或 %K从高位开始回落（K<前值且K>70）
        result["cross_down"] = (
            ((result["stoch_k"] < overbought) & (result["stoch_k"].shift(1) >= overbought)) |
            ((result["stoch_k"] > 0.70) & (result["stoch_k"] < result["stoch_k"].shift(1)) & (result["stoch_k"].shift(1) > 0.70))
        )
        # %K在超卖区直接买入
        result["in_oversold"] = result["stoch_k"] <= oversold

        result["signal"] = 0
        # 买入：交叉上穿 或 持续在超卖区
        result.loc[result["cross_up"] | result["in_oversold"], "signal"] = 1
        # 先持续买入信号
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)
        # 平仓：只在持仓时，交叉下穿 或 高位回落
        result.loc[(result["signal"] == 1) & result["cross_down"], "signal"] = -1
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)
        return result
