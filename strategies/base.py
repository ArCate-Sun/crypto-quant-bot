"""策略基类模块"""
from abc import ABC, abstractmethod
from typing import Dict, Any, Optional

import pandas as pd


class BaseStrategy(ABC):
    """交易策略抽象基类"""

    name: str = "base"
    # 默认参数，子类覆盖
    default_params: Dict[str, Any] = {}

    def __init__(self, params: Optional[Dict[str, Any]] = None):
        """初始化策略

        Args:
            params: 策略参数，会覆盖默认值
        """
        self.params = {**self.default_params, **(params or {})}

    @abstractmethod
    def calculate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算交易信号

        Args:
            df: 包含 OHLCV 数据的 DataFrame，至少需要 open/high/low/close/volume 列

        Returns:
            原始 df 增加 signal 列: 1=买入(做多), -1=卖出(平仓), 0=持有
        """
        pass

    def get_param_names(self) -> list:
        """返回所有可调参数名"""
        return list(self.params.keys())

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(params={self.params})"
