from __future__ import annotations

from typing import Any, Optional

import pymysql


class MySQLClient:
    """数据库校验与测试脏数据清理工具。"""

    def __init__(self, host: str, port: int, user: str, password: str, database: str) -> None:
        self.cfg = dict(
            host=host,
            port=port,
            user=user,
            password=password,
            database=database,
            charset="utf8mb4",
            cursorclass=pymysql.cursors.DictCursor,
            autocommit=True,
        )
        self._conn = None

    def _get_conn(self):
        if self._conn is None:
            self._conn = pymysql.connect(**self.cfg)
        else:
            try:
                self._conn.ping(reconnect=False)
            except Exception:
                self._conn = pymysql.connect(**self.cfg)
        return self._conn

    def query_one(self, sql: str, params: tuple[Any, ...] = ()) -> Optional[dict[str, Any]]:
        with self._get_conn().cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()

    def query_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self._get_conn().cursor() as cur:
            cur.execute(sql, params)
            return list(cur.fetchall())

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        with self._get_conn().cursor() as cur:
            return cur.execute(sql, params)
