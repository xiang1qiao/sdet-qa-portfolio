# 项目三：轻量级自动化测试管理平台（QA-Hub）+ AI 评测扩展

> 定位：测试开发（SDET）进阶项目，参考 MeterSphere 模块组织，且**直接纳管并调度运行项目一与项目二的真实 Pytest 回归套件**。
> 技术栈：`FastAPI` · `SQLAlchemy 2.0` · `Pydantic v2` · `JWT RBAC` · `受控异步 Pytest Runner` · `原生零依赖 Web 控制台` · `RAG/Agent 离线评测套件`

## 1. 平台架构与安全设计

```mermaid
flowchart TD
    UI["Web 控制台 (:8083) / REST API"] --> AUTH["JWT 鉴权 + 角色权限 (admin/qa/viewer)"]
    AUTH --> GUARD["防 RCE / SSRF 安全闸门 (白名单套件 + 白名单 marker + 禁 shell=True)"]
    GUARD --> TM["TaskManager (异步线程池 + 同计划互斥锁 + 状态机)"]
    TM --> DB[("SQLAlchemy DB + 审计日志")]
    TM --> R1["项目一 RuoYi 冒烟/全量"]
    TM --> R2["项目二 电商 API / Playwright UI"]
    TM --> R3["AI 评测套件 (RAG + Agent)"]
    R1 & R2 & R3 --> ART["实时日志 + JUnit XML + Allure 产物"]
```

## 2. 面试必问亮点

1. **防任意代码执行（RCE）纵深防护**：不开放代码上传；仅允许执行 `REGISTERED_SUITES` 白名单套件；`subprocess.Popen(..., shell=False)` 严格列表传参；正则白名单校验 `-m` 表达式；主机白名单防 SSRF。
2. **完整任务状态机与自愈**：`PENDING → RUNNING → SUCCESS / FAILED / TIMEOUT / CANCELLED`，启动时自动回收宕机遗留僵尸任务；按 `plan_id` 加并发互斥锁防重复触发；超时强制终止子进程。
3. **精准区分 `Retry` 与 `Rerun`**：
   - `POST /api/tasks/{id}/retry`：仅针对 `FAILED/TIMEOUT` 任务，沿用原快照参数、绑定 `parent_task_id`、递增 `attempt`（受 `max_retries` 限制）并附加 `--lf` 重试失败用例。
   - `POST /api/tasks/{id}/rerun`：基于计划最新配置新建独立任务（`attempt=1`）。
4. **AI 应用差异化评测（`ai_eval_suite/`）**：覆盖 RAG 检索 `Recall@2`、引用证据忠实度、无依据问题拒答防幻觉、Agent 工具选择与参数 JSONSchema、高危操作 HITL 确认及 Prompt 注入安全拦截。

## 3. 快速启动与验证

```powershell
# 1. 启动平台服务（打开 http://127.0.0.1:8083 即可使用 Web 控制台）
..\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --host 127.0.0.1 --port 8083

# 2. 运行平台自身自动化测试 + AI 评测套件 + 跨项目联动验收
..\.venv\Scripts\pytest.exe tests/ ai_eval_suite/ -v
```
- 默认测试账号：`admin / Admin@123`（管理员）、`qa_engineer / Qa@123456`（测试工程师）、`viewer / Viewer@123`（只读）。
