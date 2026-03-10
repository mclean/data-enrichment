import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone


class LookupCache:
    def __init__(self, db_path: str = "cache.db", expiry_days: int = 7):
        self.db_path = db_path
        self.expiry_days = expiry_days
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._init_db()

    def _init_db(self) -> None:
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS cache (
                lookup_type TEXT NOT NULL,
                lookup_key TEXT NOT NULL,
                result_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (lookup_type, lookup_key)
            )
        """)
        self._conn.commit()

    def get(self, lookup_type: str, key: str) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT result_json, created_at FROM cache WHERE lookup_type = ? AND lookup_key = ?",
                (lookup_type, key),
            ).fetchone()
            if row is None:
                return None
            created = datetime.fromisoformat(row[1])
            if datetime.now(timezone.utc) - created > timedelta(days=self.expiry_days):
                return None
            return json.loads(row[0])

    def set(self, lookup_type: str, key: str, result: dict) -> None:
        with self._lock:
            now = datetime.now(timezone.utc).isoformat()
            self._conn.execute(
                "INSERT OR REPLACE INTO cache (lookup_type, lookup_key, result_json, created_at) VALUES (?, ?, ?, ?)",
                (lookup_type, key, json.dumps(result), now),
            )
            self._conn.commit()

    def age_in_days(self, lookup_type: str, key: str) -> float | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT created_at FROM cache WHERE lookup_type = ? AND lookup_key = ?",
                (lookup_type, key),
            ).fetchone()
            if row is None:
                return None
            created = datetime.fromisoformat(row[0])
            return (datetime.now(timezone.utc) - created).total_seconds() / 86400

    def clear_by_type(self, lookup_type: str) -> int:
        with self._lock:
            cursor = self._conn.execute(
                "DELETE FROM cache WHERE lookup_type = ?", (lookup_type,)
            )
            self._conn.commit()
            return cursor.rowcount

    def clear(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM cache")
            self._conn.commit()

    def close(self) -> None:
        self._conn.close()
