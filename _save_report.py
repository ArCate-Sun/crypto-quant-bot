"""从回测结果重新生成报告（不重新下载数据）"""
import os, sys
os.environ["PYTHONIOENCODING"] = "utf-8"
sys.path.insert(0, ".")

import pandas as pd
from data.fetcher import DataFetcher
from backtest.engine import BacktestEngine
from strategies.macd_combo import MACDComboStrategy

proxies = {"http": "http://127.0.0.1:7897", "https": "http://127.0.0.1:7897"}
fetcher = DataFetcher(testnet=False, proxies=proxies)
df = fetcher.fetch_ohlcv("ETHUSDT", "4h", "2025-09-01")
fetcher.close()

param_sets = [
    {"name": "默认(200,40-70,80)",     "params": {"ema_trend": 200, "rsi_low": 40, "rsi_high": 70, "rsi_overbought": 80}},
    {"name": "EMA100,RSI30-75,85",      "params": {"ema_trend": 100, "rsi_low": 30, "rsi_high": 75, "rsi_overbought": 85}},
    {"name": "EMA100,RSI30-80,85",      "params": {"ema_trend": 100, "rsi_low": 30, "rsi_high": 80, "rsi_overbought": 85}},
    {"name": "EMA150,RSI35-75,85",      "params": {"ema_trend": 150, "rsi_low": 35, "rsi_high": 75, "rsi_overbought": 85}},
    {"name": "EMA150,RSI30-80,85",      "params": {"ema_trend": 150, "rsi_low": 30, "rsi_high": 80, "rsi_overbought": 85}},
    {"name": "EMA50,RSI30-80,85",       "params": {"ema_trend": 50,  "rsi_low": 30, "rsi_high": 80, "rsi_overbought": 85}},
    {"name": "EMA100,RSI20-80,90",      "params": {"ema_trend": 100, "rsi_low": 20, "rsi_high": 80, "rsi_overbought": 90}},
    {"name": "EMA200,RSI30-80,90",      "params": {"ema_trend": 200, "rsi_low": 30, "rsi_high": 80, "rsi_overbought": 90}},
    {"name": "EMA100,RSI30-80,90",      "params": {"ema_trend": 100, "rsi_low": 30, "rsi_high": 80, "rsi_overbought": 90}},
    {"name": "EMA50,RSI25-80,90",       "params": {"ema_trend": 50,  "rsi_low": 25, "rsi_high": 80, "rsi_overbought": 90}},
]
leverages = [2, 3, 5]
results = []
for lev in leverages:
    for ps in param_sets:
        strategy = MACDComboStrategy(ps["params"])
        engine = BacktestEngine(initial_balance=50.0, leverage=lev)
        result = engine.run(strategy, df.copy(), "ETHUSDT")
        if result:
            results.append({
                "参数组合": ps["name"], "杠杆": lev, "收益率%": result["total_return"],
                "最终余额": result["final_balance"], "最大回撤%": result["max_drawdown"],
                "夏普": result["sharpe_ratio"], "胜率%": result["win_rate"],
                "盈亏比": result["profit_ratio"], "交易次数": result["total_trades"],
            })

rdf = pd.DataFrame(results).sort_values("收益率%", ascending=False)
rdf2 = rdf.sort_values("夏普", ascending=False)

with open("macd-param-optimize.md", "w", encoding="utf-8") as f:
    f.write("# MACD Combo 参数优化回测报告\n\n")
    f.write("- **币种:** ETHUSDT | **周期:** 4h | **区间:** 2025-09-01 ~ 最新\n")
    f.write("- **初始资金:** 50 USDT | **测试杠杆:** 2x, 3x, 5x\n\n")
    f.write("## 按收益率排名\n\n")
    f.write(rdf[["参数组合","杠杆","收益率%","最大回撤%","夏普","胜率%","盈亏比","交易次数"]].to_markdown(index=False))
    f.write("\n\n## 按夏普比率排名\n\n")
    f.write(rdf2[["参数组合","杠杆","收益率%","最大回撤%","夏普","胜率%","盈亏比","交易次数"]].to_markdown(index=False))
    f.write("\n\n## 分析\n\n")
    best = rdf.iloc[0]
    f.write(f"- **最高收益:** {best['参数组合']} {best['杠杆']}x -> {best['收益率%']}%\n")
    best_s = rdf2.iloc[0]
    f.write(f"- **最高夏普:** {best_s['参数组合']} {best_s['杠杆']}x -> {best_s['夏普']}\n")
    enough = rdf[rdf["交易次数"] >= 10].sort_values("收益率%", ascending=False)
    if len(enough) > 0:
        be = enough.iloc[0]
        f.write(f"- **交易>10次最佳:** {be['参数组合']} {be['杠杆']}x -> {be['收益率%']}% ({be['交易次数']}次交易)\n")

print("done")
