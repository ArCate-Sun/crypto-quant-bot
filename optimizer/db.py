"""SQLite 数据库 - 记录策略跑分和决策日志"""
import os
import sqlite3
import logging
from datetime import datetime
from typing import Optional, List, Dict, Any

logger = logging.getLogger("crypto_bot.optimizer")


class OptimizerDB:
    """策略优化数据库"""

    def __init__(self, db_path: str = "data/optimizer.db"):
        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self._init_tables()

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_tables(self):
        """初始化数据库表"""
        conn = self._get_conn()
        try:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS backtest_scores (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    strategy TEXT NOT NULL,
                    params TEXT NOT NULL,
                    window_days INTEGER NOT NULL,
                    total_return REAL,
                    max_drawdown REAL,
                    sharpe_ratio REAL,
                    win_rate REAL,
                    profit_ratio REAL,
                    total_trades INTEGER,
                    final_balance REAL,
                    total_pnl REAL,
                    score REAL,
                    computed_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_scores_run ON backtest_scores(run_id);
                CREATE INDEX IF NOT EXISTS idx_scores_strategy ON backtest_scores(strategy);
                CREATE INDEX IF NOT EXISTS idx_scores_window ON backtest_scores(window_days);

                CREATE TABLE IF NOT EXISTS strategy_decisions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    symbol TEXT NOT NULL DEFAULT 'ETHUSDT',
                    selected_strategy TEXT NOT NULL,
                    selected_params TEXT NOT NULL,
                    composite_score REAL,
                    all_candidates TEXT,
                    window_scores TEXT,
                    reason TEXT,
                    decided_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_decisions_run ON strategy_decisions(run_id);
                CREATE INDEX IF NOT EXISTS idx_decisions_symbol ON strategy_decisions(symbol);

                CREATE TABLE IF NOT EXISTS optimizer_runs (
                    run_id TEXT PRIMARY KEY,
                    symbol TEXT NOT NULL DEFAULT 'ETHUSDT',
                    status TEXT NOT NULL DEFAULT 'running',
                    started_at TEXT NOT NULL,
                    finished_at TEXT,
                    strategies_tested INTEGER DEFAULT 0,
                    combinations_tested INTEGER DEFAULT 0,
                    error TEXT
                );
            """)
            conn.commit()
        finally:
            conn.close()

    def start_run(self, run_id: str, symbol: str = "ETHUSDT") -> None:
        """记录一次优化运行开始"""
        conn = self._get_conn()
        try:
            conn.execute(
                "INSERT OR REPLACE INTO optimizer_runs (run_id, symbol, status, started_at) VALUES (?, ?, 'running', ?)",
                (run_id, symbol, datetime.now().isoformat())
            )
            conn.commit()
        finally:
            conn.close()

    def finish_run(self, run_id: str, strategies_tested: int,
                   combinations_tested: int, error: Optional[str] = None) -> None:
        """记录一次优化运行结束"""
        conn = self._get_conn()
        try:
            conn.execute(
                """UPDATE optimizer_runs SET status=?, finished_at=?, strategies_tested=?, combinations_tested=?, error=? WHERE run_id=?""",
                ('completed' if not error else 'failed',
                 datetime.now().isoformat(),
                 strategies_tested, combinations_tested, error, run_id)
            )
            conn.commit()
        finally:
            conn.close()

    def save_score(self, run_id: str, strategy: str, params: dict,
                   window_days: int, result: dict, score: float) -> None:
        """保存单次回测得分"""
        import json
        conn = self._get_conn()
        try:
            conn.execute(
                """INSERT INTO backtest_scores 
                   (run_id, strategy, params, window_days, total_return, max_drawdown, 
                    sharpe_ratio, win_rate, profit_ratio, total_trades, 
                    final_balance, total_pnl, score, computed_at) 
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (run_id, strategy, json.dumps(params, sort_keys=True),
                 window_days,
                 result.get("total_return", 0),
                 result.get("max_drawdown", 0),
                 result.get("sharpe_ratio", 0),
                 result.get("win_rate", 0),
                 result.get("profit_ratio", 0),
                 result.get("total_trades", 0),
                 result.get("final_balance", 0),
                 result.get("total_pnl", 0),
                 round(score, 4),
                 datetime.now().isoformat())
            )
            conn.commit()
        finally:
            conn.close()

    def save_decision(self, run_id: str, selected_strategy: str,
                      selected_params: dict, composite_score: float,
                      all_candidates: list, window_scores: dict,
                      reason: str, symbol: str = "ETHUSDT") -> None:
        """保存策略决策"""
        import json
        conn = self._get_conn()
        try:
            conn.execute(
                """INSERT INTO strategy_decisions 
                   (run_id, symbol, selected_strategy, selected_params, composite_score,
                    all_candidates, window_scores, reason, decided_at) 
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (run_id, symbol, selected_strategy,
                 json.dumps(selected_params, sort_keys=True),
                 round(composite_score, 4),
                 json.dumps(all_candidates, ensure_ascii=False),
                 json.dumps(window_scores, ensure_ascii=False),
                 reason, datetime.now().isoformat())
            )
            conn.commit()
        finally:
            conn.close()

    def get_recent_decisions(self, limit: int = 10) -> List[Dict[str, Any]]:
        """获取最近的决策记录"""
        import json
        conn = self._get_conn()
        try:
            rows = conn.execute(
                "SELECT * FROM strategy_decisions ORDER BY decided_at DESC LIMIT ?",
                (limit,)
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def get_run_scores(self, run_id: str) -> List[Dict[str, Any]]:
        """获取某次运行的所有得分"""
        import json
        conn = self._get_conn()
        try:
            rows = conn.execute(
                "SELECT * FROM backtest_scores WHERE run_id=? ORDER BY score DESC",
                (run_id,)
            ).fetchall()
            results = []
            for r in rows:
                d = dict(r)
                d["params"] = json.loads(d["params"])
                results.append(d)
            return results
        finally:
            conn.close()

    def get_consecutive_selection_count(self, strategy: str,
                                        symbol: str = "ETHUSDT") -> int:
        """获取某策略被连续选中的次数"""
        conn = self._get_conn()
        try:
            rows = conn.execute(
                "SELECT selected_strategy FROM strategy_decisions WHERE symbol=? ORDER BY decided_at DESC LIMIT 10",
                (symbol,)
            ).fetchall()
            count = 0
            for r in rows:
                if r["selected_strategy"] == strategy:
                    count += 1
                else:
                    break
            return count
        finally:
            conn.close()
