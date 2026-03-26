"""核心跑批引擎 - 并行遍历策略×参数×时间窗口运行回测"""
import logging
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional, Tuple
import json
import os

import pandas as pd

from optimizer.param_grid import generate_param_combinations, PARAM_GRIDS, EXCLUDED_STRATEGIES
from optimizer.selector import score_single_backtest, compute_composite_score
from optimizer.db import OptimizerDB
from main import STRATEGIES

logger = logging.getLogger("crypto_bot.optimizer")

# 要测试的时间窗口（天）
WINDOWS = [3, 7, 14, 30, 60, 90, 180]

# 最小交易次数要求
MIN_TRADES = 3

# 数据缓存目录
_DATA_CACHE_DIR = "data/_opt_cache"


def _worker_backtest(
    strategy_name: str,
    params: dict,
    window_days: int,
    cache_path: str,
    leverage: int,
    initial_balance: float,
    symbol: str,
) -> Tuple[str, dict, int, Dict[str, Any]]:
    """子进程回测函数"""
    try:
        strat_cls = STRATEGIES[strategy_name]
        strategy = strat_cls(params)

        df = pd.read_parquet(cache_path)

        from backtest.engine import BacktestEngine
        engine = BacktestEngine(initial_balance=initial_balance, leverage=leverage)
        engine._verbose = False
        result = engine.run(strategy, df, symbol)

        if not result or result.get("total_trades", 0) < MIN_TRADES:
            return strategy_name, params, window_days, {}

        return strategy_name, params, window_days, result
    except Exception as e:
        return strategy_name, params, window_days, {"_error": str(e)}


class OptimizerRunner:
    """策略竞赛跑批引擎（并行版）"""

    def __init__(self, config: dict, db: Optional[OptimizerDB] = None):
        self.config = config
        self.symbol = config.get("trading", {}).get("symbols", ["ETHUSDT"])[0]
        self.timeframe = config.get("trading", {}).get("timeframe", "4h")
        self.leverage = min(
            int(config.get("trading", {}).get("leverage", 5)),
            int(config.get("risk", {}).get("max_leverage", 5))
        )
        self.initial_balance = 50.0
        self.db = db or OptimizerDB(
            config.get("optimizer", {}).get("db_path", "data/optimizer.db")
        )
        self.max_workers = config.get("optimizer", {}).get("max_workers", os.cpu_count() or 4)
        self.fetcher = None

    def _get_fetcher(self):
        if self.fetcher is None:
            from data.fetcher import DataFetcher
            proxies = None
            _proxies = self.config.get("exchange", {}).get("proxies")
            if _proxies:
                proxies = {k.lower(): v for k, v in _proxies.items()}
            self.fetcher = DataFetcher(testnet=False, proxies=proxies)
        return self.fetcher

    def _prepare_window_caches(self, df_all: pd.DataFrame) -> Dict[int, str]:
        """将各时间窗口数据存为 parquet 缓存供子进程读取"""
        import pyarrow  # noqa: ensure available
        os.makedirs(_DATA_CACHE_DIR, exist_ok=True)

        caches = {}
        # 估算每条K线对应的天数
        tf = self.timeframe
        tf_min = {"1m": 1, "5m": 5, "15m": 15, "30m": 30, "1h": 60, "4h": 240, "1d": 1440}
        minutes = tf_min.get(tf, 60)
        klines_per_day = 1440 / minutes

        for w in WINDOWS:
            needed = max(int(w * klines_per_day), 50)
            wdf = df_all.tail(needed).copy().reset_index(drop=True)
            if len(wdf) < 50:
                continue
            path = os.path.join(_DATA_CACHE_DIR, f"w{w}.parquet")
            wdf.to_parquet(path, index=False)
            caches[w] = path

        return caches

    def _collect_results(
        self, tasks: List[Tuple], cache_paths: Dict[int, str]
    ) -> List[Dict[str, Any]]:
        """用进程池并行跑所有回测"""
        all_results = []
        total = len(tasks)
        done = 0

        with ProcessPoolExecutor(max_workers=self.max_workers) as pool:
            futures = {}
            for strat_name, params, w in tasks:
                f = pool.submit(
                    _worker_backtest,
                    strat_name, params, w,
                    cache_paths[w],
                    self.leverage, self.initial_balance,
                    self.symbol,
                )
                futures[f] = (strat_name, params, w)

            for f in as_completed(futures):
                done += 1
                strat_name, params, w = futures[f]
                try:
                    _, _, _, result = f.result()
                    if result and "_error" not in result:
                        score = score_single_backtest(result)
                        yield (strat_name, params, w, result, score, done, total)
                except Exception:
                    pass

    def run_optimization(self, run_id=None) -> Dict[str, Any]:
        """运行一次完整的策略竞赛"""
        if run_id is None:
            run_id = datetime.now().strftime("%Y%m%d_%H%M%S")

        logger.info(f"竞赛开始 | {self.symbol} {self.timeframe} | run={run_id}")
        self.db.start_run(run_id, self.symbol)

        fetcher = self._get_fetcher()
        candidate_strategies = {
            name: cls for name, cls in STRATEGIES.items()
            if name not in EXCLUDED_STRATEGIES and name in PARAM_GRIDS
        }

        total_combos = sum(len(generate_param_combinations(n)) for n in candidate_strategies)
        total_tasks = total_combos * len(WINDOWS)
        logger.info(f"策略: {len(candidate_strategies)} | 组合: {total_combos} | 回测任务: ~{total_tasks} | 并行: {self.max_workers}")

        # 下载数据
        max_window = max(WINDOWS)
        try:
            df_all = fetcher.fetch_ohlcv(
                self.symbol, self.timeframe,
                start=(datetime.now() - timedelta(days=max_window + 5)).strftime("%Y-%m-%d"),
                end=None
            )
        except Exception as e:
            logger.error(f"下载数据失败: {e}")
            self.db.finish_run(run_id, len(candidate_strategies), 0, error=str(e))
            return {"error": str(e)}

        if df_all.empty:
            self.db.finish_run(run_id, len(candidate_strategies), 0, error="无数据")
            return {"error": "无数据"}

        logger.info(f"数据: {len(df_all)} 条K线, 缓存时间窗口...")

        # 准备缓存
        cache_paths = self._prepare_window_caches(df_all)
        valid_windows = list(cache_paths.keys())
        logger.info(f"有效窗口: {valid_windows}")

        # 构建任务列表
        tasks = []
        for strat_name in candidate_strategies:
            for params in generate_param_combinations(strat_name):
                for w in valid_windows:
                    tasks.append((strat_name, params, w))

        # 并行执行
        intermediate: Dict[Tuple, Dict[str, Any]] = {}  # (strat, params) -> {w: result}
        intermediate_scores: Dict[Tuple, Dict[int, float]] = {}  # (strat, params) -> {w: score}
        combos_tested = 0

        for strat_name, params, w, result, score, done, total in self._collect_results(tasks, cache_paths):
            key = (strat_name, json.dumps(params, sort_keys=True))

            if key not in intermediate:
                intermediate[key] = {}
                intermediate_scores[key] = {}

            intermediate[key][w] = result
            intermediate_scores[key][w] = score

            # 每10%打印一次进度
            if done % max(total // 10, 1) == 0 or done == total:
                logger.info(f"进度: {done}/{total} ({done*100//total}%)")

        # 汇总结果
        all_results = []
        for key, w_results in intermediate.items():
            strat_name = key[0]
            params = json.loads(key[1])
            w_scores = intermediate_scores[key]

            if len(w_results) < 2:
                continue

            composite, w_score_dict = compute_composite_score(w_results)

            for w, result in w_results.items():
                self.db.save_score(run_id, strat_name, params, w, result, w_scores[w])

            all_results.append({
                "strategy": strat_name,
                "params": params,
                "window_results": w_results,
                "composite_score": composite,
                "window_scores": w_score_dict,
            })
            combos_tested += 1

        # 排名 & 选优
        from optimizer.selector import rank_candidates, select_best
        ranked = rank_candidates(all_results)
        best = select_best(ranked, self.db, self.symbol)

        if best:
            self.db.save_decision(
                run_id=run_id,
                selected_strategy=best["strategy"],
                selected_params=best["params"],
                composite_score=best["composite_score"],
                all_candidates=[
                    {"strategy": r["strategy"], "params": r["params"], "score": r["composite_score"]}
                    for r in ranked[:10]
                ],
                window_scores=best.get("window_scores", {}),
                reason=best.get("reason", ""),
                symbol=self.symbol
            )

        self.db.finish_run(run_id, len(candidate_strategies), combos_tested)

        # 精简排名输出
        self._print_ranking(ranked, run_id)

        # 清理缓存
        for path in cache_paths.values():
            try:
                os.remove(path)
            except OSError:
                pass

        return {
            "run_id": run_id,
            "best_strategy": best.get("strategy"),
            "best_params": best.get("params"),
            "best_score": best.get("composite_score"),
            "reason": best.get("reason"),
            "total_tested": combos_tested,
            "top5": [
                {"strategy": r["strategy"], "params": r["params"], "score": r["composite_score"]}
                for r in ranked[:5]
            ],
        }

    def _print_ranking(self, ranked, run_id):
        logger.info(f"排名 | {run_id} | {self.symbol}")
        if not ranked:
            logger.info("  无有效结果")
            return
        for i, r in enumerate(ranked[:10], 1):
            p = str(r["params"])
            if len(p) > 30:
                p = p[:27] + "..."
            mark = " <<" if i == 1 else ""
            logger.info(f"  {i:>2}. {r['strategy']:<20} {r['composite_score']:>6.2f}  {p}{mark}")
        best = ranked[0]
        logger.info(f">> {best['strategy']} | {best['params']} | {best['composite_score']}")

    def close(self):
        if self.fetcher:
            self.fetcher.close()
