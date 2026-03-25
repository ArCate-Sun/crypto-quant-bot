"""币安合约API封装模块 - 基于ccxt（同步模式）"""
import logging
from typing import Optional, Any, Dict, List

import ccxt

logger = logging.getLogger("crypto_bot")

# 测试网URL
TESTNET_URL = "https://testnet.binancefuture.com"


class BinanceExchange:
    """币安永续合约（U本位）交易所封装（同步）"""

    def __init__(self, api_key: str = "", api_secret: str = "",
                 testnet: bool = True, proxies: Optional[Dict] = None):
        """初始化交易所连接

        Args:
            api_key: API Key
            api_secret: API Secret
            testnet: 是否使用测试网
            proxies: 代理设置，如 {"http": "http://127.0.0.1:7890", "https": "..."}
        """
        self.testnet = testnet

        exchange_config: Dict[str, Any] = {
            "apiKey": api_key,
            "secret": api_secret,
            "options": {
                "defaultType": "future",
            },
            "enableRateLimit": True,
        }

        if testnet:
            # 币安已废弃合约测试网(sandbox)，改用 Demo Trading
            # 使用 ccxt 内置的 enable_demo_trading 方法
            exchange_config["sandboxMode"] = False  # 不要用旧sandbox

        if proxies:
            exchange_config["proxies"] = proxies

        self.exchange = ccxt.binance(exchange_config)

        # 启用 Demo Trading 模式
        if testnet:
            self.exchange.options["defaultType"] = "future"
            self.exchange.enable_demo_trading(True)

        # 同步服务器时间，避免时间戳偏差
        self.exchange.load_time_difference()

        logger.info(f"交易所初始化完成 | 测试网: {testnet}")

    def load_markets(self) -> Dict:
        """加载市场信息"""
        return self.exchange.load_markets()

    def fetch_ohlcv(self, symbol: str, timeframe: str = "15m",
                    since: Optional[int] = None, limit: int = 500) -> List[list]:
        """获取K线数据（合约，带重试）

        Args:
            symbol: 交易对，如 BTCUSDT
            timeframe: K线周期，如 1m, 5m, 15m, 1h, 4h, 1d
            since: 起始时间戳（毫秒）
            limit: 数据条数，最大1500
        """
        import time
        for attempt in range(3):
            try:
                ohlcv = self.exchange.fetch_ohlcv(
                    symbol, timeframe, since=since, limit=limit,
                    params={"type": "future"}  # 强制走fapi
                )
                logger.debug(f"获取K线: {symbol} {timeframe} {len(ohlcv)}条")
                return ohlcv
            except ccxt.NetworkError as e:
                logger.warning(f"获取K线网络错误 (第{attempt+1}次): {e}")
                if attempt < 2:
                    time.sleep(5 * (attempt + 1))
                    continue
                raise
            except ccxt.ExchangeError as e:
                logger.error(f"交易所错误: {e}")
                raise

    def fetch_ticker(self, symbol: str) -> Dict:
        """获取最新行情"""
        return self.exchange.fetch_ticker(symbol)

    def fetch_order_book(self, symbol: str, limit: int = 20) -> Dict:
        """获取订单簿"""
        return self.exchange.fetch_order_book(symbol, limit)

    def fetch_open_orders(self, symbol: Optional[str] = None) -> List[Dict]:
        """查询未成交挂单"""
        try:
            orders = self.exchange.fetch_open_orders(symbol)
            logger.debug(f"未成交挂单: {len(orders)}个")
            return orders
        except ccxt.ExchangeError as e:
            logger.error(f"查询挂单失败: {e}")
            raise

    def create_order(self, symbol: str, order_type: str, side: str,
                     amount: float, price: Optional[float] = None,
                     params: Optional[Dict] = None) -> Dict:
        """下单

        Args:
            symbol: 交易对
            order_type: 订单类型 (limit/market)
            side: buy/sell
            amount: 数量（合约张数或币数）
            price: 限价单价格（限价单必填）
            params: 额外参数，如 reduceOnly, stopLoss 等
        """
        try:
            order = self.exchange.create_order(
                symbol=symbol,
                type=order_type,
                side=side,
                amount=amount,
                price=price,
                params=params or {}
            )
            logger.info(f"下单成功: {side} {symbol} {amount} @ {price} | 订单ID: {order['id']}")
            return order
        except ccxt.InsufficientFunds as e:
            logger.error(f"资金不足: {e}")
            raise
        except ccxt.ExchangeError as e:
            logger.error(f"下单失败: {e}")
            raise

    def cancel_order(self, order_id: str, symbol: str) -> Dict:
        """撤单"""
        try:
            result = self.exchange.cancel_order(order_id, symbol)
            logger.info(f"撤单成功: {order_id} {symbol}")
            return result
        except ccxt.OrderNotFound:
            logger.warning(f"订单不存在: {order_id}")
            raise
        except ccxt.ExchangeError as e:
            logger.error(f"撤单失败: {e}")
            raise

    def fetch_balance(self) -> Dict:
        """查询账户余额"""
        try:
            balance = self.exchange.fetch_balance()
            usdt_free = balance.get("USDT", {}).get("free", 0)
            usdt_total = balance.get("USDT", {}).get("total", 0)
            logger.info(f"余额: 可用 {usdt_free:.2f} USDT | 总计 {usdt_total:.2f} USDT")
            return balance
        except ccxt.ExchangeError as e:
            logger.error(f"查询余额失败: {e}")
            raise

    def fetch_positions(self, symbols: Optional[List[str]] = None) -> List[Dict]:
        """查询持仓"""
        try:
            positions = self.exchange.fetch_positions(symbols)
            # 过滤出有实际持仓的
            active = [p for p in positions if float(p.get("contracts", 0)) != 0]
            for p in active:
                logger.info(f"持仓: {p['symbol']} {p['side']} "
                            f"数量:{p['contracts']} 入场价:{p['entryPrice']}")
            return active
        except ccxt.ExchangeError as e:
            logger.error(f"查询持仓失败: {e}")
            raise

    def set_leverage(self, leverage: int, symbol: str) -> Dict:
        """设置杠杆倍数"""
        try:
            result = self.exchange.set_leverage(leverage, symbol)
            logger.info(f"设置杠杆: {symbol} -> {leverage}x")
            return result
        except ccxt.ExchangeError as e:
            logger.error(f"设置杠杆失败: {e}")
            raise

    def close(self) -> None:
        """关闭连接"""
        pass  # 同步 ccxt 不需要显式关闭
