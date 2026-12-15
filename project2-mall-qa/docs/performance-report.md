# 项目二：电商系统性能测试与瓶颈调优对比报告

- **测试日期**：2026-12-14
- **测试工具**：Locust 2.48.0（附 JMeter 5.6 参考脚本 `perf/mall_baseline.jmx`）
- **被测环境**：本地单机 Windows + Docker（MySQL 8.0-debian `:23306` + Redis 7-alpine `:26379`）+ FastAPI/Uvicorn (`http://127.0.0.1:8082`)
- **测试数据量**：商品表 `mall_products` 造数 `4,006` 条（6 条核心业务商品 + 4,000 条压测商品）
- **流量模型（混合 9:1 读写比）**：思考时间 `0.1–0.3s`；权重 `6` 商品列表筛选 (`GET /api/products`)、权重 `3` 商品详情 (`GET /api/products/{id}`)、权重 `1` 直购下单 (`POST /api/orders/direct`)。
- **原始证据文件**：`reports/perf/before_20u.{csv,html}`、`reports/perf/after_{10u,20u,40u}.{csv,html}`

> **诚实口径说明**：所有数据均来自本机单节点可控环境实测，虚拟用户数（VU）不等同于系统生产上限或绝对 QPS，仅用于**相同硬件与数据条件下验证性能瓶颈定位与优化收益**。

---

## 一、底层连接层发现（实测定位与修复）

在压测前基准检查阶段，通过单请求耗时拆解脚本实测发现：
- **优化前**：`pymysql.connect()` 单次 TCP + 认证握手耗时 **`752.6ms`**，SQL 执行本身仅 `0.5ms`，导致单接口延迟高达 ~`888ms`。
- **优化措施**：为 MySQL 容器启用 `--skip-name-resolve`，并在服务层实现线程安全 `LifoQueue` 连接池复用长连接。
- **实测效果**：基础接口响应降至 **10ms 内**，项目二全部 31 条 API+Playwright UI 回归总耗时从 141.97s（仅 API）缩短至 **20.53s**。

---

## 二、核心商品查询优化前后同条件对比（20 VU / 15s）

对比对象：`GET /api/products [list]`（权重 60% 核心读接口）
- **优化前（`slow_query_mode=true`）**：禁用联合索引 + `LOWER(category)` 触发全表扫描与 `SHA2(description)` 外部排序，关闭 Redis 缓存。
- **优化后（`slow_query_mode=false`）**：命中联合索引 `idx_cat_status_price (category, status, price)` + Redis 15s 热点分页缓存（下单/取消时主动失效缓存保证一致性）。

| 指标（20 VU 同条件 15s） | 优化前（无索引 + 无缓存） | 优化后（联合索引 + Redis 缓存） | 变化幅度 |
|---|---|---|---|
| `/api/products` 请求数 | 668 | 779 | +16.6% |
| `/api/products` 平均 RT | 9.23 ms | **3.92 ms** | **-57.5%** |
| `/api/products` P50 延迟 | 9 ms | **4 ms** | **-55.6%** |
| `/api/products` **P95 延迟** | **13 ms** | **7 ms** | **-46.2%** |
| `/api/products` P99 延迟 | 18 ms | **11 ms** | **-38.9%** |
| 混合业务 Aggregated 平均 RT | 9.56 ms | **6.20 ms** | **-35.1%** |
| 混合业务 Aggregated P50 | 8 ms | **4 ms** | **-50.0%** |
| 错误率（Failure %） | 0.00% | 0.00% | 保持 0 异常 |

---

## 三、优化后多级阶梯加压曲线（10 → 20 → 40 VU）

| 阶梯档位 | 总请求数 | 混合吞吐量 (RPS) | Aggregated P50 | Aggregated P95 | `/api/products` P95 | `/api/orders/direct` P95 | 错误率 |
|---|---|---|---|---|---|---|---|
| **10 VU (12s)** | 529 | 49.07 req/s | 4 ms | 28 ms | 6 ms | 37 ms | 0.00% |
| **20 VU (15s)** | 1,298 | 93.63 req/s | 4 ms | 23 ms | 7 ms | 33 ms | 0.00% |
| **40 VU (15s)** | 2,567 | **187.36 req/s** | 5 ms | 14 ms | 9 ms | 27 ms | 0.00% |

## 四、并发库存一致性专项验证

- 通过 `tests/api/test_mall_api.py::test_concurrent_flash_sale_no_oversell` 对初始库存仅 `5` 件的限量商品发起 `15` 线程瞬时并发抢购；
- 原子乐观锁（`UPDATE mall_products SET stock = stock - %s WHERE id=%s AND stock >= %s`）实测结果：**严格成功 5 单、拦截冲突 10 单、最终库存精确等于 0（0% 超卖）**。
