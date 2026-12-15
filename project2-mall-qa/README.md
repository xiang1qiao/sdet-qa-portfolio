# 项目二：电商系统全链路自动化与性能测试（QA Mall）

> 定位：主简历核心项目，完整覆盖 **API 回归 + Playwright UI POM + API/UI/SQL 混合流程 + 高并发防超卖 + Locust 阶梯性能压测与调优对比 + GitHub Actions CI**。
> 技术栈：`Python 3.13` · `Pytest` · `Requests` · `Playwright` · `PyMySQL` · `JSONSchema` · `Allure` · `Locust` · `JMeter` · `Docker (MySQL 8 + Redis 7)` · `GitHub Actions`

## 1. 测试架构

```mermaid
flowchart TD
    CI["GitHub Actions / 项目三平台调度"] --> API["Pytest API 回归 (23 条)"]
    CI --> UI["Playwright POM UI 回归 (8 条)"]
    CI --> PERF["Locust 阶梯压测 + JMeter 参考脚本"]
    API & UI & PERF --> SUT["容器化电商服务 (:8082)"]
    SUT --> DB[("MySQL 8 + Redis 7")]
    API & UI --> SQL["MySQL 库存/订单状态一致性核验"]
    UI --> TRACE["失败自动截图 + Playwright Trace -> Allure"]
    PERF --> RPT["优化前后性能对比报告 (docs/performance-report.md)"]
```

## 2. 目录结构

```text
project2-mall-qa/
├── docker/                    # MySQL 8 + Redis 7 Docker Compose 与初始化 SQL
├── sut-mall/                  # FastAPI + MySQL + Redis 电商后端与 Web 商城前端（含性能/锁对比开关）
├── docs/                      # 需求追踪矩阵 RTM、性能压测报告、故障排查案例
├── config/                    # 环境配置
├── api_clients/               # MallApiClient + MallDB（复用于 API 用例与 UI 前置造数）
├── pages/                     # Playwright Page Object Model 分层封装
├── tests/
│   ├── api/                   # 登录、商品契约、购物车边界、订单状态机、幂等、15 线程并发防超卖
│   └── ui/                    # Playwright 端到端下单、API+UI+SQL 混合取消回滚、失败截图与 Trace
├── perf/                      # Locust 混合流量压测脚本、自动化对比脚本、JMeter .jmx 模板
└── .github/workflows/mall-regression.yml
```

## 3. 快速复现步骤

```powershell
# 1. 启动 MySQL 8 + Redis 7
docker compose -f docker/docker-compose.yml up -d --wait

# 2. 启动电商被测服务（浏览器访问 http://127.0.0.1:8082 查看商城页面）
..\.venv\Scripts\uvicorn.exe app:app --app-dir sut-mall --host 127.0.0.1 --port 8082

# 3. 执行全部 API + Playwright UI 回归测试
..\.venv\Scripts\pytest.exe tests/api tests/ui -v --alluredir=reports/allure-results --junitxml=reports/junit.xml

# 4. 执行 4,000 商品数据量下的 Locust 优化前后性能对比压测
powershell -ExecutionPolicy Bypass -File perf\run_perf.ps1
```
