# 项目二：端到端缺陷定位与根因排查案例

## 案例一：高并发秒杀场景库存超卖复现与乐观锁验证

1. **故障现象**：在本地实验开启 `safe_stock_lock=false`（非原子先读后写）模式下，商品 5 初始库存为 `5`，15 个并发线程同时调用 `POST /api/orders/direct` 抢购，结果成功下单超过 5 笔且 `mall_products.stock` 出现数据错乱。
2. **排查链路**：
   - **抓包/响应日志**：多个并发请求几乎在同一毫秒进入服务端，均返回 `code=200`。
   - **数据库核验**：执行 `SELECT stock FROM mall_products WHERE id=5` 与 `SELECT COUNT(*) FROM mall_order_items WHERE product_id=5`，发现已成交总件数大于初始库存。
   - **代码与锁根因**：`SELECT stock` 与 `UPDATE stock = old - qty` 分成两步且未加行锁或条件校验，导致典型的“丢更新 / 超卖”竞态条件。
3. **修复与回归防线**：
   - 切换为单条原子条件更新 `UPDATE mall_products SET stock = stock - %s WHERE id=%s AND stock >= %s`，根据 `affected_rows == 1` 判断是否抢购成功；
   - 在 `tests/api/test_mall_api.py::test_concurrent_flash_sale_no_oversell` 中固化 15 线程并发抢购回归用例，断言 `成功数 == 5`、`冲突拦截 == 10`、`最终库存 == 0`。

## 案例二：商品列表高延迟慢查询定位与索引+缓存调优

1. **故障现象**：商品表造数至 3,000+ 条后，在 `slow_query_mode=true` 下使用 Locust 20 VU 并发压测 `/api/products`，P95 响应时间飙升且吞吐量受限。
2. **排查链路**：
   - **Locust 聚合指标**：发现 `/api/products [list]` 响应时间明显拉高，而 `/api/products/{id}` 主键点查依然毫秒级。
   - **MySQL `EXPLAIN` 分析**：发现查询语句在索引列使用函数 `LOWER(category)` 且触发全表扫描 (`type=ALL`) 与 `Using filesort`。
3. **优化与同条件复测**：
   - 改为命中联合索引 `idx_cat_status_price (category, status, price)` + 热点分页 Redis 15s 缓存（写下单/取消时主动失效缓存），在相同硬件与并发模型下复测，实测前后对比数据详见 [performance-report.md](file:///e:/test_job/project2-mall-qa/docs/performance-report.md)。
