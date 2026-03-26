"""唐奇安通道策略（海龟交易法）

买入条件：价格突破N日最高价（通道上轨）
平仓条件：价格跌破M日最低价（退出通道下轨），M < N

经典海龟交易法：
- 入场：价格突破20日最高价
- 退出：价格跌破10日最低价
"""
from typing import Dict, Any

import pandas as pd

from strategies.base import BaseStrategy


class DonchianStrategy(BaseStrategy):
    """唐奇安通道策略（海龟交易法）"""

    name = "donchian"
    default_params: Dict[str, Any] = {
        "entry_period": 20,
        "exit_period": 10,
    }

    def calculate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算唐奇安通道信号"""
        result = df.copy()

        # 入场通道：上轨
        result["entry_upper"] = result["high"].rolling(window=self.params["entry_period"]).max()
        # 退出通道：下轨
        result["exit_lower"] = result["low"].rolling(window=self.params["exit_period"]).min()

        # 突破上轨买入
        result["signal"] = 0
        result.loc[
            result["close"] > result["entry_upper"].shift(1), "signal"
        ] = 1

        # 信号持续
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)

        # 跌破退出通道平仓（只在持仓时）
        result.loc[
            (result["signal"] == 1) & (result["close"] < result["exit_lower"].shift(1)), "signal"
        ] = -1
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)

        return result
