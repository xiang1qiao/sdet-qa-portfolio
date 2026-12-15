from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import allure
import pytest
from jsonschema import validate

from api_clients.mall_client import MallApiClient, MallDB
from config.settings import mall_settings

PRODUCT_LIST_SCHEMA = {
    "type": "object",
    "required": ["code", "msg", "data"],
    "properties": {
        "code": {"type": "integer", "const": 200},
        "data": {
            "type": "object",
            "required": ["items", "total", "page", "size"],
            "properties": {
                "total": {"type": "integer", "minimum": 0},
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["id", "sku_code", "name", "price", "stock", "status"],
                    },
                },
            },
        },
    },
}


@allure.epic("电商全链路自动化与性能测试")
@allure.feature("API 核心业务与数据一致性回归")
class TestMallApi:
    # --- 1. 登录与鉴权 ---
    @pytest.mark.smoke
    @allure.story("用户登录")
    def test_login_success(self, anon_mall_client: MallApiClient):
        body = anon_mall_client.login(mall_settings.buyer1_user, mall_settings.buyer1_pass).json()
        assert body["code"] == 200
        assert body["data"]["token"]
        assert body["data"]["user"]["username"] == mall_settings.buyer1_user

    @pytest.mark.parametrize(
        "username,password",
        [("buyer1", "wrong_pass"), ("ghost_buyer", "Buyer@123"), ("", "")],
        ids=["wrong_password", "unknown_user", "empty_credentials"],
    )
    @allure.story("登录异常拦截")
    def test_login_invalid_credentials(self, anon_mall_client: MallApiClient, username: str, password: str):
        body = anon_mall_client.login(username, password).json()
        assert body["code"] == 401

    @pytest.mark.smoke
    @allure.story("未登录鉴权拦截")
    @pytest.mark.parametrize("endpoint", ["cart", "orders"])
    def test_protected_endpoints_require_auth(self, anon_mall_client: MallApiClient, endpoint: str):
        body = anon_mall_client.get_cart().json() if endpoint == "cart" else anon_mall_client.list_orders().json()
        assert body["code"] == 401

    # --- 2. 商品查询与契约 ---
    @pytest.mark.smoke
    @allure.story("商品目录契约校验")
    def test_product_list_schema_and_on_sale_only(self, anon_mall_client: MallApiClient):
        body = anon_mall_client.list_products(page=1, size=10).json()
        validate(instance=body, schema=PRODUCT_LIST_SCHEMA)
        assert all(p["status"] == "ON_SALE" for p in body["data"]["items"])

    @pytest.mark.parametrize(
        "params,expected_min",
        [
            ({"category": "electronics"}, 1),
            ({"category": "books"}, 1),
            ({"keyword": "机械键盘"}, 1),
            ({"keyword": "绝对不存在的商品XYZ"}, 0),
        ],
        ids=["cat_electronics", "cat_books", "kw_keyboard", "kw_no_match"],
    )
    @allure.story("商品筛选与搜索")
    def test_product_filters(self, anon_mall_client: MallApiClient, params: dict, expected_min: int):
        body = anon_mall_client.list_products(**params).json()
        assert body["code"] == 200
        if expected_min == 0:
            assert body["data"]["items"] == []
        else:
            assert len(body["data"]["items"]) >= expected_min

    @allure.story("商品详情")
    def test_product_detail_and_not_found(self, anon_mall_client: MallApiClient):
        assert anon_mall_client.get_product(1).json()["code"] == 200
        assert anon_mall_client.get_product(999999).json()["code"] == 404

    # --- 3. 购物车边界与规则 ---
    @pytest.mark.smoke
    @allure.story("购物车增删改与金额精度")
    def test_cart_crud_and_total_precision(self, buyer1_client: MallApiClient, clean_buyer1_cart):
        # 加购单价 399.50 的机械键盘 2 件 + 单价 89.90 的图书 1 件 => 888.90
        assert buyer1_client.add_to_cart(2, 2).json()["code"] == 200
        assert buyer1_client.add_to_cart(4, 1).json()["code"] == 200
        cart = buyer1_client.get_cart().json()["data"]
        assert len(cart["items"]) == 2
        assert cart["total_amount"] == pytest.approx(888.90, abs=1e-6)

        # 修改数量为 3 件键盘 => 3*399.50 + 89.90 = 1288.40
        assert buyer1_client.update_cart(2, 3).json()["code"] == 200
        cart2 = buyer1_client.get_cart().json()["data"]
        assert cart2["total_amount"] == pytest.approx(1288.40, abs=1e-6)

        # 删除图书
        assert buyer1_client.remove_cart(4).json()["code"] == 200
        cart3 = buyer1_client.get_cart().json()["data"]
        assert len(cart3["items"]) == 1

    @pytest.mark.parametrize("qty", [0, -1, 100], ids=["qty_zero", "qty_negative", "qty_over_limit"])
    @allure.story("购物车数量边界拦截")
    def test_cart_quantity_boundaries(self, buyer1_client: MallApiClient, clean_buyer1_cart, qty: int):
        assert buyer1_client.add_to_cart(2, qty).json()["code"] == 400

    @allure.story("购物车异常规则")
    def test_cart_off_sale_and_exceed_stock(self, buyer1_client: MallApiClient, clean_buyer1_cart):
        # 商品 6 为下架商品
        assert buyer1_client.add_to_cart(6, 1).json()["code"] == 400
        # 商品 5 库存仅 5 件，加购 6 件必须拒绝
        assert buyer1_client.add_to_cart(5, 6).json()["code"] == 400
        # 不存在的商品
        assert buyer1_client.add_to_cart(999999, 1).json()["code"] == 404

    # --- 4. 订单全链路、SQL 核验、状态机与幂等 ---
    @pytest.mark.smoke
    @allure.story("下单与库存 DB 强一致性")
    def test_order_create_pay_and_db_consistency(
        self, buyer1_client: MallApiClient, mall_db: MallDB, clean_buyer1_cart, restore_product_stocks
    ):
        before_stock = mall_db.query_one("SELECT stock FROM mall_products WHERE id=2")["stock"]
        assert buyer1_client.add_to_cart(2, 2).json()["code"] == 200

        idem = f"api-ord-{uuid.uuid4().hex}"
        order_resp = buyer1_client.create_order(idempotency_key=idem).json()
        assert order_resp["code"] == 200
        order_no = order_resp["data"]["order_no"]
        assert order_resp["data"]["total_amount"] == pytest.approx(799.00, abs=1e-6)

        # DB 核验库存扣减与订单落库
        after_stock = mall_db.query_one("SELECT stock FROM mall_products WHERE id=2")["stock"]
        assert after_stock == before_stock - 2
        order_row = mall_db.query_one("SELECT * FROM mall_orders WHERE order_no=%s", (order_no,))
        assert order_row is not None and order_row["status"] == "PENDING_PAY"
        # 下单后购物车应清空
        assert buyer1_client.get_cart().json()["data"]["items"] == []

        # 模拟支付成功 -> 状态变 PAID
        assert buyer1_client.pay_order(order_no).json()["code"] == 200
        assert mall_db.query_one("SELECT status FROM mall_orders WHERE order_no=%s", (order_no,))["status"] == "PAID"

        # 状态机非法流转校验：已支付订单不能重复支付，也不能取消
        assert buyer1_client.pay_order(order_no).json()["code"] == 400
        assert buyer1_client.cancel_order(order_no).json()["code"] == 400

    @pytest.mark.smoke
    @allure.story("取消订单与库存精准回滚")
    def test_order_cancel_rolls_back_stock(
        self, buyer1_client: MallApiClient, mall_db: MallDB, clean_buyer1_cart, restore_product_stocks
    ):
        before_stock = mall_db.query_one("SELECT stock FROM mall_products WHERE id=3")["stock"]
        assert buyer1_client.add_to_cart(3, 3).json()["code"] == 200
        order_no = buyer1_client.create_order().json()["data"]["order_no"]
        assert mall_db.query_one("SELECT stock FROM mall_products WHERE id=3")["stock"] == before_stock - 3

        assert buyer1_client.cancel_order(order_no).json()["code"] == 200
        assert mall_db.query_one("SELECT status FROM mall_orders WHERE order_no=%s", (order_no,))["status"] == "CANCELLED"
        assert mall_db.query_one("SELECT stock FROM mall_products WHERE id=3")["stock"] == before_stock

        # 已取消订单不可再次支付或重复取消
        assert buyer1_client.pay_order(order_no).json()["code"] == 400
        assert buyer1_client.cancel_order(order_no).json()["code"] == 400

    @allure.story("空购物车下单拦截")
    def test_empty_cart_checkout_rejected(self, buyer1_client: MallApiClient, clean_buyer1_cart):
        assert buyer1_client.create_order().json()["code"] == 400

    @allure.story("幂等防重提交")
    def test_order_idempotency_prevents_duplicate_orders(
        self, buyer1_client: MallApiClient, mall_db: MallDB, clean_buyer1_cart, restore_product_stocks
    ):
        idem = f"idem-order-{uuid.uuid4().hex}"
        assert buyer1_client.add_to_cart(4, 1).json()["code"] == 200
        first = buyer1_client.create_order(idempotency_key=idem).json()
        assert first["code"] == 200

        # 即使购物车再次有商品，携带同一幂等键依然拦截
        assert buyer1_client.add_to_cart(4, 1).json()["code"] == 200
        second = buyer1_client.create_order(idempotency_key=idem).json()
        assert second["code"] == 409

        cnt = mall_db.query_one("SELECT COUNT(*) AS cnt FROM mall_orders WHERE idempotency_key=%s", (idem,))["cnt"]
        assert cnt == 1

    @allure.story("越权保护：禁止操作他人订单")
    def test_cannot_pay_or_cancel_others_order(
        self, buyer1_client: MallApiClient, buyer2_client: MallApiClient, clean_buyer1_cart, restore_product_stocks
    ):
        assert buyer1_client.add_to_cart(4, 1).json()["code"] == 200
        order_no = buyer1_client.create_order().json()["data"]["order_no"]
        assert buyer2_client.pay_order(order_no).json()["code"] == 404
        assert buyer2_client.cancel_order(order_no).json()["code"] == 404

    @pytest.mark.smoke
    @allure.story("高并发防超卖验证（原子乐观锁）")
    def test_concurrent_flash_sale_no_oversell(
        self, buyer1_client: MallApiClient, mall_db: MallDB, restore_product_stocks
    ):
        """商品 5 仅设 5 件库存，发起 15 并发抢购请求：验证严格只成功 5 单且库存归零不出现负库存。"""
        buyer1_client.set_debug_config(safe_stock_lock=True)
        mall_db.execute("UPDATE mall_products SET stock=5 WHERE id=5")
        token = buyer1_client.session.headers["Authorization"].split(" ", 1)[1]

        def _buy(_: int) -> int:
            c = MallApiClient(mall_settings.base_url, token=token)
            return c.direct_order(product_id=5, quantity=1).json()["code"]

        with ThreadPoolExecutor(max_workers=15) as pool:
            codes = list(pool.map(_buy, range(15)))

        success_cnt = codes.count(200)
        conflict_cnt = codes.count(409)
        final_stock = mall_db.query_one("SELECT stock FROM mall_products WHERE id=5")["stock"]

        assert success_cnt == 5, f"预期严格成功 5 单，实际成功 {success_cnt}，返回码分布: {codes}"
        assert conflict_cnt == 10
        assert final_stock == 0, f"严禁超卖负库存，当前库存: {final_stock}"
