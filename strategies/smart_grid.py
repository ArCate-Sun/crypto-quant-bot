"""智能网格策略 - 趋势过滤 + 网格交易"""
import time
import logging
from typing import Dict, Any, List, Optional

import pandas as pd
import numpy as np

from strategies.base import BaseStrategy

logger = logging.getLogger("crypto_bot")


class SmartGridStrategy(BaseStrategy):
    """智能网格策略

    结合双均线趋势判断 + 网格交易：
    - 震荡行情（无明确趋势）→ 开启网格，低买高卖赚差价
    - 上升趋势 → 网格偏多（买单多、卖单少，持仓跟进趋势）
    - 下降趋势 → 暂停网格买单，只挂卖单清仓，等待企稳
    - 止损价兜底 → 跌破止损线全部平仓认赔

    优点：在网格最适合的震荡市里正常运行，单边趋势时自动规避风险。
    """

    name = "smart_grid"
    default_params: Dict[str, Any] = {
        # 网格参数
        "upper_price": 0.0,          # 网格上限（0=自动）
        "lower_price": 0.0,          # 网格下限（0=自动）
        "grids": 10,                 # 网格数量
        "quantity_per_grid": 0.001,  # 每格数量

        # 趋势判断参数
        "fast_ma": 7,                # 快线周期
        "slow_ma": 25,               # 慢线周期
        "trend_check_candles": 5,    # 用最近几根K线判断趋势

        # 止损参数
        "stop_loss_price": 0.0,      # 止损价（0=不设）

        # 模式控制
        "check_interval": 30,        # 检查间隔（秒）
    }

    def __init__(self, params: Optional[Dict[str, Any]] = None):
        super().__init__(params)
        self.grid_prices: List[float] = []
        self.active_orders: Dict[str, Dict] = {}
        self.current_trend: str = "unknown"  # up / down / sideways
        self.grid_active: bool = False

    # ==================== 趋势判断 ====================

    def detect_trend(self, df: pd.DataFrame) -> str:
        """判断当前趋势

        Args:
            df: 至少需要 slow_ma + trend_check_candles 根K线

        Returns:
            "up" / "down" / "sideways"
        """
        needed = self.params["slow_ma"] + self.params["trend_check_candles"]
        if len(df) < needed:
            logger.warning(f"K线数据不足（需要{needed}根，当前{len(df)}根），默认震荡")
            return "sideways"

        close = df["close"]

        # 计算均线
        fast_ema = close.ewm(span=self.params["fast_ma"], adjust=False).mean()
        slow_ema = close.ewm(span=self.params["slow_ma"], adjust=False).mean()

        latest_fast = fast_ema.iloc[-1]
        latest_slow = slow_ema.iloc[-1]
        prev_fast = fast_ema.iloc[-1 - self.params["trend_check_candles"]]
        prev_slow = slow_ema.iloc[-1 - self.params["trend_check_candles"]]

        # 均线间距（用百分比消除量纲）
        ma_gap_pct = (latest_fast - latest_slow) / latest_slow * 100

        # 均线斜率（最近几根的变化方向）
        fast_slope = (latest_fast - prev_fast) / prev_fast * 100
        slow_slope = (latest_slow - prev_slow) / prev_slow * 100

        # 判断逻辑
        if ma_gap_pct > 0.5 and fast_slope > 0.1:
            return "up"
        elif ma_gap_pct < -0.5 and fast_slope < -0.1:
            return "down"
        else:
            return "sideways"

    def should_adjust_grid(self, prev_trend: str, new_trend: str) -> bool:
        """判断是否需要调整网格"""
        if prev_trend == new_trend:
            return False
        # 趋势变化时需要调整
        if prev_trend in ("up", "down") and new_trend == "sideways":
            return True
        if new_trend in ("up", "down") and prev_trend == "sideways":
            return True
        # 从涨转跌或跌转涨
        if prev_trend != new_trend:
            return True
        return False

    # ==================== 网格管理 ====================

    def _calculate_grid_prices(self, upper: float, lower: float, n: int) -> List[float]:
        if n <= 0:
            return []
        step = (upper - lower) / n
        return [round(lower + step * i, 2) for i in range(n + 1)]

    def setup_grid(self, current_price: float, trend: str) -> List[float]:
        """根据趋势和价格设置网格

        上升趋势：网格整体上移，重心偏上
        下降趋势：网格整体下移，重心偏下
        震荡行情：标准网格
        """
        base_offset = 0.1  # 基础偏移10%

        if trend == "up":
            lower_pct = current_price * (1 - base_offset * 0.5)   # 下界只偏5%
            upper_pct = current_price * (1 + base_offset * 1.5)   # 上界偏15%
            logger.info(f"上升趋势网格: 重心偏上 [{round(lower_pct, 2)} ~ {round(upper_pct, 2)}]")
        elif trend == "down":
            lower_pct = current_price * (1 - base_offset * 1.5)
            upper_pct = current_price * (1 + base_offset * 0.5)
            logger.info(f"下降趋势网格: 重心偏下 [{round(lower_pct, 2)} ~ {round(upper_pct, 2)}]")
        else:
            lower_pct = current_price * (1 - base_offset)
            upper_pct = current_price * (1 + base_offset)

        upper = self.params["upper_price"] or round(upper_pct, 2)
        lower = self.params["lower_price"] or round(lower_pct, 2)

        if lower >= upper:
            logger.error(f"网格范围无效: lower({lower}) >= upper({upper})")
            return []

        self.grid_prices = self._calculate_grid_prices(upper, lower, self.params["grids"])
        self.grid_active = True
        logger.info(f"网格设置: {len(self.grid_prices)}个价位 [{self.grid_prices[0]} ~ {self.grid_prices[-1]}]")
        return self.grid_prices

    def generate_orders(self, current_price: float, trend: str) -> List[Dict]:
        """根据趋势生成挂单

        震荡/上升：正常挂买单
        下降：只挂卖单（不追加买单），减仓避险
        """
        if not self.grid_prices:
            return []

        orders = []

        for i, price in enumerate(self.grid_prices[:-1]):
            if trend == "down":
                # 下降趋势：不挂新买单，只挂卖单
                continue

            if price < current_price:
                # 上升趋势时，更密的买单（多买）
                if trend == "up" and i < len(self.grid_prices) - 3:
                    # 额外增加一些买单
                    mid_price = (self.grid_prices[i] + self.grid_prices[i + 1]) / 2
                    if mid_price < current_price:
                        orders.append({
                            "grid_index": f"{i}-mid",
                            "side": "buy",
                            "price": round(mid_price, 2),
                            "amount": self.params["quantity_per_grid"] * 0.5,
                            "type": "limit",
                            "desc": f"趋势买单(密) #{i} @ {round(mid_price, 2)}",
                        })

                orders.append({
                    "grid_index": i,
                    "side": "buy",
                    "price": price,
                    "amount": self.params["quantity_per_grid"],
                    "type": "limit",
                    "desc": f"网格买单 #{i} @ {price}",
                })

        if not orders and trend != "down":
            logger.warning("没有生成任何买单")

        logger.info(f"趋势={trend} | 生成 {len(orders)} 个挂单")
        return orders

    def on_order_filled(self, filled_order: Dict) -> Optional[Dict]:
        """订单成交后的处理"""
        side = filled_order.get("side")
        grid_index = filled_order.get("grid_index")
        amount = self.params["quantity_per_grid"]

        if grid_index is None:
            return None

        # 解析网格索引（可能是整数或 "i-mid" 格式）
        if isinstance(grid_index, str) and "-" in grid_index:
            base_idx = int(grid_index.split("-")[0])
            # 密集买单成交，正常挂在下一格
            actual_amount = self.params["quantity_per_grid"] * 0.5
        else:
            base_idx = int(grid_index)
            actual_amount = amount

        if side == "buy":
            next_index = base_idx + 1
            if next_index < len(self.grid_prices):
                sell_price = self.grid_prices[next_index]
                logger.info(f"买单成交 #{base_idx} → 挂卖单 #{next_index} @ {sell_price}")
                return {
                    "grid_index": next_index,
                    "side": "sell",
                    "price": sell_price,
                    "amount": actual_amount,
                    "type": "limit",
                    "reduceOnly": True,
                    "desc": f"网格卖单 #{next_index} @ {sell_price}",
                }

        elif side == "sell":
            # 卖单成交 → 只在非下跌趋势时补买单
            if self.current_trend != "down":
                next_index = base_idx - 1
                if next_index >= 0:
                    buy_price = self.grid_prices[next_index]
                    logger.info(f"卖单成交 #{base_idx} → 挂买单 #{next_index} @ {buy_price}")
                    return {
                        "grid_index": next_index,
                        "side": "buy",
                        "price": buy_price,
                        "amount": actual_amount,
                        "type": "limit",
                        "desc": f"网格买单 #{next_index} @ {buy_price}",
                    }
            else:
                logger.info(f"卖单成交 #{base_idx} | 下降趋势，不补买单")

        return None

    def check_stop_loss(self, current_price: float) -> bool:
        """检查是否触发止损"""
        stop_loss = self.params.get("stop_loss_price", 0)
        if stop_loss and current_price <= stop_loss:
            logger.warning(f"触发止损! 当前价 {current_price} <= 止损价 {stop_loss}")
            return True
        return False

    # ==================== 回测兼容 ====================

    def calculate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """回测用信号（简化：震荡做多，趋势空仓）"""
        result = df.copy()
        result["signal"] = 0

        fast_ema = result["close"].ewm(span=self.params["fast_ma"], adjust=False).mean()
        slow_ema = result["close"].ewm(span=self.params["slow_ma"], adjust=False).mean()

        for i in range(1, len(result)):
            trend = "sideways"
            gap = (fast_ema.iloc[i] - slow_ema.iloc[i]) / slow_ema.iloc[i] * 100
            if gap > 0.5:
                trend = "up"
            elif gap < -0.5:
                trend = "down"

            if trend == "sideways":
                result.iloc[i, result.columns.get_loc("signal")] = 1  # 震荡做多
            elif trend == "down":
                result.iloc[i, result.columns.get_loc("signal")] = -1  # 下跌平仓
            # 上涨时保持当前仓位

            # 持续信号
            prev = result.iloc[i - 1]["signal"]
            curr = result.iloc[i]["signal"]
            if curr == 0 and prev != 0:
                result.iloc[i, result.columns.get_loc("signal")] = prev

        return result

    def get_status(self) -> Dict[str, Any]:
        """获取运行状态"""
        total_buy = sum(1 for o in self.active_orders.values() if o.get("side") == "buy")
        total_sell = sum(1 for o in self.active_orders.values() if o.get("side") == "sell")

        trend_cn = {"up": "📈 上升", "down": "📉 下降", "sideways": "↔️ 震荡", "unknown": "❓ 未知"}

        return {
            "trend": f"{trend_cn.get(self.current_trend, self.current_trend)}",
            "grid_active": self.grid_active,
            "price_range": f"{self.grid_prices[0]} ~ {self.grid_prices[-1]}" if self.grid_prices else "N/A",
            "buy_orders": total_buy,
            "sell_orders": total_sell,
            "total_orders": len(self.active_orders),
        }
