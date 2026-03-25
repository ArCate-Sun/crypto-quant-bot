"""风控管理模块"""
import logging
from typing import Dict, Any, List, Optional

logger = logging.getLogger("crypto_bot")


class RiskManager:
    """风险管理器 - 严格控制仓位和风险"""

    def __init__(self, params: Optional[Dict[str, Any]] = None):
        """
        Args:
            params: 风控参数，可覆盖默认值
        """
        p = params or {}
        self.max_position_pct: float = p.get("max_position_pct", 0.3)
        self.max_total_position_pct: float = p.get("max_total_position_pct", 0.8)
        self.max_drawdown_pct: float = p.get("max_drawdown_pct", 0.1)
        self.default_leverage: int = p.get("max_leverage", 1)
        self.stop_loss_atr_multiplier: float = p.get("stop_loss_atr_multiplier", 2.0)
        self.max_daily_loss_pct: float = p.get("max_daily_loss_pct", 0.05)

        # 跟踪当日盈亏
        self._daily_start_balance: float = 0.0
        self._peak_balance: float = 0.0

    def set_daily_start(self, balance: float) -> None:
        """设置每日起始余额（每天重置）"""
        self._daily_start_balance = balance
        self._peak_balance = balance

    def update_peak(self, balance: float) -> None:
        """更新峰值余额"""
        if balance > self._peak_balance:
            self._peak_balance = balance

    def calculate_position_size(self, balance: float, price: float, atr: float) -> float:
        """计算仓位大小（USDT金额）

        基于ATR计算风险金额，确保单笔亏损不超过总资金的2%。

        Args:
            balance: 账户余额（USDT）
            price: 当前价格
            atr: ATR（平均真实波幅）

        Returns:
            建议开仓金额（USDT）
        """
        if atr <= 0 or price <= 0:
            logger.warning("ATR或价格异常，使用最小仓位")
            return balance * 0.05  # 默认5%仓位

        # 风险金额 = 余额的2%（保守）
        risk_amount = balance * 0.02

        # 止损距离 = ATR * multiplier
        stop_distance = atr * self.stop_loss_atr_multiplier

        # 根据止损距离计算可承受的仓位
        risk_per_unit = stop_distance / price  # 每单位亏损比例
        if risk_per_unit <= 0:
            return balance * 0.05

        position_value = risk_amount / risk_per_unit

        # 不超过单笔上限
        max_position = balance * self.max_position_pct
        position_value = min(position_value, max_position)

        # 不低于最小单位（约1 USDT）
        position_value = max(position_value, 1.0)

        return round(position_value, 2)

    def check_risk(self, balance: float, positions: List[Dict[str, Any]],
                   orders: Optional[List[Dict]] = None) -> bool:
        """检查是否允许开仓

        Args:
            balance: 当前余额
            positions: 当前持仓列表，每个包含 'notional' (USDT价值)
            orders: 当前挂单列表

        Returns:
            True=允许开仓, False=不允许
        """
        # 计算已用保证金
        total_position = sum(
            abs(float(p.get("notional", 0) or p.get("value", 0)))
            for p in positions
        )

        # 总持仓占比检查
        if balance > 0 and total_position / balance > self.max_total_position_pct:
            logger.warning(f"总持仓占比 {total_position / balance:.1%} 超限 "
                          f"({self.max_total_position_pct:.1%})")
            return False

        # 回撤检查
        if self._peak_balance > 0:
            drawdown = (self._peak_balance - balance) / self._peak_balance
            if drawdown > self.max_drawdown_pct:
                logger.warning(f"回撤 {drawdown:.1%} 超限 ({self.max_drawdown_pct:.1%})，禁止开仓")
                return False

        return True

    def should_stop_trading(self, daily_pnl: float, total_balance: float) -> bool:
        """检查是否应该停止交易

        Args:
            daily_pnl: 当日盈亏（USDT，正为盈利）
            total_balance: 当前总余额

        Returns:
            True=应该停止, False=可以继续
        """
        if self._daily_start_balance <= 0:
            return False

        daily_loss_pct = -daily_pnl / self._daily_start_balance if daily_pnl < 0 else 0

        # 单日亏损超限
        if daily_loss_pct >= self.max_daily_loss_pct:
            logger.warning(f"单日亏损 {daily_loss_pct:.1%} 超限 "
                          f"({self.max_daily_loss_pct:.1%})，停止交易")
            return True

        # 总回撤超限
        if self._peak_balance > 0:
            drawdown = (self._peak_balance - total_balance) / self._peak_balance
            if drawdown >= self.max_drawdown_pct:
                logger.warning(f"总回撤 {drawdown:.1%} 超限，停止交易")
                return True

        return False

    def get_stop_loss_price(self, entry_price: float, atr: float, side: str = "long") -> float:
        """计算止损价格

        Args:
            entry_price: 入场价
            atr: ATR值
            side: long/short

        Returns:
            止损价格
        """
        if side == "long":
            return entry_price - atr * self.stop_loss_atr_multiplier
        else:
            return entry_price + atr * self.stop_loss_atr_multiplier
