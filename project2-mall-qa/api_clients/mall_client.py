from __future__ import annotations

import json
from typing import Any, Optional

import allure
import pymysql
import requests


class MallApiClient:
    """电商业务 API 客户端：供 API 回归与 UI 混合测试前置造数复用。"""

    def __init__(self, base_url: str, token: Optional[str] = None, timeout: float = 15.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        if token:
            self.set_token(token)

    def set_token(self, token: Optional[str]) -> None:
        if token:
            self.session.headers["Authorization"] = f"Bearer {token}"
        else:
            self.session.headers.pop("Authorization", None)

    def _req(
        self,
        method: str,
        path: str,
        *,
        params: Optional[dict[str, Any]] = None,
        json_body: Optional[dict[str, Any]] = None,
        headers: Optional[dict[str, str]] = None,
        attach: bool = True,
    ) -> requests.Response:
        resp = self.session.request(
            method=method,
            url=f"{self.base_url}/{path.lstrip('/')}",
            params=params,
            json=json_body,
            headers=headers,
            timeout=self.timeout,
        )
        if attach:
            try:
                body = resp.json()
            except ValueError:
                body = resp.text
            allure.attach(
                json.dumps(
                    {
                        "method": method,
                        "url": resp.request.url,
                        "status": resp.status_code,
                        "elapsed_ms": round(resp.elapsed.total_seconds() * 1000, 2),
                        "response": body,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                name=f"{method} {path}",
                attachment_type=allure.attachment_type.JSON,
            )
        return resp

    def login(self, username: str, password: str) -> requests.Response:
        return self._req("POST", "/api/auth/login", json_body={"username": username, "password": password})

    def list_products(self, **params: Any) -> requests.Response:
        return self._req("GET", "/api/products", params=params)

    def get_product(self, product_id: int) -> requests.Response:
        return self._req("GET", f"/api/products/{product_id}")

    def get_cart(self) -> requests.Response:
        return self._req("GET", "/api/cart")

    def add_to_cart(self, product_id: int, quantity: int = 1) -> requests.Response:
        return self._req("POST", "/api/cart/items", json_body={"product_id": product_id, "quantity": quantity})

    def update_cart(self, product_id: int, quantity: int) -> requests.Response:
        return self._req("PUT", f"/api/cart/items/{product_id}", json_body={"quantity": quantity})

    def remove_cart(self, product_id: int) -> requests.Response:
        return self._req("DELETE", f"/api/cart/items/{product_id}")

    def create_order(self, product_ids: Optional[list[int]] = None, idempotency_key: Optional[str] = None) -> requests.Response:
        headers = {"X-Idempotency-Key": idempotency_key} if idempotency_key else None
        payload: dict[str, Any] = {}
        if product_ids is not None:
            payload["product_ids"] = product_ids
        if idempotency_key is not None:
            payload["idempotency_key"] = idempotency_key
        return self._req("POST", "/api/orders", json_body=payload, headers=headers)

    def direct_order(self, product_id: int, quantity: int = 1, idempotency_key: Optional[str] = None) -> requests.Response:
        headers = {"X-Idempotency-Key": idempotency_key} if idempotency_key else None
        return self._req("POST", "/api/orders/direct", json_body={"product_id": product_id, "quantity": quantity}, headers=headers, attach=False)

    def list_orders(self) -> requests.Response:
        return self._req("GET", "/api/orders")

    def pay_order(self, order_no: str) -> requests.Response:
        return self._req("POST", f"/api/orders/{order_no}/pay")

    def cancel_order(self, order_no: str) -> requests.Response:
        return self._req("POST", f"/api/orders/{order_no}/cancel")

    def set_debug_config(self, slow_query_mode: Optional[bool] = None, safe_stock_lock: Optional[bool] = None) -> requests.Response:
        payload: dict[str, Any] = {}
        if slow_query_mode is not None:
            payload["slow_query_mode"] = slow_query_mode
        if safe_stock_lock is not None:
            payload["safe_stock_lock"] = safe_stock_lock
        return self._req("POST", "/api/debug/config", json_body=payload)


class MallDB:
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

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        with self._get_conn().cursor() as cur:
            return cur.execute(sql, params)
