from __future__ import annotations

import uuid

import allure
import pytest

from clients.agent_client import AgentServiceClient


@allure.epic("GitHub 开源 AI Agent 测试 (agent-service-toolkit)")
@allure.feature("Layer 2: SSE 流式输出、TTFT 与断连容错")
class TestSseStreaming:
    @pytest.mark.smoke
    @allure.story("SSE Token 级流式输出与 TTFT 测量")
    def test_stream_tokens_framing_and_ttft(self, agent_client: AgentServiceClient):
        tid = f"sse-{uuid.uuid4().hex[:8]}"
        res = agent_client.stream("请用流式输出介绍软件测试的重要性", agent_id="chatbot", thread_id=tid, stream_tokens=True)
        assert res.http_status == 200
        assert "text/event-stream" in res.content_type
        assert res.saw_done is True, "SSE 流必须以 data: [DONE] 正常收尾"
        assert len(res.tokens) >= 2, f"预期收到多个增量 token 分片，实际: {len(res.tokens)}"
        assert res.ttft_ms is not None and res.ttft_ms < 5000, f"TTFT 异常: {res.ttft_ms}ms"
        joined = "".join(res.tokens)
        assert "软件测试" in joined

    @allure.story("SSE 关闭 Token 流仅返回消息事件")
    def test_stream_without_tokens_emits_messages_only(self, agent_client: AgentServiceClient):
        tid = f"sse-notok-{uuid.uuid4().hex[:8]}"
        res = agent_client.stream("测试 stream_tokens=false 行为", agent_id="chatbot", thread_id=tid, stream_tokens=False)
        assert res.http_status == 200
        assert res.saw_done is True
        assert res.tokens == []
        assert len(res.messages) >= 1
        assert any(m.get("type") == "ai" for m in res.messages)

    @allure.story("SSE 客户端中途断连容错")
    def test_stream_client_mid_disconnect_resilience(self, agent_client: AgentServiceClient):
        tid = f"sse-disc-{uuid.uuid4().hex[:8]}"
        partial = agent_client.stream(
            "模拟客户端在收到第一帧后主动断开 SSE 连接",
            agent_id="chatbot",
            thread_id=tid,
            stream_tokens=True,
            disconnect_after_events=1,
        )
        assert partial.http_status == 200
        assert len(partial.events) == 1

        # 断连后立刻发起新请求，校验服务端未卡死或泄露协程崩溃
        follow_up = agent_client.invoke("断连后健康检查对话", agent_id="chatbot", thread_id=f"after-{tid}")
        assert follow_up.status_code == 200
        assert follow_up.json()["type"] == "ai"
