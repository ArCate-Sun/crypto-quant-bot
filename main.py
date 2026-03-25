"""加密货币量化交易系统 - CLI入口"""
import asyncio
import os
import sys
from typing import Optional

import click
import yaml

from utils.logger import setup_logger
from utils.notifier import Notifier
from strategies.ma_cross import MACrossStrategy
from strategies.rsi_bollinger import RSIBollingerStrategy
from strategies.macd_combo import MACDComboStrategy
from strategies.momentum import MomentumStrategy
from strategies.grid import GridStrategy
from strategies.smart_grid import SmartGridStrategy
from risk.manager import RiskManager
from backtest.engine import BacktestEngine
from data.fetcher import DataFetcher

# 策略注册表
STRATEGIES = {
    "ma_cross": MACrossStrategy,
    "rsi_bollinger": RSIBollingerStrategy,
    "macd_combo": MACDComboStrategy,
    "momentum": MomentumStrategy,
    "grid": GridStrategy,
    "smart_grid": SmartGridStrategy,
}


def load_config(config_path: str) -> dict:
    """加载配置文件"""
    if not os.path.exists(config_path):
        click.echo(f"配置文件不存在: {config_path}", err=True)
        click.echo("请复制 config.yaml.example 为 config.yaml 并填写配置")
        sys.exit(1)
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


@click.group()
@click.option("--config", "-c", default="config.yaml", help="配置文件路径")
@click.pass_context
def cli(ctx: click.Context, config: str) -> None:
    """🔮 加密货币量化交易系统 - 币安永续合约"""
    ctx.ensure_object(dict)
    ctx.obj["config_path"] = config


@cli.command("list-strategies")
def list_strategies() -> None:
    """列出所有可用策略"""
    click.echo("\n可用策略:")
    click.echo("=" * 50)
    for name, cls in STRATEGIES.items():
        strategy = cls()
        click.echo(f"  {name:<20} 参数: {strategy.get_param_names()}")
    click.echo("=" * 50)


@cli.command()
@click.option("--strategy", "-s", required=True, type=click.Choice(list(STRATEGIES.keys())),
              help="策略名称")
@click.option("--symbol", default="BTCUSDT", help="交易对")
@click.option("--start", default=None, help="起始日期 YYYY-MM-DD")
@click.option("--end", default=None, help="结束日期 YYYY-MM-DD")
@click.option("--timeframe", "-tf", default="15m", help="K线周期")
@click.option("--initial-balance", default=50.0, help="初始资金(USDT)")
def backtest(strategy: str, symbol: str, start: Optional[str],
             end: Optional[str], timeframe: str, initial_balance: float) -> None:
    """回测策略"""
    setup_logger()
    click.echo(f"🧪 回测模式 | 策略: {strategy} | 币种: {symbol}")

    strategy_cls = STRATEGIES[strategy]
    strat = strategy_cls()

    # 从配置文件读取代理设置
    _cfg = {}
    _cfg_path = os.path.join(os.path.dirname(__file__) or ".", "config.yaml")
    if os.path.exists(_cfg_path):
        with open(_cfg_path, "r", encoding="utf-8") as f:
            _cfg = yaml.safe_load(f) or {}

    proxies = None
    _proxies = _cfg.get("exchange", {}).get("proxies")
    if _proxies:
        proxies = {k.lower(): v for k, v in _proxies.items()}

    # 从配置读取杠杆
    leverage = int(_cfg.get("trading", {}).get("leverage", 1))
    risk_leverage = int(_cfg.get("risk", {}).get("max_leverage", leverage))
    leverage = min(leverage, risk_leverage)

    fetcher = DataFetcher(testnet=False, proxies=proxies)

    try:
        click.echo(f"📥 下载数据: {symbol} {timeframe} {start or '全部'} ~ {end or '最新'}...")
        df = fetcher.fetch_ohlcv(symbol, timeframe, start, end)

        if df.empty:
            click.echo("❌ 未获取到数据，请检查参数或网络", err=True)
            return

        click.echo(f"✅ 获取 {len(df)} 条数据")
        click.echo(f"⚡ 杠杆: {leverage}x | 初始资金: {initial_balance} USDT | 实际可用: {initial_balance * leverage} USDT")

        engine = BacktestEngine(initial_balance=initial_balance, leverage=leverage)
        engine.run(strat, df, symbol)
    finally:
        fetcher.close()


@cli.command()
@click.option("--strategy", "-s", required=False, help="策略名称（不指定则用配置文件）")
@click.option("--config", "-c", default="config.yaml", help="配置文件路径")
@click.pass_context
def run(ctx: click.Context, strategy: Optional[str], config: str) -> None:
    """实盘运行（请谨慎！）"""


def _run_grid(cfg: dict, is_testnet: bool, exchange_cfg: dict,
              strat_params: dict, risk_params: dict, symbols: list,
              leverage: int, risk_mgr: RiskManager) -> None:
    """网格/智能网格策略专用运行模式（同步）"""
    from exchange import BinanceExchange
    from strategies.grid import GridStrategy
    from strategies.smart_grid import SmartGridStrategy

    strategy_name = cfg.get("strategy", {}).get("name", "grid")
    is_smart = strategy_name == "smart_grid"
    strategy = SmartGridStrategy(strat_params) if is_smart else GridStrategy(strat_params)
    exchange = BinanceExchange(
        api_key=exchange_cfg.get("api_key", ""),
        api_secret=exchange_cfg.get("api_secret", ""),
        testnet=is_testnet,
        proxies=exchange_cfg.get("proxies")
    )

    try:
        exchange.load_markets()

        for sym in symbols:
            try:
                exchange.set_leverage(leverage, sym)
            except Exception as e:
                logger.warning(f"设置杠杆失败 {sym}: {e}")

        balance_data = exchange.fetch_balance()
        usdt_balance = float(balance_data.get("USDT", {}).get("free", 0))
        risk_mgr.set_daily_start(usdt_balance)

        notifier.send("网格系统启动", f"余额: {usdt_balance:.2f} USDT | 杠杆: {leverage}x")
        logger.info(f"初始余额: {usdt_balance:.2f} USDT | 交易对: {symbols} | 杠杆: {leverage}x")

        for sym in symbols:
            logger.info(f"======= 初始化网格: {sym} =======")

            # 获取当前价格
            ticker = exchange.fetch_ticker(sym)
            current_price = float(ticker["last"])
            logger.info(f"当前价格: {current_price}")

            # 趋势判断（智能网格）
            trend = "sideways"
            if is_smart:
                ohlcv = exchange.fetch_ohlcv(sym, "1h", limit=50)
                if ohlcv:
                    import pandas as pd
                    df = pd.DataFrame(ohlcv, columns=["timestamp", "open", "high", "low", "close", "volume"])
                    trend = strategy.detect_trend(df)
                    logger.info(f"趋势判断: {trend}")
                strategy.current_trend = trend

            # 设置网格
            grid_prices = strategy.setup_grid(current_price, trend)

            # 生成初始挂单
            orders_to_place = strategy.generate_orders(current_price, trend)

            # 撤掉该币种所有未成交的挂单（避免重复）
            try:
                open_orders = exchange.fetch_open_orders(sym)
                for oo in open_orders:
                    try:
                        exchange.cancel_order(oo["id"], sym)
                        logger.info(f"撤旧单: {oo['id']}")
                    except Exception as e:
                        logger.warning(f"撤单失败 {oo['id']}: {e}")
            except Exception as e:
                logger.warning(f"查询挂单失败: {e}")

            # 挂初始买单
            placed_orders = {}  # order_id -> order_info
            for order_info in orders_to_place:
                try:
                    order = exchange.create_order(
                        symbol=sym,
                        order_type="limit",
                        side=order_info["side"],
                        amount=order_info["amount"],
                        price=order_info["price"],
                        params={}
                    )
                    placed_orders[order["id"]] = order_info
                    strategy.active_orders[order["id"]] = order_info
                    logger.info(f"挂单成功: {order_info['desc']} | 订单ID: {order['id']}")
                except Exception as e:
                    logger.error(f"挂单失败 {order_info['desc']}: {e}")

            click.echo(f"✅ 网格初始化完成: {sym} | 挂单数: {len(placed_orders)}")
            check_interval = strategy.params.get("check_interval", 30)
            click.echo(f"🔄 {'智能' if is_smart else ''}网格运行中 (每{check_interval}秒检查, Ctrl+C 退出)...")

            # 主循环：监控成交
            while True:
                try:
                    import time
                    time.sleep(check_interval)

                    # 智能网格：定期重新判断趋势
                    trend_changed = False
                    if is_smart:
                        try:
                            ohlcv = exchange.fetch_ohlcv(sym, "1h", limit=50)
                            if ohlcv:
                                import pandas as pd
                                df = pd.DataFrame(ohlcv, columns=["timestamp", "open", "high", "low", "close", "volume"])
                                new_trend = strategy.detect_trend(df)
                                trend_changed = strategy.should_adjust_grid(strategy.current_trend, new_trend)

                                if trend_changed:
                                    old_trend = strategy.current_trend
                                    strategy.current_trend = new_trend
                                    logger.info(f"趋势变化: {old_trend} → {new_trend}")

                                    # 趋势变化 → 重建网格
                                    logger.info("重建网格...")
                                    for oid in list(strategy.active_orders.keys()):
                                        try:
                                            exchange.cancel_order(oid, sym)
                                        except Exception:
                                            pass
                                    strategy.active_orders.clear()

                                    ticker = exchange.fetch_ticker(sym)
                                    current_price = float(ticker["last"])
                                    new_orders = strategy.generate_orders(current_price, new_trend)
                                    for oi in new_orders:
                                        try:
                                            order = exchange.create_order(
                                                symbol=sym, order_type="limit",
                                                side=oi["side"], amount=oi["amount"],
                                                price=oi["price"], params={"reduceOnly": oi.get("reduceOnly", False)}
                                            )
                                            strategy.active_orders[order["id"]] = oi
                                            logger.info(f"重建挂单: {oi['desc']}")
                                        except Exception as e:
                                            logger.error(f"重建挂单失败: {e}")

                                    # 打印状态
                                    status = strategy.get_status()
                                    logger.info(f"网格状态: 趋势={status['trend']} | "
                                                f"买单={status['buy_orders']} 卖单={status['sell_orders']}")
                        except Exception as e:
                            logger.warning(f"趋势检查失败: {e}")

                    # 止损检查
                    if is_smart and strategy.check_stop_loss(current_price):
                        notifier.notify_risk(f"触发止损! {sym} 当前价 {current_price}")
                        logger.warning("止损! 撤所有挂单...")
                        for oid in list(strategy.active_orders.keys()):
                            try:
                                exchange.cancel_order(oid, sym)
                            except Exception:
                                pass
                        strategy.active_orders.clear()

                        # 平掉所有持仓
                        positions = exchange.fetch_positions([sym])
                        for pos in positions:
                            try:
                                exchange.create_order(
                                    symbol=sym, order_type="market", side="sell",
                                    amount=float(pos["contracts"]),
                                    params={"reduceOnly": True}
                                )
                                logger.info(f"止损平仓: {pos['contracts']} {pos['side']}")
                            except Exception as e:
                                logger.error(f"止损平仓失败: {e}")

                        logger.warning("止损完成，暂停10分钟")
                        time.sleep(600)
                        continue

                    # 查询未成交订单
                    try:
                        open_orders = exchange.fetch_open_orders(sym)
                    except Exception as e:
                        logger.warning(f"查询挂单失败: {e}")
                        continue

                    open_order_ids = {oo["id"] for oo in open_orders}

                    # 找出已成交的订单
                    filled_ids = []
                    for oid in list(strategy.active_orders.keys()):
                        if oid not in open_order_ids:
                            filled_ids.append(oid)

                    # 处理成交
                    for oid in filled_ids:
                        filled_info = strategy.active_orders.pop(oid)
                        logger.info(f"订单成交: {filled_info['desc']}")

                        # 生成反向订单
                        new_order = strategy.on_order_filled(filled_info, current_price)
                        if new_order:
                            try:
                                order = exchange.create_order(
                                    symbol=sym,
                                    order_type="limit",
                                    side=new_order["side"],
                                    amount=new_order["amount"],
                                    price=new_order["price"],
                                    params={"reduceOnly": new_order.get("reduceOnly", False)}
                                )
                                strategy.active_orders[order["id"]] = new_order
                                logger.info(f"补单成功: {new_order['desc']} | 订单ID: {order['id']}")
                                notifier.notify_order(sym, new_order["side"].upper(),
                                                     new_order["price"], new_order["amount"], "limit")
                            except Exception as e:
                                logger.error(f"补单失败 {new_order['desc']}: {e}")

                    # 定期打印状态
                    status = strategy.get_grid_status()
                    if filled_ids or len(strategy.active_orders) == 0:
                        logger.info(f"网格状态: 买单={status['active_buy_orders']} "
                                    f"卖单={status['active_sell_orders']} | "
                                    f"范围={status['price_range']}")

                    # 风控检查
                    if risk_mgr.should_stop_trading(0, usdt_balance):
                        notifier.notify_risk("触发风控！撤所有挂单")
                        for oid in list(strategy.active_orders.keys()):
                            try:
                                exchange.cancel_order(oid, sym)
                                logger.info(f"风控撤单: {oid}")
                            except Exception:
                                pass
                        strategy.active_orders.clear()
                        logger.warning("风控暂停5分钟")
                        time.sleep(300)

                except KeyboardInterrupt:
                    logger.info("收到停止信号")
                    break
                except Exception as e:
                    logger.error(f"网格循环错误: {e}", exc_info=True)
                    time.sleep(30)

            # 退出时撤所有挂单
            logger.info("撤所有网格挂单...")
            for oid in list(strategy.active_orders.keys()):
                try:
                    exchange.cancel_order(oid, sym)
                    logger.info(f"撤单: {oid}")
                except Exception as e:
                    logger.warning(f"撤单失败 {oid}: {e}")

            logger.info(f"网格 {sym} 已停止")

    finally:
        exchange.close()
        notifier.send("网格系统关闭", "交易系统已停止")


@cli.command()
@click.option("--strategy", "-s", required=False, help="策略名称（不指定则用配置文件）")
@click.option("--config", "-c", default="config.yaml", help="配置文件路径")
@click.pass_context
def run(ctx: click.Context, strategy: Optional[str], config: str) -> None:
    """实盘运行（请谨慎！）"""
    cfg = load_config(config)
    strategy_name = strategy or cfg.get("strategy", {}).get("name", "ma_cross")

    if strategy_name not in STRATEGIES:
        click.echo(f"❌ 未知策略: {strategy_name}", err=True)
        click.echo(f"可用策略: {', '.join(STRATEGIES.keys())}")
        return

    logger = setup_logger(
        level=cfg.get("logging", {}).get("level", "INFO"),
        log_file=cfg.get("logging", {}).get("file")
    )

    notifier = Notifier()

    # 检查是否测试网
    is_testnet = cfg.get("exchange", {}).get("testnet", True)
    if not is_testnet:
        click.confirm("⚠️ 即将连接主网！确定要继续吗？", abort=True)

    click.echo(f"🚀 启动实盘 | 策略: {strategy_name} | {'测试网' if is_testnet else '主网'}")

    # 初始化组件
    exchange_cfg = cfg.get("exchange", {})
    strat_params = cfg.get("strategy", {}).get("params", {})
    risk_params = cfg.get("risk", {})
    symbols = cfg.get("trading", {}).get("symbols", ["BTCUSDT"])
    timeframe = cfg.get("trading", {}).get("timeframe", "15m")

    strategy_instance = STRATEGIES[strategy_name](strat_params)
    risk_mgr = RiskManager(risk_params)

    # 网格策略使用专用运行模式
    if strategy_name in ("grid", "smart_grid"):
        _run_grid(cfg, is_testnet, exchange_cfg, strat_params, risk_params, symbols, leverage, risk_mgr)
        return

    async def _run_live():
        from exchange import BinanceExchange

        exchange = BinanceExchange(
            api_key=exchange_cfg.get("api_key", ""),
            api_secret=exchange_cfg.get("api_secret", ""),
            testnet=is_testnet,
            proxies=exchange_cfg.get("proxies")
        )

        try:
            exchange.load_markets()

            # 设置杠杆
            leverage = cfg.get("trading", {}).get("leverage", 1)
            for sym in symbols:
                try:
                    exchange.set_leverage(leverage, sym)
                except Exception as e:
                    logger.warning(f"设置杠杆失败 {sym}: {e}")

            # 获取初始余额
            balance_data = exchange.fetch_balance()
            usdt_balance = float(balance_data.get("USDT", {}).get("free", 0))
            risk_mgr.set_daily_start(usdt_balance)

            notifier.send("系统启动", f"余额: {usdt_balance:.2f} USDT | 策略: {strategy_name}")

            logger.info(f"初始余额: {usdt_balance:.2f} USDT")
            logger.info(f"交易对: {symbols} | 周期: {timeframe} | 杠杆: {leverage}x")

            # 主循环
            click.echo("🔄 进入交易循环 (Ctrl+C 退出)...")

            while True:
                try:
                    await asyncio.sleep(60)  # 每分钟检查一次

                    # 检查是否应该停止交易
                    if risk_mgr.should_stop_trading(0, usdt_balance):
                        notifier.notify_risk("触发风控停止条件，暂停交易")
                        await asyncio.sleep(300)  # 暂停5分钟
                        continue

                    # 获取行情和信号
                    for sym in symbols:
                        ohlcv = exchange.fetch_ohlcv(sym, timeframe, limit=200)
                        if not ohlcv:
                            continue

                        import pandas as pd
                        df = pd.DataFrame(ohlcv,
                                         columns=["timestamp", "open", "high", "low", "close", "volume"])
                        df_with_signal = strategy_instance.calculate_signals(df)

                        if df_with_signal.empty:
                            continue

                        latest_signal = int(df_with_signal["signal"].iloc[-1])
                        current_price = float(df_with_signal["close"].iloc[-1])

                        notifier.notify_signal(sym, latest_signal, strategy_name)

                        # 检查持仓
                        positions = exchange.fetch_positions([sym])
                        has_long = any(p["side"] == "long" for p in positions)

                        # 风控检查
                        if not risk_mgr.check_risk(usdt_balance, positions):
                            notifier.notify_risk("风控限制，跳过交易")
                            continue

                        # 执行交易
                        if latest_signal == 1 and not has_long:
                            # 计算ATR（简化）
                            atr = current_price * 0.02
                            pos_size = risk_mgr.calculate_position_size(
                                usdt_balance, current_price, atr
                            )
                            # 简化：用合约张数（每张价值 varies by symbol）
                            amount = pos_size / current_price
                            amount = round(amount, 6)  # 精度处理

                            if amount > 0 and pos_size >= 1:
                                try:
                                    exchange.create_order(
                                        symbol=sym, order_type="market",
                                        side="buy", amount=amount
                                    )
                                    notifier.notify_order(sym, "BUY", current_price, amount, "market")
                                except Exception as e:
                                    logger.error(f"下单失败: {e}")

                        elif latest_signal == -1 and has_long:
                            for pos in positions:
                                if pos["side"] == "long":
                                    try:
                                        exchange.create_order(
                                            symbol=sym, order_type="market",
                                            side="sell",
                                            amount=float(pos["contracts"]),
                                            params={"reduceOnly": True}
                                        )
                                        notifier.notify_order(
                                            sym, "SELL", current_price,
                                            float(pos["contracts"]), "market"
                                        )
                                    except Exception as e:
                                        logger.error(f"平仓失败: {e}")

                except KeyboardInterrupt:
                    logger.info("收到停止信号")
                    break
                except Exception as e:
                    logger.error(f"循环错误: {e}", exc_info=True)
                    await asyncio.sleep(30)

        finally:
            exchange.close()
            notifier.send("系统关闭", "交易系统已停止")

    asyncio.run(_run_live())


@cli.command()
def status() -> None:
    """查看系统状态"""
    setup_logger()
    click.echo("📊 系统状态")
    click.echo("=" * 40)

    # 检查配置文件
    if os.path.exists("config.yaml"):
        cfg = load_config("config.yaml")
        click.echo(f"配置文件: ✅")
        click.echo(f"  测试网: {'是' if cfg.get('exchange', {}).get('testnet', True) else '否'}")
        click.echo(f"  策略: {cfg.get('strategy', {}).get('name', '未设置')}")
        symbols = cfg.get("trading", {}).get("symbols", [])
        click.echo(f"  交易对: {', '.join(symbols)}")
    else:
        click.echo("配置文件: ❌ 不存在 (请复制 config.yaml.example)")

    # 检查依赖
    click.echo(f"\n依赖检查:")
    deps = ["ccxt", "pandas", "numpy", "ta", "yaml", "click"]
    for dep in deps:
        try:
            __import__(dep)
            click.echo(f"  {dep}: ✅")
        except ImportError:
            click.echo(f"  {dep}: ❌")

    click.echo("=" * 40)


if __name__ == "__main__":
    cli()
