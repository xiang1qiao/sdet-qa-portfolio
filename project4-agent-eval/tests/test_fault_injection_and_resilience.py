from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import allure
import pytest

from clients.agent_client import AgentServiceClient, MockLLMInspector
from config.settings import agent_settings


@allure.epic("GitHub 开源 AI Agent 测试 (agent-service-toolkit)")
@allure.feature("Layer 4: 故障注入、防死循环保护与并发稳定性")
class TestFaultInjectionAndResilience:
    @allure.story("上游 LLM 500 故障注入与服务存活恢复")
    def test_upstream_llm_500_isolated_and_recoverable(self, agent_client: AgentServiceClient):
        resp = agent_client.invoke("触发上游异常 [FAULT:500]", agent_id="chatbot", thread_id=f"f500-{uuid.uuid4().hex[:6]}")
        assert resp.status_code == 500
        # 故障后服务必须保持存活且后续正常对话不受影响
        ok = agent_client.invoke("故障恢复验证消息", agent_id="chatbot", thread_id=f"rec-{uuid.uuid4().hex[:6]}")
        assert ok.status_code == 200
        assert ok.json()["type"] == "ai"

    @allure.story("上游 LLM 429 限流故障注入")
    def test_upstream_llm_429_rate_limit_handled(self, agent_client: AgentServiceClient):
        resp = agent_client.invoke("触发限流 [FAULT:429]", agent_id="chatbot", thread_id=f"f429-{uuid.uuid4().hex[:6]}")
        assert resp.status_code in (429, 500)
        assert agent_client.health().status_code == 200

    @pytest.mark.smoke
    @allure.story("防死循环工具调用保护 (AGENT_RECURSION_LIMIT / remaining_steps)")
    def test_runaway_tool_loop_terminated_by_step_limit(
        self, agent_client: AgentServiceClient, mock_llm: MockLLMInspector
    ):
        """
        向 research-assistant 注入持续返回 Calculator tool_calls 的死循环故障：
        验证 LangGraph remaining_steps < 3 守卫在有限步数内强制熔断，防止无限烧 Token。
        """
        tid = f"loop-{uuid.uuid4().hex[:8]}"
        resp = agent_client.invoke("进入死循环测试 [FAULT:LOOP]", agent_id="research-assistant", thread_id=tid)
        assert resp.status_code == 200
        body = resp.json()
        assert "more steps" in body["content"].lower(), f"未触发预期步数上限提示: {body}"

        reqs = mock_llm.requests()
        assert 2 <= len(reqs) <= 15, f"预期在递归上限内熔断，实际调用次数: {len(reqs)}"

    @allure.story("多会话并发调用稳定性与零串台")
    def test_concurrent_invoke_isolation_and_stability(self):
        def _worker(idx: int) -> tuple[int, str, str]:
            c = AgentServiceClient(agent_settings.agent_base_url, auth_secret=agent_settings.auth_secret)
            marker = f"CONC_TOKEN_{idx}_{uuid.uuid4().hex[:4].upper()}"
            resp = c.invoke(f"并发测试消息 {marker}", agent_id="chatbot", thread_id=f"conc-{idx}-{uuid.uuid4().hex[:6]}")
            return resp.status_code, marker, resp.json().get("content", "")

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(_worker, range(6)))

        for status_code, marker, content in results:
            assert status_code == 200
            assert marker in content, f"并发返回内容不匹配或发生串台: expected {marker}, got {content}"
