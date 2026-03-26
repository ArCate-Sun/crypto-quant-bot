"""定时调度器 - 竞赛选优 + 自动实盘交易"""
import asyncio
import json
import logging
import os
import time
import yaml
from datetime import datetime, timedelta
from typing import Optional, Dict, Any

from optimizer.runner import OptimizerRunner
from optimizer.db import OptimizerDB

logger = logging.getLogger("crypto_bot.optimizer")


class StrategyScheduler:
    """策略自动调度器

    流程:
    1. 竞赛选出最优策略 → 写入 config.yaml
    2. 用该策略启动实盘交易循环
    3. 每隔 interval_hours 重新竞赛，如有更优策略则切换（先平仓再换新策略）
    """

    def __init__(self, config_path: str = "config.yaml"):
        self.config_path = config_path
        self.config = self._load_config()
        self.db = OptimizerDB(
            self.config.get("optimizer", {}).get("db_path", "data/optimizer.db")
        )
        self.runner = OptimizerRunner(self.config, self.db)
        self.interval_hours = self.config.get("optimizer", {}).get("interval_hours", 24)
        self.symbol = self.config.get("trading", {}).get("symbols", ["ETHUSDT"])[0]
        self.state_path = self.config.get("optimizer", {}).get(
            "state_path", "data/optimizer_state.json"
        )
        os.makedirs(os.path.dirname(self.state_path), exist_ok=True)

        # 交易循环控制
        self._should_stop_trading = False
        self._strategy_changed = False

    def _load_config(self) -> dict:
        with open(self.config_path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}

    def _save_state(self, state: dict) -> None:
        with open(self.state_path, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)

    def _load_state(self) -> dict:
        if os.path.exists(self.state_path):
            with open(self.state_path, "r", encoding="utf-8") as f:
                return json.load(f)
        return {"last_run": None, "last_decision": None}

    def _apply_strategy(self, strategy_name: str, params: dict) -> bool:
        """写入配置文件"""
        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                cfg = yaml.safe_load(f) or {}
            old_name = cfg.get("strategy", {}).get("name", "?")
            cfg["strategy"] = {"name": strategy_name, "params": params}
            with open(self.config_path, "w", encoding="utf-8") as f:
                yaml.dump(cfg, f, default_flow_style=False, allow_unicode=True, sort_keys=False)
            if old_name != strategy_name:
                logger.info(f"策略切换: {old_name} → {strategy_name}")
            else:
                logger.info(f"策略保持: {strategy_name} (参数可能已更新)")
            return True
        except Exception as e:
            logger.error(f"写配置失败: {e}")
            return False

    def run_optimization(self) -> Optional[Dict[str, Any]]:
        """运行一次竞赛，返回最优策略信息"""
        now = datetime.now()
        run_id = now.strftime("%Y%m%d_%H%M%S")
        logger.info(f"--- 竞赛开始 | {now.strftime('%H:%M:%S')} ---")

        try:
            result = self.runner.run_optimization(run_id)
        except Exception as e:
            logger.error(f"竞赛异常: {e}", exc_info=True)
            self.db.finish_run(run_id, 0, 0, error=str(e))
            return None

        if "error" in result:
            return None

        best = result.get("best_strategy")
        params = result.get("best_params")
        score = result.get("best_score")

        if not best:
            logger.warning("未选出策略，维持当前")
            return None

        self._apply_strategy(best, params)

        state = self._load_state()
        state["last_run"] = now.isoformat()
        state["last_decision"] = {
            "strategy": best, "params": params,
            "score": score, "run_id": run_id,
            "reason": result.get("reason", ""),
        }
        self._save_state(state)
        logger.info(f"竞赛完成 | 最优: {best} ({score})")

        return result

    async def _trade_loop(self) -> None:
        """实盘交易循环（异步）
        
        每轮循环重新读配置，这样竞赛换了策略后下一轮自动生效。
        """
        import pandas as pd
        from exchange import BinanceExchange
        from risk.manager import RiskManager
        from utils.notifier import Notifier
        from main import STRATEGIES

        cfg = self._load_config()
        is_testnet = cfg.get("exchange", {}).get("testnet", True)
        exchange_cfg = cfg.get("exchange", {})
        symbols = cfg.get("trading", {}).get("symbols", [self.symbol])
        timeframe = cfg.get("trading", {}).get("timeframe", "15m")
        leverage = min(
            int(cfg.get("trading", {}).get("leverage", 1)),
            int(cfg.get("risk", {}).get("max_leverage", 1))
        )
        risk_mgr = RiskManager(cfg.get("risk", {}))
        notifier = Notifier()

        exchange = BinanceExchange(
            api_key=exchange_cfg.get("api_key", ""),
            api_secret=exchange_cfg.get("api_secret", ""),
            testnet=is_testnet,
            proxies=exchange_cfg.get("proxies"),
        )

        try:
            exchange.load_markets()
            for sym in symbols:
                try:
                    exchange.set_leverage(leverage, sym)
                except Exception as e:
                    logger.warning(f"设杠杆失败 {sym}: {e}")

            balance_data = exchange.fetch_balance()
            usdt_balance = float(balance_data.get("USDT", {}).get("free", 0))
            risk_mgr.set_daily_start(usdt_balance)

            current_strategy_name = None
            strategy_instance = None

            check_interval = 60  # 秒
            next_competition = datetime.now() + timedelta(hours=self.interval_hours)

            logger.info(f"实盘启动 | {self.symbol} | {timeframe} | {leverage}x | 余额: {usdt_balance:.2f}")
            logger.info(f"下次竞赛: {next_competition.strftime('%m-%d %H:%M')}")

            while True:
                # 检查是否该重新竞赛
                if datetime.now() >= next_competition:
                    logger.info("竞赛时间到，暂停交易重新选策略...")
                    self._should_stop_trading = True

                    # 等待外部竞赛完成
                    await asyncio.sleep(5)
                    # 重新读配置
                    cfg = self._load_config()
                    new_strat = cfg.get("strategy", {}).get("name", current_strategy_name)
                    new_params = cfg.get("strategy", {}).get("params", {})
                    leverage = min(
                        int(cfg.get("trading", {}).get("leverage", leverage)),
                        int(cfg.get("risk", {}).get("max_leverage", leverage))
                    )

                    # 如果策略变了，先平仓
                    if new_strat != current_strategy_name and current_strategy_name:
                        logger.info(f"策略变更: {current_strategy_name} → {new_strat}，先平仓...")
                        for sym in symbols:
                            try:
                                positions = exchange.fetch_positions([sym])
                                for pos in positions:
                                    if pos["side"] == "long":
                                        exchange.create_order(
                                            symbol=sym, order_type="market", side="sell",
                                            amount=float(pos["contracts"]),
                                            params={"reduceOnly": True}
                                        )
                                        logger.info(f"平仓 {sym}: {pos['contracts']}")
                            except Exception as e:
                                logger.error(f"平仓失败: {e}")

                    # 加载新策略
                    if new_strat in STRATEGIES:
                        strategy_instance = STRATEGIES[new_strat](new_params)
                        current_strategy_name = new_strat
                        logger.info(f"加载新策略: {new_strat} {new_params}")

                    # 刷新余额
                    try:
                        balance_data = exchange.fetch_balance()
                        usdt_balance = float(balance_data.get("USDT", {}).get("free", 0))
                        risk_mgr.set_daily_start(usdt_balance)
                    except Exception:
                        pass

                    next_competition = datetime.now() + timedelta(hours=self.interval_hours)
                    self._should_stop_trading = False
                    logger.info(f"交易继续 | 下次竞赛: {next_competition.strftime('%m-%d %H:%M')}")
                    notifier.send("策略切换", f"新策略: {new_strat} | 参数: {new_params}")

                if self._should_stop_trading:
                    await asyncio.sleep(5)
                    continue

                # 正常交易逻辑
                await asyncio.sleep(check_interval)

                if not strategy_instance:
                    continue

                if risk_mgr.should_stop_trading(0, usdt_balance):
                    logger.warning("风控暂停")
                    await asyncio.sleep(300)
                    continue

                for sym in symbols:
                    try:
                        ohlcv = exchange.fetch_ohlcv(sym, timeframe, limit=200)
                        if not ohlcv:
                            continue

                        df = pd.DataFrame(ohlcv, columns=["timestamp", "open", "high", "low", "close", "volume"])
                        df_with_signal = strategy_instance.calculate_signals(df)
                        if df_with_signal.empty:
                            continue

                        latest_signal = int(df_with_signal["signal"].iloc[-1])
                        current_price = float(df_with_signal["close"].iloc[-1])

                        positions = exchange.fetch_positions([sym])
                        has_long = any(p["side"] == "long" for p in positions)

                        if not risk_mgr.check_risk(usdt_balance, positions):
                            continue

                        if latest_signal == 1 and not has_long:
                            atr = current_price * 0.02
                            pos_size = risk_mgr.calculate_position_size(usdt_balance, current_price, atr)
                            amount = round(pos_size / current_price, 6)
                            if amount > 0 and pos_size >= 1:
                                exchange.create_order(
                                    symbol=sym, order_type="market",
                                    side="buy", amount=amount
                                )
                                logger.info(f"开多 {sym} | {current_price} | {amount}")
                                notifier.notify_order(sym, "BUY", current_price, amount, "market")

                        elif latest_signal == -1 and has_long:
                            for pos in positions:
                                if pos["side"] == "long":
                                    exchange.create_order(
                                        symbol=sym, order_type="market", side="sell",
                                        amount=float(pos["contracts"]),
                                        params={"reduceOnly": True}
                                    )
                                    logger.info(f"平仓 {sym} | {current_price} | {pos['contracts']}")
                                    notifier.notify_order(sym, "SELL", current_price,
                                                         float(pos["contracts"]), "market")

                    except Exception as e:
                        logger.error(f"交易错误 {sym}: {e}")

        except asyncio.CancelledError:
            logger.info("交易循环被取消")
        except Exception as e:
            logger.error(f"交易循环异常: {e}", exc_info=True)
        finally:
            exchange.close()

    def run_once(self) -> Dict[str, Any]:
        """只跑一次竞赛，不启动交易（用于测试）"""
        result = self.run_optimization()
        if result:
            return result
        return {"error": "竞赛未选出策略"}

    def run_loop(self) -> None:
        """主循环: 竞赛 → 交易 → 定时重新竞赛 → 切换 → 继续..."""
        logger.info(f"调度器启动 | {self.symbol} | 每{self.interval_hours}h竞赛")

        try:
            # 首次竞赛
            result = self.run_optimization()
            if not result or "error" in result:
                logger.warning("首次竞赛失败，使用配置文件中的策略")

            # 启动实盘交易（内含定时重新竞赛逻辑）
            logger.info("启动实盘交易...")
            asyncio.run(self._trade_loop())

        except KeyboardInterrupt:
            logger.info("收到停止信号")
        finally:
            self.runner.close()
            logger.info("调度器已停止")
