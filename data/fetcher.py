"""数据获取模块 - K线数据下载与缓存"""
import os
import csv
import logging
from typing import List, Dict, Optional

import pandas as pd
import ccxt

logger = logging.getLogger("crypto_bot")


class DataFetcher:
    """K线数据获取器，支持缓存（同步模式，简单可靠）"""

    def __init__(self, testnet: bool = False, cache_dir: str = "data/cache",
                 proxies: Optional[Dict[str, str]] = None):
        self.testnet = testnet
        self.cache_dir = cache_dir
        os.makedirs(cache_dir, exist_ok=True)

        config = {
            "enableRateLimit": True,
            "options": {"defaultType": "future"},
        }
        if testnet:
            config["urls"] = {
                "api": {
                    "public": "https://testnet.binancefuture.com",
                    "fapiPublic": "https://testnet.binancefuture.com",
                    "fapiPrivate": "https://testnet.binancefuture.com",
                    "private": "https://testnet.binancefuture.com",
                }
            }
        if proxies:
            config["proxies"] = proxies
            # ccxt 同步模式依赖 requests，requests 认环境变量
            os.environ.setdefault("HTTP_PROXY", proxies.get("http", ""))
            os.environ.setdefault("HTTPS_PROXY", proxies.get("https", ""))
            # 有些 requests 版本用大写 key
            os.environ.setdefault("http_proxy", proxies.get("http", ""))
            os.environ.setdefault("https_proxy", proxies.get("https", ""))

        self.exchange = ccxt.binance(config)

    def _cache_path(self, symbol: str, timeframe: str, start: Optional[str] = None) -> str:
        """缓存文件路径"""
        parts = [symbol, timeframe]
        if start:
            parts.append(start)
        filename = "_".join(parts) + ".csv"
        return os.path.join(self.cache_dir, filename)

    def _save_cache(self, symbol: str, timeframe: str, df: pd.DataFrame,
                    start: Optional[str] = None) -> None:
        """保存数据到缓存"""
        path = self._cache_path(symbol, timeframe, start)
        df.to_csv(path, index=False)
        logger.debug(f"数据已缓存: {path} ({len(df)}条)")

    def _load_cache(self, symbol: str, timeframe: str,
                    start: Optional[str] = None) -> Optional[pd.DataFrame]:
        """从缓存加载数据"""
        path = self._cache_path(symbol, timeframe, start)
        if not os.path.exists(path):
            return None
        df = pd.read_csv(path)
        logger.debug(f"从缓存加载: {path} ({len(df)}条)")
        return df

    def fetch_ohlcv(self, symbol: str, timeframe: str = "15m",
                    start: Optional[str] = None, end: Optional[str] = None,
                    limit: int = 1000, use_cache: bool = True) -> pd.DataFrame:
        """获取K线数据并转为DataFrame（同步）

        Args:
            symbol: 交易对
            timeframe: K线周期
            start: 起始日期 'YYYY-MM-DD'
            end: 结束日期 'YYYY-MM-DD'
            limit: 单次请求最大条数
            use_cache: 是否使用缓存

        Returns:
            DataFrame: open, high, low, close, volume, timestamp
        """
        # 尝试从缓存加载
        if use_cache and start:
            cached = self._load_cache(symbol, timeframe, start)
            if cached is not None and len(cached) > 0:
                cached["timestamp"] = pd.to_datetime(cached["timestamp"], unit="ms")
                if end:
                    cached = cached.loc[cached["timestamp"] <= end + " 23:59:59"]
                if len(cached) > 0:
                    logger.info(f"从缓存加载 {len(cached)} 条数据")
                    return cached

        # 从交易所获取
        since = None
        if start:
            since = int(pd.Timestamp(start, tz="UTC").timestamp() * 1000)

        all_data: List[list] = []
        while True:
            try:
                ohlcv = self.exchange.fetch_ohlcv(symbol, timeframe, since=since, limit=limit)
                if not ohlcv:
                    break
                all_data.extend(ohlcv)

                # 检查是否已到结束日期
                if end:
                    last_ts = ohlcv[-1][0]
                    end_ts = int(pd.Timestamp(end + " 23:59:59", tz="UTC").timestamp() * 1000)
                    if last_ts >= end_ts:
                        all_data = [d for d in all_data if d[0] <= end_ts]
                        break

                # 如果返回数据少于请求量，说明已到末尾
                if len(ohlcv) < limit:
                    break

                # 继续获取下一批
                since = ohlcv[-1][0] + 1

            except ccxt.NetworkError as e:
                logger.error(f"网络错误，重试中: {e}")
                import time
                time.sleep(5)
                continue
            except Exception as e:
                logger.error(f"获取K线失败: {e}")
                break

        if not all_data:
            logger.warning(f"未获取到数据: {symbol} {timeframe}")
            return pd.DataFrame()

        df = pd.DataFrame(all_data, columns=["timestamp", "open", "high", "low", "close", "volume"])
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms")
        df = df.drop_duplicates(subset=["timestamp"]).reset_index(drop=True)

        # 缓存
        if use_cache and start:
            self._save_cache(symbol, timeframe, df, start)

        return df

    def fetch_multi_symbols(self, symbols: List[str], timeframe: str = "15m",
                            start: Optional[str] = None,
                            end: Optional[str] = None) -> Dict[str, pd.DataFrame]:
        """批量获取多个币种的K线数据"""
        result = {}
        for symbol in symbols:
            logger.info(f"获取数据: {symbol}...")
            df = self.fetch_ohlcv(symbol, timeframe, start, end)
            if not df.empty:
                result[symbol] = df
        return result

    def close(self) -> None:
        """关闭连接"""
        pass  # 同步 ccxt 不需要显式关闭
