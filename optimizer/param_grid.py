"""参数网格定义 - 每个策略的可调参数及搜索范围"""
import itertools
from typing import Dict, List, Any, Tuple

# 每个策略的参数搜索空间
# 格式: {策略名: {参数名: [候选值列表]}}
PARAM_GRIDS: Dict[str, Dict[str, List[Any]]] = {
    "ma_cross": {
        "fast_period": [5, 7, 10, 13],
        "slow_period": [21, 25, 30, 50],
    },
    "rsi_bollinger": {
        "rsi_period": [10, 14, 20],
        "bb_period": [15, 20, 25],
        "bb_std": [1.5, 2.0, 2.5],
        "oversold": [25, 30],
        "overbought": [70, 75],
    },
    "macd_combo": {
        "fast": [8, 12],
        "slow": [24, 26],
        "signal": [5, 9],
        "ema_trend": [100, 200],
        "rsi_low": [35, 40],
        "rsi_high": [65, 70],
        "rsi_overbought": [75, 80],
    },
    "momentum": {
        "lookback": [96, 168, 336],
    },
    "supertrend": {
        "period": [7, 10, 14],
        "multiplier": [2.0, 2.5, 3.0, 3.5],
    },
    "donchian": {
        "entry_period": [10, 20, 30],
        "exit_period": [5, 10, 15],
    },
    "ichimoku": {
        "tenkan_period": [7, 9, 12],
        "kijun_period": [20, 26, 30],
        "senkou_b_period": [40, 52],
    },
    "bollinger_reversion": {
        "period": [15, 20, 25],
        "std_dev": [1.5, 2.0, 2.5],
    },
    "triple_ema": {
        "short_period": [4, 5, 8],
        "mid_period": [10, 13, 21],
        "long_period": [26, 34, 50],
    },
    "parabolic_sar": {
        "af_step": [0.02, 0.03],
        "af_max": [0.15, 0.2, 0.25],
    },
    "stoch_rsi": {
        "rsi_period": [10, 14],
        "stoch_period": [10, 14],
        "k_smooth": [3, 5],
        "d_smooth": [3, 5],
        "oversold": [15, 20],
        "overbought": [80, 85],
    },
    "keltner_channel": {
        "ema_period": [15, 20],
        "atr_period": [8, 10, 14],
        "multiplier": [1.5, 2.0, 2.5],
    },
    "elder_ray": {
        "ema_period": [10, 13, 21],
    },
    "dual_thrust": {
        "k1": [0.4, 0.5, 0.6],
        "k2": [0.4, 0.5, 0.6],
        "period": [15, 20, 25],
    },
    "volume_breakout": {
        "breakout_period": [15, 20, 25],
        "volume_multiplier": [1.5, 2.0, 2.5],
    },
    "vwap": {
        "period": [15, 20, 30],
    },
}

# 排除的策略（不适合自动优化）
EXCLUDED_STRATEGIES = {"grid", "momentum"}  # grid需要价格区间，momentum需要多币种


def generate_param_combinations(strategy_name: str) -> List[Dict[str, Any]]:
    """为指定策略生成所有参数组合

    Returns:
        参数字典列表，例如 [{"fast_period": 5, "slow_period": 21}, ...]
    """
    if strategy_name not in PARAM_GRIDS:
        return [{}]  # 使用默认参数

    grid = PARAM_GRIDS[strategy_name]
    keys = list(grid.keys())
    values = list(grid.values())

    combos = []
    for combo in itertools.product(*values):
        params = dict(zip(keys, combo))
        combos.append(params)

    return combos


def count_total_combinations() -> Dict[str, int]:
    """统计每个策略的参数组合数"""
    counts = {}
    for name, grid in PARAM_GRIDS.items():
        total = 1
        for vals in grid.values():
            total *= len(vals)
        counts[name] = total
    return counts
