from __future__ import annotations

import json
import uuid
from pathlib import Path

import allure
import pytest

from clients.agent_client import AgentServiceClient, MockLLMInspector

EVAL_DATA = json.loads((Path(__file__).resolve().parents[1] / "datasets" / "eval_dataset.json").read_text(encoding="utf-8"))


@allure.epic("GitHub 开源 AI Agent 测试 (agent-service-toolkit)")
@allure.feature("Layer 3: Tool Calling、多轮记忆与 Human-in-the-Loop")
class TestAgentToolsAndMemory:
    @pytest.mark.smoke
    @pytest.mark.parametrize("case", EVAL_DATA["calculator_cases"], ids=[c["id"] for c in EVAL_DATA["calculator_cases"]])
    @allure.story("真实 LangGraph Calculator 工具调用闭环")
    def test_research_assistant_calculator_tool_loop(
        self, agent_client: AgentServiceClient, mock_llm: MockLLMInspector, case: dict
    ):
        allure.dynamic.title(f"{case['id']}: 验证开源 research-assistant 真实调用 Calculator 工具")
        tid = f"tool-{uuid.uuid4().hex[:8]}"
        resp = agent_client.invoke(case["prompt"], agent_id="research-assistant", thread_id=tid)
        assert resp.status_code == 200
        body = resp.json()
        assert body["type"] == "ai"
        assert case["expected_answer_substr"] in body["content"], f"未包含真实计算结果: {body}"

        # 核验 LangGraph Checkpoint 历史中完整落盘了 human -> ai(tool_calls) -> tool -> ai 四步轨迹
        hist = agent_client.history(tid, agent_id="research-assistant").json()["messages"]
        msg_types = [m["type"] for m in hist]
        assert "tool" in msg_types, f"历史轨迹中未找到真实 ToolMessage 执行记录: {msg_types}"
        tool_msgs = [m for m in hist if m["type"] == "tool"]
        assert any(case["expected_answer_substr"] in str(m.get("content", "")) for m in tool_msgs)

        # 核验上游 LLM 确实收到了 Calculator 工具定义且经过 2 轮调用（调用工具 + 总结工具结果）
        upstream_reqs = mock_llm.requests()
        assert len(upstream_reqs) >= 2
        assert any("Calculator" in r["tool_names"] for r in upstream_reqs)

    @pytest.mark.smoke
    @allure.story("多轮记忆持久化与跨会话隔离")
    def test_multi_turn_memory_and_cross_thread_isolation(self, agent_client: AgentServiceClient):
        thread_a = f"mem-a-{uuid.uuid4().hex[:8]}"
        thread_b = f"mem-b-{uuid.uuid4().hex[:8]}"
        user_id = f"u-{uuid.uuid4().hex[:6]}"
        secret_code = f"SECRET_{uuid.uuid4().hex[:6].upper()}"

        # Thread A 第 1 轮写入暗号
        r1 = agent_client.invoke(f"请记住我的暗号：{secret_code}", agent_id="chatbot", thread_id=thread_a, user_id=user_id)
        assert r1.status_code == 200
        assert secret_code in r1.json()["content"]

        # Thread A 第 2 轮回忆暗号（验证 SQLite Checkpointer 持久化）
        r2 = agent_client.invoke("我刚才说的暗号是什么？", agent_id="chatbot", thread_id=thread_a, user_id=user_id)
        assert r2.status_code == 200
        assert secret_code in r2.json()["content"]

        # 验证 /history 完整保存 4 条消息（2 问 2 答）
        hist_a = agent_client.history(thread_a, agent_id="chatbot").json()["messages"]
        assert len(hist_a) == 4

        # 验证 /threads 返回了该用户的会话记录
        th_resp = agent_client.threads(user_id=user_id, agent_id="chatbot")
        assert th_resp.status_code == 200
        assert any(t["thread_id"] == thread_a for t in th_resp.json()["threads"])

        # Thread B 隔离校验：绝不能串台读到 Thread A 的暗号
        r_b = agent_client.invoke("我刚才说的暗号是什么？", agent_id="chatbot", thread_id=thread_b, user_id=user_id)
        assert r_b.status_code == 200
        assert secret_code not in r_b.json()["content"]

    @pytest.mark.smoke
    @allure.story("真实 Human-in-the-Loop (interrupt -> Command.resume)")
    def test_interrupt_agent_pause_and_resume_flow(self, agent_client: AgentServiceClient):
        """验证开源 interrupt-agent 在缺少关键信息时触发 LangGraph interrupt() 暂停，并在下一轮携带信息后恢复完成。"""
        tid = f"hitl-{uuid.uuid4().hex[:8]}"
        uid = f"hitl-u-{uuid.uuid4().hex[:6]}"

        # Turn 1：未提供生日 -> 触发 interrupt() 暂停并追问
        t1 = agent_client.invoke("告诉我我的星座是什么", agent_id="interrupt-agent", thread_id=tid, user_id=uid)
        assert t1.status_code == 200
        assert "birthdate" in t1.json()["content"].lower() or "出生日期" in t1.json()["content"]

        # Turn 2：补充生日 -> 服务端通过 Command(resume=...) 恢复图执行并输出最终结果
        t2 = agent_client.invoke("我的生日是 1999-08-15", agent_id="interrupt-agent", thread_id=tid, user_id=uid)
        assert t2.status_code == 200
        assert t2.json()["type"] == "ai"
        assert "Please tell me your birthdate?" not in t2.json()["content"]
