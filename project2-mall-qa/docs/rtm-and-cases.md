# 项目二：电商核心业务需求追踪矩阵（RTM）与用例设计

| 需求 ID | 业务模块 | 核心业务规则 | 自动化覆盖位置 | 校验维度 |
|---|---|---|---|---|
| REQ-MALL-01 | 认证鉴权 | 账号密码登录、错密拦截、未登录访问购物车/订单返回 401 | `test_mall_api.py` / `test_mall_ui.py` | API 业务码 + UI 登录态 |
| REQ-MALL-02 | 商品浏览 | 仅展示在售商品、支持分类与关键词搜索、契约结构稳定 | `test_mall_api.py` / `test_mall_ui.py` | JSONSchema + UI 列表渲染 |
| REQ-MALL-03 | 购物车规则 | 数量边界 `[1, 99]`、下架禁购、超库存拦截、精确 Decimal 金额汇总 | `test_mall_api.py` / `test_mall_ui.py` | 等价类/边界值 + UI 实时小计 |
| REQ-MALL-04 | 订单状态机 | `PENDING_PAY -> PAID` 与 `PENDING_PAY -> CANCELLED` 合法流转，终态禁逆转 | `test_mall_api.py` / `test_mall_ui.py` | 状态迁移 + MySQL 落库校验 |
| REQ-MALL-05 | 库存一致性 | 下单扣减、取消精准回滚、高并发秒杀乐观锁防超卖（绝无负库存） | `test_mall_api.py` / `test_mall_ui.py` | 多线程并发 + SQL 断言 |
| REQ-MALL-06 | 幂等防重 | 弱网重复点击下单携带同一 `X-Idempotency-Key` 仅生成一笔订单 | `test_mall_api.py` | 409 拦截 + DB `COUNT(*)=1` |
| REQ-MALL-07 | 水平越权防护 | 买家 B 无法支付或取消买家 A 的订单 | `test_mall_api.py` | 双账号隔离 + 404/403 拦截 |
