# 项目一：企业权限管理系统（RuoYi RBAC）测试执行总结报告

- **执行日期**：2026-12-14
- **被测环境**：本地 Docker Compose（MySQL 8.0-debian `:13306` + Redis 7-alpine `:16379`）+ RuoYi 协议 RBAC 服务 (`http://127.0.0.1:8081`)
- **执行命令**：`pytest -v --alluredir=reports/allure-results --junitxml=reports/junit.xml`

## 1. 统计口径与真实执行结果

| 统计维度 | 真实结果 | 口径说明 |
|---|---|---|
| 手工设计用例总数 | **50 条** | 详见 [test-cases.md](file:///e:/test_job/project1-ruoyi-qa/docs/test-cases.md)（登录 14、用户 20、角色与越权 16） |
| 自动化实现用例数 | **36 条**（参数化展开后） | 覆盖登录鉴权 12 条、用户 CRUD 与边界 16 条、角色与 RBAC 越权 8 条 |
| 首次执行结果 | **35 / 36 通过**（97.2%） | 暴露 `init.sql` 缺失 `SET NAMES utf8mb4;` 导致种子中文角色名模糊检索未命中 |
| 修复复测结果 | **36 / 36 通过**（**100%**，0 警告） | 补齐 `SET NAMES utf8mb4;` 与 MySQL UTF-8 启动参数后全量稳定通过 |
| 数据库残留脏数据 | **0 条** | `user_factory` / `role_factory` 在 `yield` teardown 阶段自动物理清理 |
| 产物留存 | `reports/allure-results/`、`reports/junit.xml` | 已启用 `password`/`Authorization`/`token` 递归脱敏 |

## 2. 上线质量评估结论

- 核心鉴权（错密、SQL 注入防护、缺/伪造/过期 Token、登出 Redis 黑名单、停用账号旧 Token 实时失效）全部验证通过；
- RBAC 垂直越权（只读角色与普通员工调管理员写接口返回 `403`）及水平越权（普通员工 A 读写普通员工 B 返回 `403`）全部拦截生效且 DB 无脏写；
- **结论**：具备可上线与 CI 冒烟门禁准出条件。
