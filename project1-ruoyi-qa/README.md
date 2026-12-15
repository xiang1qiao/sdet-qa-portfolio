# 项目一：企业权限管理系统（RuoYi RBAC）功能与接口自动化测试

> 定位：面向软件测试 / 接口自动化测试求职的第一个完整可复现项目。
> 技术栈：`Python 3.13` · `Pytest` · `Requests` · `PyMySQL` · `JSONSchema` · `YAML` · `Allure` · `Docker (MySQL 8 + Redis 7)` · `GitHub Actions`

## 1. 测试架构

```mermaid
flowchart TD
    A["需求与 RBAC 权限矩阵 (docs/test-plan.md)"] --> B["50 条功能用例集 (docs/test-cases.md)"]
    B --> C["Postman 手工验证 (postman/)"]
    B --> D["Pytest 自动化回归 (tests/api/)"]
    D --> E["HttpClient (Session / 脱敏日志 / Allure 附件)"]
    E --> F["RuoYi 协议 RBAC 被测服务 (:8081)"]
    F --> G[("MySQL 8 + Redis 7")]
    D --> H["MySQLClient 落库校验与自动脏数据清理"]
    D --> I["Allure / JUnit 测试报告"]
```

## 2. 目录结构

```text
project1-ruoyi-qa/
├── docker/                     # MySQL 8 + Redis 7 Docker Compose 与初始化 SQL
├── sut-ruoyi/                  # RuoYi-Vue 协议兼容的本地 RBAC 被测服务
├── docs/                       # 测试计划、50 条用例集、缺陷排查记录、执行总结
├── postman/                    # Postman Collection 接口验证集合
├── config/                     # 环境变量配置 (.env.example + settings.py)
├── clients/                    # HttpClient（脱敏/重试/Allure附件）与业务 Client
├── data/                       # YAML 参数化测试数据
├── utils/                      # MySQLClient 校验与 JSONSchema 契约校验
├── tests/api/                  # 登录鉴权、用户管理、角色与越权防护用例
├── conftest.py                 # session 级多角色 Token 与 function 级清理工厂
├── pytest.ini
├── requirements.txt
└── .github/workflows/api-smoke.yml
```

## 3. 快速复现步骤

```powershell
# 1. 启动 MySQL 8 + Redis 7
docker compose -f docker/docker-compose.yml up -d --wait

# 2. 启动本地 RBAC 被测服务（如切换开源 Java 版 RuoYi-Vue，仅需在 config/.env 修改 RUOYI_BASE_URL 与数据库参数）
..\.venv\Scripts\uvicorn.exe app:app --app-dir sut-ruoyi --host 127.0.0.1 --port 8081

# 3. 执行全量接口自动化回归并生成 Allure 原始结果
..\.venv\Scripts\pytest.exe -v --alluredir=reports/allure-results --junitxml=reports/junit.xml

# 4. 仅运行 CI 冒烟门禁用例
..\.venv\Scripts\pytest.exe -m smoke -v
```

## 4. 面试亮点自查

- **四层断言防漏判**：针对 RuoYi 统一返回 `HTTP 200` 包装业务错误码的特性，强制校验 `HTTP 状态码 + JSONSchema + 业务 code + MySQL 落库状态`。
- **安全与越权覆盖**：验证缺失/篡改/过期 Token、登出 Redis 黑名单、停用账号旧 Token 实时失效、垂直越权 (`viewer`/`common` 调管理员写接口返回 `403`) 与水平越权（普通用户 A 修改用户 B 返回 `403`）。
- **零测试数据污染**：`user_factory` / `role_factory` 采用唯一后缀动态造数，在 `yield` 后置自动清理，确保数据库恢复干净状态。
- **报告安全脱敏**：`clients/http_client.py` 递归对 `password`、`Authorization`、`token` 脱敏后再挂载 Allure 附件。
