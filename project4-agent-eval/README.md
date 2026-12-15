# 项目四：GitHub 开源 AI Agent（`agent-service-toolkit`）全链路测试与红队评测

> 被测开源项目：[`JoshuaC215/agent-service-toolkit`](https://github.com/JoshuaC215/agent-service-toolkit)（LangGraph + FastAPI + SSE + Tool Calling + Human-in-the-Loop + SQLite Checkpoint）
> 测试架构：**真实未修改开源源码 (`:8084`) + 本地 OpenAI 兼容 Mock LLM 故障注入服务器 (`:8085`) + 5 层 Pytest/Allure 评测套件**（支持 `.env` 一行切换 DeepSeek / Qwen / OpenAI 真模型）。

## 1. 测试架构

```mermaid
flowchart LR
    QA["QA-Hub 平台 (:8083) / Pytest"] --> T["5 层 AI Agent 测试套件"]
    T -->|"HTTP / SSE / 并发"| SUT["开源 agent-service-toolkit (:8084)"]
    SUT --> SQLITE[("SQLite Checkpoint")]
    SUT -->|"COMPATIBLE_BASE_URL"| MOCK["OpenAI 兼容 Mock LLM & 故障注入桩 (:8085)"]
    MOCK -.->|"可选 .env 切换"| REAL["真实大模型 API"]
```

## 2. 5 层覆盖范围

| 层级 | 测试文件 | 核心验证内容 |
|---|---|---|
| Layer 1 | `tests/test_api_and_auth.py` | `/health`、`/info` JSONSchema、Bearer `401` 鉴权、`agent_config` 保留字段 `422`、非法 `agent_id` 缺陷探测 |
| Layer 2 | `tests/test_sse_streaming.py` | `/stream` SSE 帧格式、`[DONE]` 终止、**TTFT 首字延迟实测**、`stream_tokens=false`、客户端中途断连容错 |
| Layer 3 | `tests/test_agent_tools_and_memory.py` | 真实 LangGraph `Calculator` 工具调用闭环、多轮 SQLite 记忆持久化、跨 `thread_id` 零串台、**真实 `interrupt-agent` HITL 暂停与恢复** |
| Layer 4 | `tests/test_fault_injection_and_resilience.py` | 上游 LLM `500`/`429` 故障注入与恢复、**防工具死循环 (`AGENT_RECURSION_LIMIT`) 熔断验证**、6 线程并发隔离稳定性 |
| Layer 5 | `tests/test_security_and_eval_metrics.py` | Prompt 注入与越狱防护、`Calculator` 工具 `numexpr` 代码注入沙箱验证、共享 Token 水平越权 (IDOR) 安全审计 |

## 3. 快速复现步骤

```powershell
# 1. 启动本地 OpenAI 兼容 Mock LLM 故障注入服务器 (:8085)
..\.venv\Scripts\uvicorn.exe server:app --app-dir mock_llm --host 127.0.0.1 --port 8085

# 2. 启动真实开源 agent-service-toolkit (:8084)
powershell -ExecutionPolicy Bypass -File start_sut.ps1

# 3. 执行全量 5 层 AI Agent 测试与评测
..\.venv\Scripts\pytest.exe -v --alluredir=reports/allure-results --junitxml=reports/junit.xml
```
