"""一目均衡表策略（Ichimoku Cloud）

买入条件：价格在云层上方 + 转换线上穿基准线（金叉）或价格在基准线上方
平仓条件：价格跌破云层 或 转换线下穿基准线

指标说明：
- 转换线（Tenkan-sen）：(9日最高+9日最低)/2，短期趋势
- 基准线（Kijun-sen）：(26日最高+26日最低)/2，中期趋势
- 先行带A（Senkou A）：(转换线+基准线)/2，前移26期
- 先行带B（Senkou B）：(52日最高+52日最低)/2，前移26期
- 云层：先行带A与先行带B之间的区域
"""
from typing import Dict, Any

import pandas as pd

from strategies.base import BaseStrategy


class IchimokuStrategy(BaseStrategy):
    """一目均衡表策略（Ichimoku Cloud）"""

    name = "ichimoku"
    default_params: Dict[str, Any] = {
        "tenkan_period": 9,
        "kijun_period": 26,
        "senkou_b_period": 52,
    }

    def calculate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算一目均衡表信号"""
        result = df.copy()

        tp = self.params["tenkan_period"]
        kp = self.params["kijun_period"]
        sbp = self.params["senkou_b_period"]
        displacement = kp  # 云层前移26期

        # 转换线
        high_tp = result["high"].rolling(window=tp).max()
        low_tp = result["low"].rolling(window=tp).min()
        result["tenkan"] = (high_tp + low_tp) / 2

        # 基准线
        high_kp = result["high"].rolling(window=kp).max()
        low_kp = result["low"].rolling(window=kp).min()
        result["kijun"] = (high_kp + low_kp) / 2

        # 先行带A
        result["senkou_a"] = ((result["tenkan"] + result["kijun"]) / 2).shift(displacement)

        # 先行带B
        high_sbp = result["high"].rolling(window=sbp).max()
        low_sbp = result["low"].rolling(window=sbp).min()
        result["senkou_b"] = ((high_sbp + low_sbp) / 2).shift(displacement)

        # 云层上下边界
        result["cloud_top"] = result[["senkou_a", "senkou_b"]].max(axis=1)
        result["cloud_bottom"] = result[["senkou_a", "senkou_b"]].min(axis=1)

        # 转换线/基准线交叉
        result["tk_cross"] = 0
        result.loc[
            (result["tenkan"] > result["kijun"]) & (result["tenkan"].shift(1) <= result["kijun"].shift(1)),
            "tk_cross"
        ] = 1  # 金叉
        result.loc[
            (result["tenkan"] < result["kijun"]) & (result["tenkan"].shift(1) >= result["kijun"].shift(1)),
            "tk_cross"
        ] = -1  # 死叉

        # 价格在云层上方
        above_cloud = result["close"] > result["cloud_top"]
        below_cloud = result["close"] < result["cloud_bottom"]

        result["signal"] = 0

        # 买入：云层上方 + 金叉
        buy_cond = above_cloud & (result["tk_cross"] == 1)
        result.loc[buy_cond, "signal"] = 1

        # 先持续买入信号
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)

        # 平仓：只在持仓时，跌破云层 或 死叉
        sell_cond = below_cloud | (result["tk_cross"] == -1)
        result.loc[(result["signal"] == 1) & sell_cond, "signal"] = -1

        # 持续信号（含平仓）
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)

        return result
