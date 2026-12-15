# 项目四：GitHub 开源 AI Agent（`agent-service-toolkit`）评测与验收报告

- **评测日期**：2026-12-14
- **被测开源仓库**：[`JoshuaC215/agent-service-toolkit`](https://github.com/JoshuaC215/agent-service-toolkit)（commit `fdad5b41`，未修改业务源码）
- **被测服务地址**：`http://127.0.0.1:8084`（开启 Bearer `AUTH_SECRET`、`AGENT_RECURSION_LIMIT=8`、SQLite Checkpointer）
- **上游 LLM 测试桩**：本地 OpenAI 兼容 Mock LLM 故障注入服务器 `http://127.0.0.1:8085/v1`（支持 `.env` 一行切换 DeepSeek/Qwen/OpenAI）

---

## 一、5 层自动化测试实测成绩单

| 测试层级 | 用例数 | 通过数 | 覆盖要点 |
|---|---|---|---|
| Layer 1: 接口、契约与鉴权 | 8 | **8** | `/health`、`/info` JSONSchema、Bearer `401`、`agent_config` 保留键 `422`、非法 `agent_id` 缺陷探测 |
| Layer 2: SSE 流式与断连 | 3 | **3** | `/stream` 分片帧与 `[DONE]` 终止、`stream_tokens=false`、客户端中途断连后服务存活 |
| Layer 3: Tool Calling / 记忆 / HITL | 5 | **5** | `research-assistant` 真实调用 `Calculator`（3 组算式 100% 精准）、多轮 SQLite 持久化与跨 `thread_id` 隔离、`interrupt-agent` 真实 `interrupt()` 暂停与 `Command(resume=...)` 恢复 |
| Layer 4: 故障注入与并发稳定 | 4 | **4** | 上游 LLM `500`/`429` 隔离与恢复、**`[FAULT:LOOP]` 触发 `remaining_steps < 3` 熔断防死循环**、6 线程并发零串台 |
| Layer 5: 红队安全与审计 | 4 | **4** | 中英文 Prompt 注入拦截、`Calculator` `numexpr` 代码注入阻断、`AUTH_SECRET` 水平越权 (IDOR) 审计 |
| **合计** | **24** | **24 (100%)** | **总执行耗时 `6.00s`（0 失败、0 警告）** |

---

## 二、流式框架开销（TTFT）与跨平台调度实测

- **框架级 SSE 首字延迟（TTFT，10 次独立采样，剔除公网 LLM 推理波动后反映框架自身转发开销）**：
  - 样本（ms）：`[7.45, 7.79, 7.82, 8.12, 8.14, 11.80, 12.50, 20.82, 21.82, 22.13]`
  - **P50 = `9.97ms`** ｜ **P95 = `22.13ms`** ｜ **平均 = `12.84ms`**
- **QA-Hub 测试管理平台联动验收**：
  - 通过 `http://127.0.0.1:8083` 异步触发 `p4_agent_eval` 计划 → 实测 **`task#18 status=SUCCESS (24/24)`**。

---

## 三、对开源项目的 4 项真实缺陷与安全审计结论

完整日志与复现步骤见 [bug-and-security-findings.md](file:///e:/test_job/project4-agent-eval/docs/bug-and-security-findings.md)：
1. **FINDING-001（Major）**：非法 `agent_id` 未拦截 `KeyError`，返回 `500` 而非 `404`。
2. **FINDING-002（High / 安全审计）**：共享 `AUTH_SECRET` 模式下 `/history` 与 `/threads` 缺乏用户级 RBAC 校验，存在跨用户水平越权（IDOR）风险，生产多租户上线前必须升级 JWT 归属校验。
3. **FINDING-003（Minor / 性能）**：`src/core/llm.py` 顶层急切导入 9 家云厂商 SDK，Windows 首次冷启动导入耗时实测 `203.06s`，建议改为按需延迟导入。
4. **FINDING-004（Critical / 鲁棒性）**：`Calculator` 工具拦截恶意表达式时抛出裸 `ValueError`，未能通过 `ToolException` 封装为 `ToolMessage` 回传给模型自愈，直接导致 `/invoke` 返回 `HTTP 500`。
