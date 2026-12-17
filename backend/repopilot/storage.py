"""SQLite persistence layer for cached repository analyses and Codebase GPS progress."""

from __future__ import annotations

from contextlib import contextmanager
import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Iterator

from repopilot.models import RepoListItem, RepoSummary


class RepoStorage:
    """Thread-safe SQLite store with WAL mode for RepoPilot analyses and GPS checkpoints."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            conn.execute("PRAGMA busy_timeout=10000;")
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS repos (
                        repo_id TEXT PRIMARY KEY,
                        name TEXT NOT NULL,
                        source_type TEXT NOT NULL,
                        source TEXT NOT NULL,
                        local_root TEXT NOT NULL,
                        analyzed_at TEXT NOT NULL,
                        summary_json TEXT NOT NULL,
                        analysis_json TEXT NOT NULL
                    );

                    CREATE INDEX IF NOT EXISTS idx_repos_analyzed_at
                    ON repos (analyzed_at DESC);

                    CREATE TABLE IF NOT EXISTS gps_progress (
                        repo_id TEXT NOT NULL,
                        checkpoint_id TEXT NOT NULL,
                        completed INTEGER NOT NULL DEFAULT 0,
                        PRIMARY KEY (repo_id, checkpoint_id),
                        FOREIGN KEY (repo_id) REFERENCES repos(repo_id) ON DELETE CASCADE
                    );
                    """
                )

    def save_analysis(
        self,
        repo_id: str,
        summary: RepoSummary,
        local_root: str,
        analysis_payload: dict[str, Any],
    ) -> None:
        summary_json = summary.model_dump_json()
        analysis_json = json.dumps(analysis_payload, ensure_ascii=False)
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO repos (
                        repo_id, name, source_type, source, local_root,
                        analyzed_at, summary_json, analysis_json
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(repo_id) DO UPDATE SET
                        name = excluded.name,
                        source_type = excluded.source_type,
                        source = excluded.source,
                        local_root = excluded.local_root,
                        analyzed_at = excluded.analyzed_at,
                        summary_json = excluded.summary_json,
                        analysis_json = excluded.analysis_json
                    """,
                    (
                        repo_id,
                        summary.name,
                        summary.source_type,
                        summary.source,
                        local_root,
                        summary.analyzed_at,
                        summary_json,
                        analysis_json,
                    ),
                )

    def get_analysis(self, repo_id: str) -> dict[str, Any] | None:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    """
                    SELECT repo_id, name, source_type, source, local_root,
                           analyzed_at, summary_json, analysis_json
                    FROM repos
                    WHERE repo_id = ?
                    """,
                    (repo_id,),
                ).fetchone()
        if row is None:
            return None
        payload = json.loads(row["analysis_json"])
        payload["local_root"] = row["local_root"]
        return payload

    def list_repo_records(self, limit: int = 50) -> list[tuple[RepoListItem, str]]:
        """Return recent RepoListItem entries paired with their stored local_root for policy filtering."""
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT repo_id, name, source_type, source, local_root, analyzed_at, summary_json
                    FROM repos
                    ORDER BY analyzed_at DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        results: list[tuple[RepoListItem, str]] = []
        for row in rows:
            summary_data = json.loads(row["summary_json"])
            languages = summary_data.get("languages") or []
            primary_lang = languages[0]["language"] if languages else "Unknown"
            item = RepoListItem(
                repo_id=row["repo_id"],
                name=row["name"],
                source_type=row["source_type"],
                source=row["source"],
                analyzed_at=row["analyzed_at"],
                total_files=int(summary_data.get("total_files", 0)),
                total_loc=int(summary_data.get("total_loc", 0)),
                primary_language=primary_lang,
            )
            results.append((item, str(row["local_root"])))
        return results

    def list_repos(self, limit: int = 50) -> list[RepoListItem]:
        return [item for item, _ in self.list_repo_records(limit=limit)]

    def count_local_root_refs(self, local_root: str) -> int:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM repos WHERE local_root = ?",
                    (local_root,),
                ).fetchone()
        return int(row["cnt"]) if row is not None else 0

    def delete_repo(self, repo_id: str) -> bool:
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute("DELETE FROM repos WHERE repo_id = ?", (repo_id,))
                return cur.rowcount > 0

    def get_gps_progress(self, repo_id: str) -> dict[str, bool]:
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT checkpoint_id, completed FROM gps_progress WHERE repo_id = ?",
                    (repo_id,),
                ).fetchall()
        return {row["checkpoint_id"]: bool(row["completed"]) for row in rows}

    def set_gps_checkpoint(self, repo_id: str, checkpoint_id: str, completed: bool) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO gps_progress (repo_id, checkpoint_id, completed)
                    VALUES (?, ?, ?)
                    ON CONFLICT(repo_id, checkpoint_id) DO UPDATE SET
                        completed = excluded.completed
                    """,
                    (repo_id, checkpoint_id, 1 if completed else 0),
                )
