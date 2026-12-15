from __future__ import annotations

import copy
import json
import logging
from typing import Any, Optional

import allure
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger("ruoyi_qa")

SENSITIVE_KEYS = {"password", "token", "authorization", "secret", "password_hash"}


def mask_sensitive(obj: Any) -> Any:
    """递归脱敏请求头、请求体及响应体中的敏感字段，防止测试报告泄露密码与完整令牌。"""
    if isinstance(obj, dict):
        masked: dict[str, Any] = {}
        for k, v in obj.items():
            if str(k).lower() in SENSITIVE_KEYS:
                if isinstance(v, str) and len(v) > 12:
                    masked[k] = f"{v[:6]}***{v[-4:]}"
                else:
                    masked[k] = "***REDACTED***"
            else:
                masked[k] = mask_sensitive(v)
        return masked
    if isinstance(obj, list):
        return [mask_sensitive(i) for i in obj]
    return obj


class HttpClient:
    """统一 HTTP 客户端：Session 复用、超时控制、失败重试、敏感信息脱敏与 Allure 证据挂载。"""

    def __init__(self, base_url: str, timeout: float = 10.0, token: Optional[str] = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        retries = Retry(total=2, backoff_factor=0.2, status_forcelist=[502, 503, 504], allowed_methods=["GET"])
        adapter = HTTPAdapter(max_retries=retries)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)
        if token:
            self.set_token(token)

    def set_token(self, token: Optional[str]) -> None:
        if token:
            self.session.headers["Authorization"] = f"Bearer {token}"
        else:
            self.session.headers.pop("Authorization", None)

    def request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[dict[str, Any]] = None,
        json_body: Optional[dict[str, Any]] = None,
        headers: Optional[dict[str, str]] = None,
        attach_allure: bool = True,
    ) -> requests.Response:
        url = f"{self.base_url}/{path.lstrip('/')}"
        merged_headers = dict(self.session.headers)
        if headers:
            merged_headers.update(headers)

        resp = self.session.request(
            method=method.upper(),
            url=url,
            params=params,
            json=json_body,
            headers=headers,
            timeout=self.timeout,
        )

        try:
            resp_payload: Any = resp.json()
        except ValueError:
            resp_payload = resp.text

        evidence = {
            "request": {
                "method": method.upper(),
                "url": resp.request.url,
                "headers": mask_sensitive(copy.deepcopy(merged_headers)),
                "json": mask_sensitive(copy.deepcopy(json_body)) if json_body else None,
            },
            "response": {
                "http_status": resp.status_code,
                "elapsed_ms": round(resp.elapsed.total_seconds() * 1000, 2),
                "body": mask_sensitive(resp_payload),
            },
        }
        logger.info("%s %s -> HTTP %s (%.1fms)", method.upper(), path, resp.status_code, evidence["response"]["elapsed_ms"])
        if attach_allure:
            allure.attach(
                json.dumps(evidence, ensure_ascii=False, indent=2),
                name=f"{method.upper()} {path}",
                attachment_type=allure.attachment_type.JSON,
            )
        return resp
