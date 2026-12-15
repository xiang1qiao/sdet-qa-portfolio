# 03｜MySQL 数据库、Linux 命令、抓包与缺陷定位八股（速背版）

> **背诵定位**：测试/测开必考实操题区。几乎每场面试都会让你**现场写 1–2 条 SQL**、问 **Linux 查日志/查端口命令**、问 **怎么判断是前端 Bug 还是后端 Bug**。

---

## 一、MySQL 高频八股与必考 SQL

### 1. 事务 ACID 与 4 种隔离级别（必背）
- **ACID**：
  - **A 原子性（Atomicity）**：事务内操作要么全成功要么全回滚（靠 `undo log` 实现）。
  - **C 一致性（Consistency）**：事务前后业务约束守恒（如转账总金额不变、下单库存与订单一致）。
  - **I 隔离性（Isolation）**：并发事务互不干扰（靠锁 + MVCC 实现）。
  - **D 持久性（Durability）**：提交后修改永久落盘，宕机不丢（靠 `redo log` 实现）。
- **并发问题与 4 级隔离**：
  | 隔离级别 | 脏读（读到未提交） | 不可重复读（同事务两次读值变了） | 幻读（同事务两次读行数变了） |
  |---|---|---|---|
  | Read Uncommitted | 会 | 会 | 会 |
  | Read Committed（Oracle 默认） | 不会 | 会 | 会 |
  | **Repeatable Read（MySQL InnoDB 默认）** | 不会 | 不会 | 快照读靠 MVCC 避免，当前读靠 **Next-Key Lock（临键锁）** 避免 |
  | Serializable | 不会 | 不会 | 不会（串行性能最差） |

### 2. 索引原理、最左前缀与慢查询排查（测开 & 性能必考）
- **为什么 InnoDB 用 B+ 树？**
  - 树矮胖（通常 3 层存千万级数据），磁盘 I/O 极少；
  - 所有数据存在叶子节点，且叶子节点有**双向链表**，范围查询（`BETWEEN`、`ORDER BY`）极快。
- **聚簇索引 vs 二级索引**：主键索引叶子存整行数据；普通索引叶子存主键值，查非索引列需**回表**（覆盖索引可免回表）。
- **联合索引 `(a, b, c)` 最左前缀原则**：
  - 走索引：`WHERE a=?`、`WHERE a=? AND b=?`、`WHERE a=? AND b=? AND c=?`
  - 部分走：`WHERE a=? AND b>10 AND c=?`（`c` 失效，范围查询后列无法用索引有序性）
  - **索引失效经典坑**：破坏最左前缀（跳过 `a` 直接查 `b`）、在索引列上做函数/计算（`WHERE YEAR(created_at)=2026`）、隐式类型转换（字符串列传数字）、`LIKE '%abc'` 前导模糊、`OR` 两侧有一边无索引。
- **`EXPLAIN` 关键字段怎么看？**
  - `type`（访问类型，性能从好到差）：`const` > `eq_ref` > `ref` > `range` > `index` > **`ALL`（全表扫描，重点优化！）**
  - `key`：实际用到的索引（`NULL` 说明没走索引）。
  - `rows`：预计扫描行数。
  - `Extra`：出现 `Using filesort`（外部排序）或 `Using temporary`（临时表）通常是慢查询信号；`Using index` 代表走了覆盖索引，最优。

### 3. 乐观锁 vs 悲观锁（电商扣库存必考，对应项目二）
- **悲观锁**：假设一定会冲突，先加锁再操作（`SELECT ... FOR UPDATE` 行锁，高并发容易锁等待甚至死锁）。
- **乐观锁**：假设冲突少，更新时带条件校验（`UPDATE products SET stock = stock - :qty WHERE id = :id AND stock >= :qty` 或带 `version = :old_version`），通过检查 `affected_rows == 1` 判断是否成功，无长锁阻塞，并发性能好。

### 4. 面试现场手写 SQL 10 大经典模板（直接背结构）
```sql
-- 1. 聚合 + 分组过滤（WHERE 过滤分组前行，HAVING 过滤分组后结果）
SELECT user_id, COUNT(*) AS order_cnt, SUM(total_amount) AS total_spent
FROM orders
WHERE status = 'PAID'
GROUP BY user_id
HAVING COUNT(*) >= 3
ORDER BY total_spent DESC
LIMIT 10;

-- 2. LEFT JOIN 找“从未下过单的用户”（高频！）
SELECT u.id, u.username
FROM users u
LEFT JOIN orders o ON u.id = o.user_id
WHERE o.id IS NULL;

-- 3. 查重复数据（如重复邮箱/手机号）
SELECT email, COUNT(*) AS cnt
FROM users
GROUP BY email
HAVING cnt > 1;

-- 4. 窗口函数：按分类取价格 Top 3 商品（MySQL 8+ 必会！）
SELECT category, name, price
FROM (
    SELECT category, name, price,
           DENSE_RANK() OVER (PARTITION BY category ORDER BY price DESC) AS rn
    FROM products
) t
WHERE t.rn <= 3;

-- 5. SQL 执行顺序（高频理论题）
-- FROM -> JOIN -> WHERE -> GROUP BY -> HAVING -> SELECT -> DISTINCT -> ORDER BY -> LIMIT
```

---

## 二、Linux 高频命令速查（测试查日志 & 排错必背）

### 1. 日志排查（最高频）
```bash
# 实时滚动查看日志并高亮过滤错误
tail -f app.log | grep --color=auto -E "ERROR|Exception"

# 查关键字及其前后各 10 行上下文（定位堆栈神器）
grep -n -C 10 "NullPointerException" app.log

# 查指定时间段日志（如 14:00 到 14:05）
sed -n '/2026-12-14 14:00:/,/2026-12-14 14:05:/p' app.log

# 统计接口访问 Top 10 IP 或状态码分布（awk + sort + uniq 经典组合）
awk '{print $1}' access.log | sort | uniq -c | sort -nr | head -n 10

# 查看大文件不卡死（支持 /keyword 搜索，n 下一个，Shift+G 跳末尾）
less app.log
```

### 2. 进程、端口、系统资源排查
```bash
# 查进程与 PID
ps -ef | grep java

# 查端口被谁占用（如 8080）
ss -tulpn | grep 8080      # 或 netstat -anp | grep 8080 / lsof -i:8080

# 实时看 CPU / 内存 / 负载（按 P 按 CPU 排，按 M 按内存排）
top

# 查内存与磁盘剩余（排错常见：磁盘满了导致日志写不进、服务报错）
free -h
df -h
du -sh * | sort -hr | head -n 10

# 强制结束卡死进程（先 15 优雅停，不行再 9 强杀）
kill -15 <PID>
kill -9 <PID>

# 权限修改（755 = rwxr-xr-x，所有者读写执行，组和其他读执行）
chmod 755 run_tests.sh
```

---

## 三、抓包与缺陷定位标准 SOP（面试必考！）

### 1. 如何快速判断一个 Bug 是前端问题还是后端问题？（送分题，必须答得滴水不漏）
**标准排查 4 步走（DevTools Network / Charles / Fiddler）**：
1. **先看有没有发请求**：点击按钮后 Network 里压根没请求发出，或 Console 报 JS 错（`TypeError` / 渲染异常） → **前端问题**。
2. **再看请求体（Request）**：对比接口文档，如果 URL、方法、Header（Token）、入参字段名/类型/值发错了 → **前端问题**。
3. **再看响应体（Response）**：
   - 请求完全符合接口文档，但服务端返回 `500`、超时、业务码报错、或返回的数据与数据库真实值不符 → **后端问题**（进一步去查服务端日志 + SQL 查库确认具体原因）。
   - 接口返回的 JSON 数据完全正确，但页面没渲染、字段映射错、样式错位、金额少显示两位小数 → **前端问题**。
4. **边界疑难场景**：若涉及缓存不一致（DB 改了但接口返旧值 → 查 Redis）、Nginx 转发 502/504、跨域 CORS 拦截 → 结合抓包 Header、网关配置与服务端日志定界。

### 2. Charles / Fiddler 抓包在测试中的 5 个核心用法
1. **HTTPS 抓包**：安装并信任抓包工具根证书，配置 SSL Proxying 解密 HTTPS 流量。
2. **弱网模拟（Throttle）**：模拟 3G / 高延迟 / 丢包，测试超时提示、loading 态、断网重连及**防重复提交幂等性**。
3. **断点调试（Breakpoint）**：拦截请求篡改参数测后端越权/非法入参（绕过前端校验）；拦截响应篡改返回码（如改成 `500`、余额为 `0`、超长标题）测前端异常态渲染。
4. **Map Local / Map Remote（Mock）**：后端接口还没开发完或第三方支付回调不可控时，把接口映射到本地 JSON 文件或 Mock 服务。
5. **过滤与重发（Repeat / Compose）**：一键并发重发同一笔下单请求，快速手工验证接口幂等与并发超卖。
