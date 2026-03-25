"""通知模块 - 先打印到控制台，后续可扩展为微信/Telegram等"""
import logging
from typing import Optional

logger = logging.getLogger("crypto_bot")


class Notifier:
    """通知器，默认打印到控制台"""

    def __init__(self, enabled: bool = True):
        self.enabled = enabled

    def send(self, title: str, message: str) -> None:
        """发送通知"""
        if not self.enabled:
            return
        logger.info(f"[通知] {title}: {message}")

    def notify_order(self, symbol: str, side: str, price: float,
                     amount: float, order_type: str = "limit") -> None:
        """通知订单信息"""
        self.send("订单", f"{side} {symbol} | 价格:{price} | 数量:{amount} | 类型:{order_type}")

    def notify_signal(self, symbol: str, signal: int, strategy: str = "") -> None:
        """通知交易信号"""
        sig_text = {1: "做多🟢", -1: "平仓🔴", 0: "持有⚪"}.get(signal, "未知")
        self.send("信号", f"{strategy} {symbol} -> {sig_text}")

    def notify_risk(self, message: str) -> None:
        """风控警告通知"""
        self.send("⚠️ 风控", message)
