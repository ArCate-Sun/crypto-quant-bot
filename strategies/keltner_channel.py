"""肯特纳通道策略 - ATR通道均值回归"""
from typing import Dict, Any

import pandas as pd
import ta

from strategies.base import BaseStrategy


class KeltnerChannelStrategy(BaseStrategy):
    """肯特纳通道策略

    做多条件：价格跌破下轨（均值回归模式）
    平仓条件：价格回归到中轨

    肯特纳通道基于EMA和ATR，比布林带更平滑。
    """

    name = "keltner_channel"
    default_params: Dict[str, Any] = {
        "ema_period": 20,
        "atr_period": 10,
        "multiplier": 2.0,
    }

    def calculate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算肯特纳通道信号"""
        result = df.copy()

        kc = ta.volatility.KeltnerChannel(
            result["high"], result["low"], result["close"],
            window=self.params["ema_period"],
            window_atr=self.params["atr_period"],
            fillna=False,
        )
        result["kc_mid"] = kc.keltner_channel_mband()
        result["kc_upper"] = kc.keltner_channel_hband()
        result["kc_lower"] = kc.keltner_channel_lband()

        result["signal"] = 0
        # 跌破下轨买入
        result.loc[result["close"] < result["kc_lower"], "signal"] = 1

        # 先持续买入信号
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)

        # 只在持仓时平仓：回归中轨
        result.loc[(result["signal"] == 1) & (result["close"] >= result["kc_mid"]), "signal"] = -1
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)
        return result
