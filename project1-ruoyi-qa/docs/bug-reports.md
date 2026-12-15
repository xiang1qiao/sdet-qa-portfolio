# 项目一：缺陷与故障排查记录

> **记录原则**：严禁虚构不存在的线上缺陷。本文件记录在本地 RBAC 测试环境执行过程中实际发现或通过**显式标注的故障演练**复现的缺陷与根因定位证据。

---

## BUG-P1-001（故障演练 / 安全回归验证）：仅校验 HTTP 200 导致业务异常漏判

- **严重程度**：Critical（严重） ｜ **优先级**：P0
- **状态**：已通过框架四层断言机制彻底防呆
- **问题现象**：
  - 早期接口脚本仅检查 `assert resp.status_code == 200`。当调用 `POST /system/user` 提交重复用户名或普通用户 `viewer` 越权调用 `DELETE /system/user/2` 时，服务端按 RuoYi 统一包装规范返回 `HTTP 200 OK`，但响应体为 `{"code": 403, "msg": "没有权限，请联系管理员授权"}`。旧断言误判为测试通过。
- **定位证据**：
  - 抓包响应头：`HTTP/1.1 200 OK`
  - 响应体：`{"code": 403, "msg": "没有权限，请联系管理员授权", "data": null}`
- **解决与防回归措施**：
  - 在 `clients/http_client.py` 与各用例中强制断言业务码 `body["code"]` + JSONSchema 校验 + 数据库 `SELECT` 落库确认，并将完整脱敏请求与响应体挂载至 Allure 报告附件。

---

## BUG-P1-002（边界与状态迁移验证）：用户被停用后已签发旧 Token 未立即失效的风险检查

- **严重程度**：Blocker（致命/安全） ｜ **优先级**：P0
- **状态**：已验证修复（服务端鉴权实时联动 DB/Redis 状态）
- **复现步骤**：
  1. 测试用户 `u_temp` 正常登录获取有效 JWT `token_A`；
  2. 管理员调用 `PUT /system/user/changeStatus` 将 `u_temp` 状态改为 `status='1'`（停用）；
  3. 立即携带 `token_A` 调用 `GET /getInfo`。
- **预期结果**：业务码返回 `401` 或 `403`，拒绝已停用账号继续访问。
- **根因分析与验证要点**：
  - 纯无状态 JWT 若只校验签名与 `exp` 过期时间，不检查 Redis 黑名单或实时用户状态，会导致“已被停用/离职员工在 Token 过期前仍可访问后台”的安全隐患。
  - 在 `tests/api/test_user.py` 中已将该状态迁移链路沉淀为永久自动化回归用例，并联合 MySQL 核验 `sys_user.status = '1'`。

---

## BUG-P1-003（幂等性与数据一致性）：弱网重试导致重复创建请求校验

- **严重程度**：Major（一般） ｜ **优先级**：P1
- **状态**：已通过幂等键 (`X-Idempotency-Key`) + 用户名唯一索引双重验证
- **验证证据**：
  - 在 `tests/api/test_user.py::test_create_user_idempotency` 中使用相同 `X-Idempotency-Key` 连续发送两次新增请求，校验第二次请求返回幂等拦截码且 MySQL `SELECT COUNT(*) FROM sys_user WHERE user_name = ...` 严格等于 `1`。
