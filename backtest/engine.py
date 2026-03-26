"""回测引擎模块"""
import logging
from typing import Dict, Any, List, Optional, Type

import pandas as pd
import numpy as np

from strategies.base import BaseStrategy
from risk.manager import RiskManager

logger = logging.getLogger("crypto_bot")


class BacktestEngine:
    """回测引擎 - 用历史数据验证策略"""

    def __init__(self, initial_balance: float = 50.0,
                 risk_params: Optional[Dict[str, Any]] = None,
                 commission_rate: float = 0.0004,
                 leverage: int = 1):
        """
        Args:
            initial_balance: 初始资金（USDT）
            risk_params: 风控参数
            commission_rate: 手续费率（币安合约默认0.04%）
            leverage: 杠杆倍数
        """
        self.initial_balance = initial_balance
        self.commission_rate = commission_rate
        self.leverage = leverage
        self.risk_manager = RiskManager(risk_params)
        self._verbose = True

    def run(self, strategy: BaseStrategy, df: pd.DataFrame,
            symbol: str = "BTCUSDT") -> Dict[str, Any]:
        """运行回测

        Args:
            strategy: 策略实例
            df: OHLCV数据，需包含 open/high/low/close/volume 列
            symbol: 交易对名称

        Returns:
            回测结果字典，包含各种指标
        """
        if df.empty or len(df) < 50:
            logger.error("数据不足，无法回测")
            return {}

        logger.info(f"开始回测: {strategy.name} | {symbol} | 数据量: {len(df)}")

        # 计算信号
        df = strategy.calculate_signals(df)

        # 模拟交易
        balance = self.initial_balance
        position = 0.0  # 持仓数量
        entry_price = 0.0
        peak_balance = self.initial_balance
        max_drawdown = 0.0
        effective_balance = self.initial_balance * self.leverage  # 杠杆后的可用资金

        trades: List[Dict] = []
        equity_curve: List[float] = [balance]

        for i in range(1, len(df)):
            row = df.iloc[i]
            price = row["close"]
            signal = row["signal"]

            # 计算当前权益（本金 + 持仓盈亏，持仓盈亏按杠杆计算）
            unrealized_pnl = (price - entry_price) * position * self.leverage if position > 0 else 0
            current_equity = balance + unrealized_pnl

            # 更新峰值和回撤
            if current_equity > peak_balance:
                peak_balance = current_equity
            drawdown = (peak_balance - current_equity) / peak_balance if peak_balance > 0 else 0
            max_drawdown = max(max_drawdown, drawdown)

            # 执行信号
            if signal == 1 and position == 0:
                # 开多（使用杠杆后的可用资金计算仓位）
                position_size = self.risk_manager.calculate_position_size(
                    effective_balance, price, self._calc_atr(df, i)
                )
                if position_size <= 0 or position_size > effective_balance:
                    continue
                quantity = position_size / price
                commission = position_size * self.commission_rate
                entry_price = price
                position = quantity
                balance -= commission  # 手续费从本金扣
                trades.append({
                    "type": "buy",
                    "price": price,
                    "quantity": quantity,
                    "value": position_size,
                    "commission": commission,
                    "index": i,
                    "timestamp": row.get("timestamp", i),
                })

            elif signal == -1 and position > 0:
                # 平多（盈亏按杠杆计算）
                pnl = (price - entry_price) * position * self.leverage
                commission = position * price * self.commission_rate
                balance += pnl - commission
                trades.append({
                    "type": "sell",
                    "price": price,
                    "quantity": position,
                    "pnl": pnl,
                    "commission": commission,
                    "index": i,
                    "timestamp": row.get("timestamp", i),
                })
                position = 0.0
                entry_price = 0.0

            # 记录权益曲线
            equity = balance + unrealized_pnl if position > 0 else balance
            equity_curve.append(equity)

        # 最终平仓（如果还有持仓）
        if position > 0:
            last_price = df.iloc[-1]["close"]
            pnl = (last_price - entry_price) * position * self.leverage
            commission = position * last_price * self.commission_rate
            balance += pnl - commission
            trades.append({
                "type": "sell",
                "price": last_price,
                "quantity": position,
                "pnl": pnl,
                "commission": commission,
                "index": len(df) - 1,
                "timestamp": df.iloc[-1].get("timestamp", len(df) - 1),
            })

        # 计算指标
        total_return = (balance - self.initial_balance) / self.initial_balance
        equity_arr = np.array(equity_curve)

        # 胜率和盈亏比
        winning_trades = [t for t in trades if t["type"] == "sell" and t.get("pnl", 0) > 0]
        losing_trades = [t for t in trades if t["type"] == "sell" and t.get("pnl", 0) <= 0]
        sell_trades = [t for t in trades if t["type"] == "sell"]

        win_rate = len(winning_trades) / len(sell_trades) if sell_trades else 0

        avg_win = np.mean([t["pnl"] for t in winning_trades]) if winning_trades else 0
        avg_loss = abs(np.mean([t["pnl"] for t in losing_trades])) if losing_trades else 1
        profit_ratio = avg_win / avg_loss if avg_loss > 0 else 0

        # 夏普比率（简化计算）
        returns = np.diff(equity_arr) / equity_arr[:-1] if len(equity_arr) > 1 else np.array([0])
        sharpe = np.mean(returns) / np.std(returns) * np.sqrt(252) if np.std(returns) > 0 else 0

        total_commission = sum(t.get("commission", 0) for t in trades)

        result = {
            "strategy": strategy.name,
            "symbol": symbol,
            "leverage": self.leverage,
            "initial_balance": self.initial_balance,
            "final_balance": round(balance, 4),
            "total_return": round(total_return * 100, 2),
            "total_pnl": round(balance - self.initial_balance, 4),
            "max_drawdown": round(max_drawdown * 100, 2),
            "sharpe_ratio": round(sharpe, 2),
            "win_rate": round(win_rate * 100, 2),
            "profit_ratio": round(profit_ratio, 2),
            "total_trades": len(sell_trades),
            "winning_trades": len(winning_trades),
            "losing_trades": len(losing_trades),
            "total_commission": round(total_commission, 4),
            "equity_curve": equity_curve,
            "trades": trades,
        }

        if self._verbose:
            self._print_result(result)
        return result

    def compare(self, strategies: List[BaseStrategy], df: pd.DataFrame,
                symbol: str = "BTCUSDT") -> List[Dict[str, Any]]:
        """对比多个策略"""
        results = []
        for strategy in strategies:
            result = self.run(strategy, df, symbol)
            if result:
                results.append(result)

        if not results:
            return results

        # 打印对比表
        print("\n" + "=" * 80)
        print("策略对比结果")
        print("=" * 80)
        print(f"{'策略':<20} {'收益率%':>8} {'最大回撤%':>10} {'夏普':>6} {'胜率%':>6} {'交易次数':>8}")
        print("-" * 80)
        for r in results:
            print(f"{r['strategy']:<20} {r['total_return']:>8.2f} {r['max_drawdown']:>10.2f} "
                  f"{r['sharpe_ratio']:>6.2f} {r['win_rate']:>6.2f} {r['total_trades']:>8}")
        print("=" * 80)

        return results

    @staticmethod
    def _calc_atr(df: pd.DataFrame, idx: int, period: int = 14) -> float:
        """计算ATR"""
        if idx < period + 1:
            return df.iloc[max(0, idx - 1)]["close"] * 0.02  # 默认2%

        high = df.iloc[idx - period:idx]["high"]
        low = df.iloc[idx - period:idx]["low"]
        close = df.iloc[idx - period - 1:idx - 1]["close"]

        tr1 = high - low
        tr2 = (high - close.values).abs()
        tr3 = (low - close.values).abs()
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        return tr.mean()

    @staticmethod
    def _print_result(result: Dict[str, Any]) -> None:
        """打印回测结果"""
        print("\n" + "=" * 50)
        print(f"回测结果: {result['strategy']} - {result['symbol']} ({result['leverage']}x杠杆)")
        print("=" * 50)
        print(f"初始资金:   {result['initial_balance']:.2f} USDT")
        print(f"杠杆倍数:   {result['leverage']}x (实际可用: {result['initial_balance'] * result['leverage']:.2f} USDT)")
        print(f"最终余额:   {result['final_balance']:.2f} USDT")
        print(f"总收益率:   {result['total_return']:.2f}%")
        print(f"总盈亏:     {result['total_pnl']:.4f} USDT")
        print(f"最大回撤:   {result['max_drawdown']:.2f}%")
        print(f"夏普比率:   {result['sharpe_ratio']:.2f}")
        print(f"胜率:       {result['win_rate']:.2f}%")
        print(f"盈亏比:     {result['profit_ratio']:.2f}")
        print(f"交易次数:   {result['total_trades']}")
        print(f"盈利次数:   {result['winning_trades']}")
        print(f"亏损次数:   {result['losing_trades']}")
        print(f"总手续费:   {result['total_commission']:.4f} USDT")
        print("=" * 50)
