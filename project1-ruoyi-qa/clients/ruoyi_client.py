from __future__ import annotations

from typing import Any, Optional

import requests

from clients.http_client import HttpClient


class RuoYiApiClient:
    """业务层接口封装：将登录、用户、角色接口抽象为高可读方法，解耦测试用例与 URL 细节。"""

    def __init__(self, base_url: str, token: Optional[str] = None, timeout: float = 10.0) -> None:
        self.http = HttpClient(base_url=base_url, timeout=timeout, token=token)

    def login(self, username: str, password: str) -> requests.Response:
        return self.http.request("POST", "/login", json_body={"username": username, "password": password})

    def logout(self) -> requests.Response:
        return self.http.request("POST", "/logout")

    def get_info(self, headers: Optional[dict[str, str]] = None) -> requests.Response:
        return self.http.request("GET", "/getInfo", headers=headers)

    # --- 用户管理 ---
    def list_users(self, **params: Any) -> requests.Response:
        return self.http.request("GET", "/system/user/list", params=params)

    def get_user(self, user_id: int) -> requests.Response:
        return self.http.request("GET", f"/system/user/{user_id}")

    def create_user(self, payload: dict[str, Any], idempotency_key: Optional[str] = None) -> requests.Response:
        headers = {"X-Idempotency-Key": idempotency_key} if idempotency_key else None
        return self.http.request("POST", "/system/user", json_body=payload, headers=headers)

    def update_user(self, payload: dict[str, Any]) -> requests.Response:
        return self.http.request("PUT", "/system/user", json_body=payload)

    def change_user_status(self, user_id: int, status: str) -> requests.Response:
        return self.http.request("PUT", "/system/user/changeStatus", json_body={"userId": user_id, "status": status})

    def delete_user(self, user_id: int) -> requests.Response:
        return self.http.request("DELETE", f"/system/user/{user_id}")

    # --- 角色管理 ---
    def list_roles(self, **params: Any) -> requests.Response:
        return self.http.request("GET", "/system/role/list", params=params)

    def create_role(self, payload: dict[str, Any]) -> requests.Response:
        return self.http.request("POST", "/system/role", json_body=payload)

    def update_role(self, payload: dict[str, Any]) -> requests.Response:
        return self.http.request("PUT", "/system/role", json_body=payload)

    def change_role_status(self, role_id: int, status: str) -> requests.Response:
        return self.http.request("PUT", "/system/role/changeStatus", json_body={"roleId": role_id, "status": status})

    def delete_role(self, role_id: int) -> requests.Response:
        return self.http.request("DELETE", f"/system/role/{role_id}")
