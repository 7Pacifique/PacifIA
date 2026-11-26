"""
Memoire locale de PacifIA.
Stocke l'historique des conversations, les preferences utilisateur
et les taches programmees, dans une base SQLite locale.
Aucune donnee ne quitte la machine.
"""

import sqlite3
import json
from datetime import datetime
from pathlib import Path


class Memory:
    def __init__(self, db_path: str = "./data/memory.db"):
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.db_path = db_path
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS conversation (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS preferences (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS scheduled_tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    description TEXT NOT NULL,
                    run_at TEXT NOT NULL,
                    tool_name TEXT NOT NULL,
                    tool_args TEXT NOT NULL,
                    done INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                """
            )

    # --- Conversation ---

    def add_message(self, role: str, content: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO conversation (role, content, created_at) VALUES (?, ?, ?)",
                (role, content, datetime.now().isoformat()),
            )

    def recent_history(self, limit: int = 20) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT role, content FROM conversation ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]

    # --- Preferences ---

    def set_preference(self, key: str, value) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO preferences (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (key, json.dumps(value), datetime.now().isoformat()),
            )

    def get_preference(self, key: str, default=None):
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM preferences WHERE key = ?", (key,)
            ).fetchone()
        return json.loads(row["value"]) if row else default

    # --- Taches programmees ---

    def add_scheduled_task(
        self, description: str, run_at: str, tool_name: str, tool_args: dict
    ) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO scheduled_tasks (description, run_at, tool_name, tool_args, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    description,
                    run_at,
                    tool_name,
                    json.dumps(tool_args),
                    datetime.now().isoformat(),
                ),
            )
            return cur.lastrowid

    def pending_tasks(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM scheduled_tasks WHERE done = 0 ORDER BY run_at ASC"
            ).fetchall()
        return [dict(r) for r in rows]

    def mark_task_done(self, task_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE scheduled_tasks SET done = 1 WHERE id = ?", (task_id,)
            )
