"""
项目二：Locust 电商混合业务性能压测脚本
注意：仅允许针对本人本地控制的授权服务 (http://127.0.0.1:8082) 发起负载测试。

业务流量模型（贴近真实电商读多写少 8:2 比例）：
- 权重 6：商品列表分类/搜索查询（验证索引与 Redis 缓存效果）
- 权重 3：商品详情页浏览
- 权重 1：直购下单（验证库存更新与写事务吞吐量）
"""
from __future__ import annotations

import random

from locust import HttpUser, between, task


class MallBuyerUser(HttpUser):
    wait_time = between(0.1, 0.3)

    def on_start(self) -> None:
        resp = self.client.post(
            "/api/auth/login",
            json={"username": "buyer1", "password": "Buyer@123"},
            name="/api/auth/login",
        )
        data = resp.json()
        self.token = data["data"]["token"] if data.get("code") == 200 else ""
        self.headers = {"Authorization": f"Bearer {self.token}"}

    @task(6)
    def browse_product_list(self) -> None:
        cat = random.choice(["electronics", "books", "home"])
        with self.client.get(
            "/api/products",
            params={"category": cat, "page": 1, "size": 12},
            name="/api/products [list]",
            catch_response=True,
        ) as resp:
            if resp.status_code != 200 or resp.json().get("code") != 200:
                resp.failure(f"业务异常: {resp.text[:120]}")

    @task(3)
    def view_product_detail(self) -> None:
        pid = random.choice([1, 2, 3, 4])
        with self.client.get(f"/api/products/{pid}", name="/api/products/{id}", catch_response=True) as resp:
            if resp.status_code != 200 or resp.json().get("code") != 200:
                resp.failure(f"详情失败: {resp.text[:120]}")

    @task(1)
    def place_direct_order(self) -> None:
        # 使用压测商品或大库存商品避免正常基准测试因缺货误报失败
        pid = random.choice([1, 4])
        with self.client.post(
            "/api/orders/direct",
            json={"product_id": pid, "quantity": 1},
            headers=self.headers,
            name="/api/orders/direct",
            catch_response=True,
        ) as resp:
            body = resp.json()
            # 200 下单成功；409 库存耗尽视为预期业务拦截而非服务崩溃
            if resp.status_code != 200 or body.get("code") not in (200, 409):
                resp.failure(f"下单异常: {resp.text[:120]}")
