from __future__ import annotations

import allure
import pytest
from jsonschema import validate

from clients.agent_client import AgentServiceClient
from config.settings import agent_settings

INFO_SCHEMA = {
    "type": "object",
    "required": ["agents", "models", "default_agent", "default_model"],
    "properties": {
        "agents": {
            "type": "array",
            "minItems": 3,
            "items": {
                "type": "object",
                "required": ["key", "description"],
                "properties": {"key": {"type": "string"}, "description": {"type": "string"}},
            },
        },
        "models": {"type": "array", "minItems": 1},
        "default_agent": {"type": "string"},
        "default_model": {"type": "string"},
    },
}


@allure.epic("GitHub 开源 AI Agent 测试 (agent-service-toolkit)")
@allure.feature("Layer 1: 常规接口、契约与鉴权测试")
class TestApiAndAuth:
    @pytest.mark.smoke
    @allure.story("健康检查")
    def test_health_public_ok(self, anon_agent_client: AgentServiceClient):
        resp = anon_agent_client.health()
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    @pytest.mark.smoke
    @allure.story("Bearer 鉴权拦截")
    def test_info_requires_valid_bearer_token(self, anon_agent_client: AgentServiceClient):
        assert anon_agent_client.info().status_code == 401
        wrong = AgentServiceClient(agent_settings.agent_base_url, auth_secret="wrong-secret-token")
        assert wrong.info().status_code == 401

    @pytest.mark.smoke
    @allure.story("服务元数据契约校验")
    def test_info_schema_and_registered_agents(self, agent_client: AgentServiceClient):
        resp = agent_client.info()
        assert resp.status_code == 200
        body = resp.json()
        validate(instance=body, schema=INFO_SCHEMA)
        agent_keys = {a["key"] for a in body["agents"]}
        assert {"chatbot", "research-assistant", "interrupt-agent"}.issubset(agent_keys)
        assert "openai-compatible" in body["models"]

    @allure.story("入参边界与保留字段防护")
    @pytest.mark.parametrize("reserved_key", ["thread_id", "user_id", "model"])
    def test_agent_config_reserved_keys_rejected_422(self, agent_client: AgentServiceClient, reserved_key: str):
        resp = agent_client.invoke(
            "hello",
            agent_id="chatbot",
            agent_config={reserved_key: "injected_value"},
        )
        assert resp.status_code == 422

    @allure.story("入参 Schema 校验")
    def test_missing_required_message_returns_422(self, agent_client: AgentServiceClient):
        resp = agent_client.session.post(
            f"{agent_settings.agent_base_url}/chatbot/invoke",
            json={"thread_id": "t-empty"},
            timeout=agent_settings.timeout,
        )
        assert resp.status_code == 422

    @allure.story("真实开源缺陷探测：非法 agent_id 异常处理")
    def test_unknown_agent_id_error_handling(
        self, agent_client: AgentServiceClient, anon_agent_client: AgentServiceClient
    ):
        """
        实测开源仓库行为：src/agents/agents.py::get_agent() 直接下标访问 agents[agent_id]，
        未捕获 KeyError 转换为 404，导致服务端返回 500（已在 docs/bug-and-security-findings.md 归档为真实开源缺陷）。
        """
        resp = agent_client.invoke("hello", agent_id="non_existent_agent_999")
        assert resp.status_code in (404, 500)
        # 服务端遇到未捕获异常会主动断开当前 Keep-Alive 连接，使用新连接确认进程存活
        assert anon_agent_client.health().status_code == 200
