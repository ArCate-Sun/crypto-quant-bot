"""网格交易策略 - 实盘限价单网格"""
import time
import logging
from typing import Dict, Any, List, Optional

import pandas as pd

from strategies.base import BaseStrategy

logger = logging.getLogger("crypto_bot")


class GridStrategy(BaseStrategy):
    """网格交易策略

    在指定价格区间内等距划分网格，每格挂限价单。
    买单成交后自动在上一格挂卖单；卖单成交后自动在下一格挂买单。

    实盘模式：通过 run_grid() 方法运行，管理限价单生命周期。
    回测模式：通过 calculate_signals() 方法生成信号。
    """

    name = "grid"
    default_params: Dict[str, Any] = {
        "upper_price": 0.0,          # 上界价格（0表示自动取当前价格*1.1）
        "lower_price": 0.0,          # 下界价格（0表示自动取当前价格*0.9）
        "grids": 10,                 # 网格数量
        "quantity_per_grid": 0.001,  # 每格数量
    }

    def __init__(self, params: Optional[Dict[str, Any]] = None):
        super().__init__(params)
        self.grid_prices: List[float] = []
        self.active_orders: Dict[str, Dict] = {}  # order_id -> order_info

    def _calculate_grid_prices(self, upper: float, lower: float, n: int) -> List[float]:
        """计算网格价格（含上下界）"""
        if n <= 0:
            return []
        step = (upper - lower) / n
        return [round(lower + step * i, 2) for i in range(n + 1)]

    def setup_grid(self, current_price: float) -> List[float]:
        """根据当前价格设置网格

        Args:
            current_price: 当前价格

        Returns:
            网格价格列表（从低到高）
        """
        upper = self.params["upper_price"] or round(current_price * 1.1, 2)
        lower = self.params["lower_price"] or round(current_price * 0.9, 2)

        if lower >= upper:
            raise ValueError(f"网格下界({lower})不能大于等于上界({upper})")

        self.grid_prices = self._calculate_grid_prices(upper, lower, self.params["grids"])
        logger.info(f"网格设置: {len(self.grid_prices)}个价位 [{self.grid_prices[0]} ~ {self.grid_prices[-1]}]")
        return self.grid_prices

    def get_grid_index(self, price: float) -> Optional[int]:
        """获取价格对应的网格索引"""
        if not self.grid_prices:
            return None
        # 找最近的网格价格
        closest = min(range(len(self.grid_prices)), key=lambda i: abs(self.grid_prices[i] - price))
        if abs(self.grid_prices[closest] - price) / price < 0.01:  # 1%容差
            return closest
        return None

    def calculate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """回测用的信号计算（简化版）"""
        result = df.copy()

        if not self.grid_prices:
            price_max = result["high"].max()
            price_min = result["low"].min()
            margin = (price_max - price_min) * 0.1
            self.grid_prices = self._calculate_grid_prices(
                price_max + margin, price_min - margin, self.params["grids"]
            )

        result["signal"] = 0
        mid_price = (self.grid_prices[0] + self.grid_prices[-1]) / 2

        for i in range(1, len(result)):
            price = result["close"].iloc[i]
            prev_price = result["close"].iloc[i - 1]
            prev_signal = result["signal"].iloc[i - 1]

            # 价格从下穿过网格线 → 做多（只在未持仓时）
            if prev_signal != 1 and price < mid_price:
                result.iloc[i, result.columns.get_loc("signal")] = 1
            # 价格从上穿过网格线 → 平仓（只在持仓时）
            elif prev_signal == 1 and price > mid_price:
                result.iloc[i, result.columns.get_loc("signal")] = -1

            # 信号持续
            if result.iloc[i, result.columns.get_loc("signal")] == 0 and prev_signal != 0:
                result.iloc[i, result.columns.get_loc("signal")] = prev_signal

        return result

    def generate_initial_orders(self, current_price: float) -> List[Dict]:
        """生成初始网格挂单

        当前价格以下的所有网格 → 挂限价买单
        当前价格以上的所有网格 → 暂不挂（等买单成交后在上一格挂卖单）

        Args:
            current_price: 当前价格

        Returns:
            订单列表
        """
        if not self.grid_prices:
            raise ValueError("请先调用 setup_grid() 设置网格")

        orders = []

        for i, price in enumerate(self.grid_prices[:-1]):  # 不包含最顶格
            if price < current_price:
                # 当前价格以下 → 挂买单
                orders.append({
                    "grid_index": i,
                    "side": "buy",
                    "price": price,
                    "amount": self.params["quantity_per_grid"],
                    "type": "limit",
                    "desc": f"网格买单 #{i} @ {price}",
                })

        logger.info(f"生成 {len(orders)} 个初始买单")
        return orders

    def on_order_filled(self, filled_order: Dict, current_price: float = 0) -> Optional[Dict]:
        """订单成交后的处理 — 生成反向订单

        Args:
            filled_order: 已成交的订单信息
            current_price: 当前价格

        Returns:
            需要下的新订单（如有），或 None
        """
        side = filled_order.get("side")
        grid_index = filled_order.get("grid_index")
        amount = self.params["quantity_per_grid"]

        if grid_index is None:
            return None

        if side == "buy":
            # 买单成交 → 在上一格挂卖单（差价就是利润）
            next_index = grid_index + 1
            if next_index < len(self.grid_prices):
                sell_price = self.grid_prices[next_index]
                logger.info(f"买单成交 #{grid_index} → 挂卖单 #{next_index} @ {sell_price}")
                return {
                    "grid_index": next_index,
                    "side": "sell",
                    "price": sell_price,
                    "amount": amount,
                    "type": "limit",
                    "reduceOnly": True,
                    "desc": f"网格卖单 #{next_index} @ {sell_price}",
                }

        elif side == "sell":
            # 卖单成交 → 在下一格挂买单
            next_index = grid_index - 1
            if next_index >= 0:
                buy_price = self.grid_prices[next_index]
                logger.info(f"卖单成交 #{grid_index} → 挂买单 #{next_index} @ {buy_price}")
                return {
                    "grid_index": next_index,
                    "side": "buy",
                    "price": buy_price,
                    "amount": amount,
                    "type": "limit",
                    "desc": f"网格买单 #{next_index} @ {buy_price}",
                }

        return None

    def get_grid_status(self) -> Dict[str, Any]:
        """获取网格运行状态"""
        total_buy_orders = sum(1 for o in self.active_orders.values() if o.get("side") == "buy")
        total_sell_orders = sum(1 for o in self.active_orders.values() if o.get("side") == "sell")
        return {
            "grid_count": len(self.grid_prices),
            "price_range": f"{self.grid_prices[0]} ~ {self.grid_prices[-1]}" if self.grid_prices else "N/A",
            "active_buy_orders": total_buy_orders,
            "active_sell_orders": total_sell_orders,
            "total_active_orders": len(self.active_orders),
            "quantity_per_grid": self.params["quantity_per_grid"],
        }
