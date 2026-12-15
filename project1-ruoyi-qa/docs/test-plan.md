# 项目一：企业权限管理系统（RBAC）测试计划

## 1. 测试背景与目标

本项目围绕遵循 RuoYi-Vue 业务模型与接口契约的**企业后台权限管理系统（RBAC）**开展功能测试、接口手工验证、接口自动化回归与数据库落库一致性校验，验证核心鉴权、用户生命周期与角色越权防护机制的可靠性。

## 2. 测试范围

| 模块 | 在测范围（In Scope） | 暂不覆盖（Out of Scope） |
|---|---|---|
| **登录与鉴权** | 账号密码登录、错误凭据拦截、停用账号拦截、Token 校验、篡改/过期 Token 拦截、登出后 Token 黑名单失效、用户信息获取 (`/getInfo`) | 第三方 OAuth 登录、短信验证码登录 |
| **用户管理** | 用户新增/查询/分页/筛选/修改/停用启用/删除、用户名唯一性、参数边界校验、重复提交、数据库 `sys_user`/`sys_user_role` 落库一致性 | 批量 Excel 导入导出 |
| **角色与权限（RBAC）** | 角色新增/查询/修改/停用/删除、权限标识绑定（`system:user:*`、`system:role:*`）、**垂直越权拦截**（普通用户调管理员接口）、**水平越权拦截**、角色停用后权限实时收回 | 细粒度自定义部门树 UI 拖拽 |

## 3. RBAC 权限矩阵（核心设计依据）

| 接口路径与方法 | 所需权限标识 | 超级管理员 (`admin`) | 仅查询角色 (`viewer`) | 无权限/普通角色 (`common`) | 未登录 / 失效 Token |
|---|---|---|---|---|---|
| `POST /login` | 公开 | 允许 (200) | 允许 (200) | 允许 (200) | 允许 (200) |
| `GET /getInfo` | 登录态 | 允许 (200) | 允许 (200) | 允许 (200) | 拒绝 (code=401) |
| `GET /system/user/list` | `system:user:list` | 允许 (200) | 允许 (200) | **拒绝 (code=403)** | 拒绝 (code=401) |
| `POST /system/user` | `system:user:add` | 允许 (200) | **拒绝 (code=403)** | **拒绝 (code=403)** | 拒绝 (code=401) |
| `PUT /system/user` | `system:user:edit` | 允许 (200) | **拒绝 (code=403)** | **拒绝 (code=403)** | 拒绝 (code=401) |
| `DELETE /system/user/{id}` | `system:user:remove` | 允许 (200) | **拒绝 (code=403)** | **拒绝 (code=403)** | 拒绝 (code=401) |
| `PUT /system/user/changeStatus` | `system:user:edit` | 允许 (200) | **拒绝 (code=403)** | **拒绝 (code=403)** | 拒绝 (code=401) |
| `GET /system/role/list` | `system:role:list` | 允许 (200) | 允许 (200) | **拒绝 (code=403)** | 拒绝 (code=401) |
| `POST /system/role` | `system:role:add` | 允许 (200) | **拒绝 (code=403)** | **拒绝 (code=403)** | 拒绝 (code=401) |
| `DELETE /system/role/{id}` | `system:role:remove` | 允许 (200) | **拒绝 (code=403)** | **拒绝 (code=403)** | 拒绝 (code=401) |

> **关键契约说明**：系统遵循 RuoYi 统一包装风格，HTTP 协议层通常返回 `200 OK`，真实业务结果由 JSON 体中的 `code` 字段表达（`200` 成功、`401` 未认证、`403` 无权限、`400/500` 业务异常）。因此测试框架**禁止仅断言 `HTTP 200`**，必须叠加业务码 + JSONSchema + MySQL 落库校验。

## 4. 测试策略与方法

- **用例设计方法**：等价类划分、边界值分析、判定表（权限组合）、状态迁移法（用户正常/停用/删除）、错误推测法（SQL 注入/超长字符/篡改 Token/禁止删除超级管理员）。
- **自动化分层**：Pytest + Requests 封装 `APIClient`（Session 复用 + 敏感字段脱敏 + Allure 附件）；YAML 驱动异常与边界用例；PyMySQL 直连 MySQL 核验落库并在 `fixture` 的 `yield` 中自动清理脏数据。
- **失败定位分类**：严格区分「业务缺陷」「脚本缺陷」「环境异常」，每次执行产出可追溯 Allure 报告。

## 5. 准入与准出标准

- **准入标准**：Docker 容器（MySQL 8 + Redis 7 + RBAC API 服务）健康检查 `/health` 返回 `200`；基础种子账号（`admin`、`viewer`、`common`）初始化完成。
- **准出标准**：核心冒烟用例 100% 通过；所有 P0/P1 级别权限越权与数据一致性用例 100% 通过；测试结束后 MySQL 中无残留临时测试脏数据；Allure 报告生成且无明文密码/完整 Token 泄露。
