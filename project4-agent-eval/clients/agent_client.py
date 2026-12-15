from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Optional

import allure
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


@dataclass
class StreamResult:
    http_status: int
    content_type: str
    events: list[dict[str, Any]]
    tokens: list[str]
    messages: list[dict[str, Any]]
    saw_done: bool
    ttft_ms: Optional[float]
    total_ms: float


class AgentServiceClient:
    """JoshuaC215/agent-service-toolkit 接口测试客户端（支持鉴权脱敏、SSE 流解析与 TTFT 统计）。"""

    def __init__(self, base_url: str, auth_secret: Optional[str] = None, timeout: float = 25.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        retries = Retry(total=2, connect=2, read=1, backoff_factor=0.1, allowed_methods=["GET"])
        adapter = HTTPAdapter(max_retries=retries)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)
        if auth_secret:
            self.session.headers["Authorization"] = f"Bearer {auth_secret}"

    def _attach(self, name: str, data: Any) -> None:
        allure.attach(
            json.dumps(data, ensure_ascii=False, indent=2),
            name=name,
            attachment_type=allure.attachment_type.JSON,
        )

    def health(self) -> requests.Response:
        return self.session.get(f"{self.base_url}/health", timeout=self.timeout)

    def info(self) -> requests.Response:
        resp = self.session.get(f"{self.base_url}/info", timeout=self.timeout)
        self._attach("GET /info", {"status": resp.status_code, "body": _safe_json(resp)})
        return resp

    def invoke(
        self,
        message: str,
        *,
        agent_id: str = "research-assistant",
        thread_id: Optional[str] = None,
        user_id: Optional[str] = None,
        model: Optional[str] = None,
        agent_config: Optional[dict[str, Any]] = None,
    ) -> requests.Response:
        payload: dict[str, Any] = {"message": message}
        if thread_id:
            payload["thread_id"] = thread_id
        if user_id:
            payload["user_id"] = user_id
        if model:
            payload["model"] = model
        if agent_config is not None:
            payload["agent_config"] = agent_config

        t0 = time.perf_counter()
        resp = self.session.post(f"{self.base_url}/{agent_id}/invoke", json=payload, timeout=self.timeout)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        self._attach(
            f"POST /{agent_id}/invoke",
            {"request": payload, "status": resp.status_code, "elapsed_ms": elapsed_ms, "body": _safe_json(resp)},
        )
        return resp

    def stream(
        self,
        message: str,
        *,
        agent_id: str = "chatbot",
        thread_id: Optional[str] = None,
        user_id: Optional[str] = None,
        model: Optional[str] = None,
        stream_tokens: bool = True,
        disconnect_after_events: Optional[int] = None,
    ) -> StreamResult:
        payload: dict[str, Any] = {"message": message, "stream_tokens": stream_tokens}
        if thread_id:
            payload["thread_id"] = thread_id
        if user_id:
            payload["user_id"] = user_id
        if model:
            payload["model"] = model

        events: list[dict[str, Any]] = []
        tokens: list[str] = []
        messages: list[dict[str, Any]] = []
        saw_done = False
        ttft_ms: Optional[float] = None
        t0 = time.perf_counter()

        with self.session.post(
            f"{self.base_url}/{agent_id}/stream",
            json=payload,
            stream=True,
            timeout=self.timeout,
        ) as resp:
            http_status = resp.status_code
            content_type = resp.headers.get("content-type", "")
            for raw_line in resp.iter_lines(decode_unicode=True):
                if not raw_line or not raw_line.startswith("data: "):
                    continue
                data_str = raw_line[6:].strip()
                if data_str == "[DONE]":
                    saw_done = True
                    break
                ev = json.loads(data_str)
                events.append(ev)
                if ev.get("type") == "token":
                    if ttft_ms is None:
                        ttft_ms = round((time.perf_counter() - t0) * 1000, 2)
                    tokens.append(str(ev.get("content", "")))
                elif ev.get("type") == "message":
                    messages.append(ev.get("content", {}))
                if disconnect_after_events is not None and len(events) >= disconnect_after_events:
                    break

        total_ms = round((time.perf_counter() - t0) * 1000, 2)
        result = StreamResult(
            http_status=http_status,
            content_type=content_type,
            events=events,
            tokens=tokens,
            messages=messages,
            saw_done=saw_done,
            ttft_ms=ttft_ms,
            total_ms=total_ms,
        )
        self._attach(
            f"POST /{agent_id}/stream",
            {
                "request": payload,
                "status": http_status,
                "ttft_ms": ttft_ms,
                "total_ms": total_ms,
                "event_count": len(events),
                "token_count": len(tokens),
                "saw_done": saw_done,
            },
        )
        return result

    def history(self, thread_id: str, agent_id: str = "research-assistant") -> requests.Response:
        return self.session.post(
            f"{self.base_url}/{agent_id}/history",
            json={"thread_id": thread_id},
            timeout=self.timeout,
        )

    def threads(self, user_id: str, agent_id: str = "chatbot", limit: int = 20) -> requests.Response:
        return self.session.get(
            f"{self.base_url}/{agent_id}/threads",
            params={"user_id": user_id, "limit": limit},
            timeout=self.timeout,
        )


class MockLLMInspector:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")

    def reset(self) -> None:
        requests.post(f"{self.base_url}/mock/reset", timeout=5)

    def requests(self) -> list[dict[str, Any]]:
        return requests.get(f"{self.base_url}/mock/requests", timeout=5).json()["items"]


def _safe_json(resp: requests.Response) -> Any:
    try:
        return resp.json()
    except ValueError:
        return resp.text[:500]
