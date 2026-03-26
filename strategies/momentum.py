"""多币种动量轮动策略"""
from typing import Dict, Any, List

import pandas as pd


from strategies.base import BaseStrategy


class MomentumStrategy(BaseStrategy):
    """多币种动量轮动策略

    计算所有币种过去N个周期的涨幅，做多排名前K的币种，定期调仓。
    注意：此策略需要多个币种的数据，通过 calculate_signals_multi 调用。
    单币种 calculate_signals 也能用，只是退化为单币种动量。
    """

    name = "momentum"
    default_params: Dict[str, Any] = {
        "lookback": 168,       # 回看周期数（15m * 168 ≈ 7天）
        "top_k": 3,            # 做多前K名
        "rebalance_interval": 96,  # 调仓间隔（15m * 96 ≈ 24小时）
    }

    def calculate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """单币种信号计算（动量>0则做多）"""
        result = df.copy()
        lookback = self.params["lookback"]

        # 计算过去N个周期的涨跌幅
        result["momentum"] = result["close"].pct_change(lookback)

        result["signal"] = 0
        # 只设置买入信号
        result.loc[result["momentum"] > 0, "signal"] = 1

        # 持续买入
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)

        # 平仓只在持仓时
        result.loc[(result["signal"] == 1) & (result["momentum"] < -0.05), "signal"] = -1
        result["signal"] = result["signal"].replace(0, float("nan")).ffill().fillna(0).astype(int)
        return result

    def calculate_signals_multi(self, data_dict: Dict[str, pd.DataFrame]) -> Dict[str, pd.DataFrame]:
        """多币种联合计算信号

        Args:
            data_dict: {symbol: DataFrame} 多个币种的OHLCV数据

        Returns:
            {symbol: DataFrame} 带有signal列的数据
        """
        lookback = self.params["lookback"]
        top_k = self.params["top_k"]
        rebalance_interval = self.params["rebalance_interval"]

        # 确保所有DataFrame长度一致
        max_len = max(len(df) for df in data_dict.values())
        symbols = list(data_dict.keys())

        # 对每个时间点计算所有币种的动量排名
        results = {}
        signals_dict: Dict[str, pd.Series] = {}

        for symbol, df in data_dict.items():
            result = df.copy()
            result["momentum"] = result["close"].pct_change(lookback)
            results[symbol] = result
            signals_dict[symbol] = pd.Series(0, index=result.index)

        # 遍历每个时间点（按rebalance_interval步进）
        for symbol in symbols:
            df = results[symbol]
            current_signal = 0
            last_rebalance = -rebalance_interval  # 确保第一次就调仓

            for i in range(max_len):
                if i < lookback:
                    signals_dict[symbol].iloc[i] = 0
                    continue

                # 检查是否到了调仓时间
                if (i - last_rebalance) >= rebalance_interval:
                    last_rebalance = i

                    # 计算所有币种在该时间点的动量
                    momentums = {}
                    for sym, res_df in results.items():
                        if i < len(res_df):
                            mom = res_df["momentum"].iloc[i]
                            if pd.notna(mom):
                                momentums[sym] = mom

                    # 排序，取前top_k
                    sorted_syms = sorted(momentums, key=momentums.get, reverse=True)
                    top_symbols = set(sorted_syms[:top_k])

                    current_signal = 1 if symbol in top_symbols else -1

                signals_dict[symbol].iloc[i] = current_signal

        for symbol in symbols:
            results[symbol]["signal"] = signals_dict[symbol].astype(int)

        return results
