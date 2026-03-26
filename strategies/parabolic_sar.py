"""抛物线SAR策略 - SAR方向翻转产生信号"""
from typing import Dict, Any

import pandas as pd
import ta

from strategies.base import BaseStrategy


class ParabolicSARStrategy(BaseStrategy):
    """抛物线SAR策略

    做多条件：SAR翻多（SAR从上方翻到价格下方）
    平仓条件：SAR翻空（SAR从下方翻到价格上方）

    SAR会随趋势加速，适合捕捉趋势拐点。
    """

    name = "parabolic_sar"
    default_params: Dict[str, Any] = {
        "af_step": 0.02,
        "af_max": 0.2,
    }

    def calculate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算抛物线SAR信号"""
        result = df.copy()

        sar = ta.trend.PSARIndicator(
            result["high"], result["low"], result["close"],
            step=self.params["af_step"],
            max_step=self.params["af_max"]
        )
        result["sar"] = sar.psar()
        result["sar_up"] = sar.psar_up()
        result["sar_down"] = sar.psar_down()

        # SAR翻多：sar_up从NaN变为有值（SAR翻到价格下方，趋势转多）
        result["flip_bull"] = result["sar_up"].notna() & result["sar_up"].shift(1).isna()
        # SAR翻空：sar_down从NaN变为有值（SAR翻到价格上方，趋势转空）
        result["flip_bear"] = result["sar_down"].notna() & result["sar_down"].shift(1).isna()

        result["signal"] = 0
        # 只设置买入信号（翻多）
        result.loc[result["flip_bull"], "signal"] = 1

        # 信号持续（买入）
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)

        # 平仓只在持仓时（翻空）
        result.loc[(result["signal"] == 1) & result["flip_bear"], "signal"] = -1

        # 信号持续（含平仓）
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)
        return result
