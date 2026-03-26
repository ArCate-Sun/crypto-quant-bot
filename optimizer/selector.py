"""选优逻辑 - 综合评分和策略选择"""
import json
import logging
from typing import Dict, Any, List, Optional, Tuple

logger = logging.getLogger("crypto_bot.optimizer")

# 各时间窗口的权重（越近期权重越高）
WINDOW_WEIGHTS = {
    3:   0.05,
    7:   0.10,
    14:  0.15,
    30:  0.20,
    60:  0.20,
    90:  0.15,
    180: 0.15,
}

# 评分公式中各指标的权重
# score = w_sharpe * sharpe + w_return * return_norm + w_drawdown * (100 - drawdown) + w_winrate * winrate + w_profit * profit_ratio
SCORING_WEIGHTS = {
    "w_sharpe":   0.25,
    "w_return":   0.25,
    "w_drawdown": 0.20,
    "w_winrate":  0.15,
    "w_profit":   0.15,
}

# 最大连续选中同一策略的次数（超过则降权）
MAX_CONSECUTIVE = 3

# 连续选中降权系数（连续超限后得分乘以此值）
CONSECUTIVE_PENALTY = 0.7


def _normalize(value: float, min_val: float, max_val: float) -> float:
    """归一化到 [0, 1]"""
    if max_val == min_val:
        return 0.5
    return (value - min_val) / (max_val - min_val)


def score_single_backtest(result: Dict[str, Any]) -> float:
    """对单次回测结果打分

    Args:
        result: BacktestEngine.run() 返回的结果字典

    Returns:
        综合得分 (0~100)
    """
    w = SCORING_WEIGHTS

    # 提取指标
    sharpe = max(result.get("sharpe_ratio", 0), 0)
    total_return = result.get("total_return", 0)
    max_drawdown = result.get("max_drawdown", 0)  # 正数，如 15.5 表示 -15.5%
    win_rate = result.get("win_rate", 0)
    profit_ratio = result.get("profit_ratio", 0)

    # 归一化处理（用合理的范围）
    sharpe_norm = min(sharpe / 3.0, 1.0)  # 夏普 > 3 算满分
    return_norm = min(max((total_return + 50) / 100, 0), 1.0)  # -50% ~ +50% 映射到 0~1
    drawdown_score = max(1.0 - max_drawdown / 50.0, 0)  # 回撤 0% = 1分, 50%+ = 0分
    winrate_norm = win_rate / 100.0
    profit_norm = min(profit_ratio / 3.0, 1.0)  # 盈亏比 > 3 算满分

    score = (
        w["w_sharpe"] * sharpe_norm +
        w["w_return"] * return_norm +
        w["w_drawdown"] * drawdown_score +
        w["w_winrate"] * winrate_norm +
        w["w_profit"] * profit_norm
    ) * 100

    return round(score, 2)


def compute_composite_score(
    window_results: Dict[int, Dict[str, Any]]
) -> Tuple[float, Dict[str, float]]:
    """计算多时间窗口加权综合得分

    Args:
        window_results: {窗口天数: 回测结果字典}

    Returns:
        (综合得分, 各窗口得分明细)
    """
    window_scores = {}
    composite = 0.0
    total_weight = 0.0

    for window_days, result in window_results.items():
        weight = WINDOW_WEIGHTS.get(window_days, 0)
        s = score_single_backtest(result)
        window_scores[str(window_days) + "d"] = round(s, 2)
        composite += s * weight
        total_weight += weight

    if total_weight == 0:
        return 0.0, window_scores

    composite /= total_weight
    return round(composite, 2), window_scores


def rank_candidates(
    all_results: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    """对所有 (策略, 参数, 窗口) 组合按综合分排名

    Args:
        all_results: 列表，每项包含:
            - strategy: 策略名
            - params: 参数字典
            - window_results: {窗口天数: 回测结果}
            - composite_score: 综合得分
            - window_scores: 各窗口得分

    Returns:
        按综合分降序排列的列表
    """
    # 额外过滤：至少要在 3 天和 7 天窗口都有结果
    valid = [r for r in all_results
             if all(w in r["window_results"] for w in [3, 7])]
    valid.sort(key=lambda x: x["composite_score"], reverse=True)
    return valid


def select_best(
    ranked: List[Dict[str, Any]],
    db,
    symbol: str = "ETHUSDT"
) -> Dict[str, Any]:
    """选择最优策略，包含防过拟合保护

    Args:
        ranked: rank_candidates 返回的排名列表
        db: OptimizerDB 实例
        symbol: 交易对

    Returns:
        最优策略信息
    """
    if not ranked:
        logger.warning("没有候选策略可供选择")
        return {}

    best = ranked[0]
    strategy_name = best["strategy"]
    consecutive = db.get_consecutive_selection_count(strategy_name, symbol)

    # 防连续选中同一策略
    if consecutive >= MAX_CONSECUTIVE:
        original_score = best["composite_score"]
        best["composite_score"] = round(original_score * CONSECUTIVE_PENALTY, 2)
        logger.info(
            f"防过拟合: {strategy_name} 已连续选中 {consecutive} 次，"
            f"得分 {original_score} → {best['composite_score']}"
        )
        # 重新排序
        ranked.sort(key=lambda x: x["composite_score"], reverse=True)
        best = ranked[0]

    # 生成决策原因
    reason_parts = [
        f"综合得分: {best['composite_score']}",
        f"策略: {best['strategy']}",
        f"参数: {json.dumps(best['params'], sort_keys=True)}",
    ]

    if len(ranked) > 1:
        second = ranked[1]
        reason_parts.append(
            f"领先第2名 {second['strategy']} ({second['composite_score']}) "
            f"约 {round(best['composite_score'] - second['composite_score'], 2)} 分"
        )

    if consecutive >= MAX_CONSECUTIVE:
        reason_parts.append(f"注意: {strategy_name} 连续选中{consecutive}次，已降权")

    best["reason"] = " | ".join(reason_parts)
    return best
