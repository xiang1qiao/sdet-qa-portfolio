# 软件测试与测试开发（SDET）求职实战作品集

> 本工作区 (`e:\test_job`) 完整落地了**三大互相联动的真实可运行求职项目**与 **6 份系统化面试八股背诵手册**，全部用例与性能压测均已在本机 Docker（MySQL 8 + Redis 7）环境下真实跑通验证。

## 1. 作品集总览与实测成绩单

| 模块 | 路径 | 核心技术栈 | 真实运行验收结果 |
|---|---|---|---|
| **面试八股与逐字稿** | [`docs/interview-prep/`](file:///e:/test_job/docs/interview-prep/) | 测试理论 / 网络 / 自动化 / SQL / Linux / 性能 / 测开 / AI 测试 | **6 份**速背手册 + 已回填真实数据的简历模板 |
| **项目一：RuoYi RBAC 权限接口自动化** | [`project1-ruoyi-qa/`](file:///e:/test_job/project1-ruoyi-qa/) | Pytest · Requests · PyMySQL · JSONSchema · YAML · Allure · Docker · CI | 50 条设计用例 / **36/36 自动化通过 (100%)** |
| **项目二：电商全链路 API+UI+性能压测** | [`project2-mall-qa/`](file:///e:/test_job/project2-mall-qa/) | Pytest · Playwright POM · MySQL · Redis · Locust · JMeter · CI | **31/31 通过 (23 API + 8 UI, 20.53s)** · 列表 P95 `13ms→7ms` · 40 VU `187.36 RPS` |
| **项目三：轻量级测试管理平台 + AI 评测** | [`project3-test-platform/`](file:///e:/test_job/project3-test-platform/) | FastAPI · SQLAlchemy · JWT RBAC · 受控 Pytest Runner · Web 控制台 | **13/13 通过 (8.40s)** · 实测异步调度项目一/四成功 |
| **项目四：GitHub 开源 AI Agent 测试与红队评测** | [`project4-agent-eval/`](file:///e:/test_job/project4-agent-eval/) | `JoshuaC215/agent-service-toolkit` · LangGraph · SSE · OpenAI Mock 故障注入桩 | **24/24 通过 (6.00s)** · TTFT P95 `22.13ms` · 发现 **4 项真实开源缺陷/安全审计结论** |

## 2. 面试八股速背直达

1. [01-测试理论与用例设计八股.md](file:///e:/test_job/docs/interview-prep/01-测试理论与用例设计八股.md)
2. [02-接口与UI自动化高频八股.md](file:///e:/test_job/docs/interview-prep/02-接口与UI自动化高频八股.md)
3. [03-数据库Linux抓包与缺陷定位八股.md](file:///e:/test_job/docs/interview-prep/03-数据库Linux抓包与缺陷定位八股.md)
4. [04-性能测试与CI工程化八股.md](file:///e:/test_job/docs/interview-prep/04-性能测试与CI工程化八股.md)
5. [05-测开平台与AI测试差异化八股.md](file:///e:/test_job/docs/interview-prep/05-测开平台与AI测试差异化八股.md)
6. [06-简历模板与三大项目面试逐字稿.md](file:///e:/test_job/docs/interview-prep/06-简历模板与三大项目面试逐字稿.md)

## 3. 一键启动三套本地服务（面试演示专用）

```powershell
# 启动项目一与项目二的 Docker MySQL 8 + Redis 7
docker compose -f e:\test_job\project1-ruoyi-qa\docker\docker-compose.yml up -d --wait
docker compose -f e:\test_job\project2-mall-qa\docker\docker-compose.yml up -d --wait

# 分别在三个终端启动服务（端口互不冲突，可同时运行）
e:\test_job\.venv\Scripts\uvicorn.exe app:app --app-dir e:\test_job\project1-ruoyi-qa\sut-ruoyi --host 127.0.0.1 --port 8081
e:\test_job\.venv\Scripts\uvicorn.exe app:app --app-dir e:\test_job\project2-mall-qa\sut-mall --host 127.0.0.1 --port 8082
e:\test_job\.venv\Scripts\uvicorn.exe app.main:app --app-dir e:\test_job\project3-test-platform\backend --host 127.0.0.1 --port 8083
```

- **电商商城 Web 页面**：http://127.0.0.1:8082 （账号 `buyer1 / Buyer@123`）
- **QA-Hub 测试管理平台控制台**：http://127.0.0.1:8083 （账号 `admin / Admin@123`，可一键触发项目一/二/AI 评测并实时查看日志）

## 4. 你的 3 天求职消化建议

- **第 1 天**：背完 `01` + `02`，亲手跑一遍 `project1-ruoyi-qa`，把简历改成项目一+项目二版本立刻开始投第一批岗位（不要等完美再投！）。
- **第 2 天**：背完 `03` + `04`，亲自打开 http://127.0.0.1:8082 和 `project2-mall-qa` 的 `reports/perf/after_40u.html` 报告，熟记连接池 + 联合索引 + Redis 缓存 + 乐观锁防超卖四段排错经历。
- **第 3 天**：背完 `05` + `06`，打开 http://127.0.0.1:8083 点一遍“执行测试计划 → 看日志 → 重跑”，对照 `06` 模拟口述 2 遍即可自信上场面试。
