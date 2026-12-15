from __future__ import annotations

import allure
import pytest
from playwright.sync_api import Page, expect

from api_clients.mall_client import MallApiClient, MallDB
from config.settings import mall_settings
from pages.mall_page import MallStorePage


@allure.epic("电商全链路自动化与性能测试")
@allure.feature("Web UI 核心链路回归 (Playwright + POM)")
class TestMallUi:
    @pytest.mark.smoke
    @allure.story("登录与退出")
    def test_ui_login_and_logout(self, ui_page: Page):
        store = MallStorePage(ui_page, mall_settings.base_url)
        store.open("/")
        store.login(mall_settings.buyer1_user, mall_settings.buyer1_pass)
        store.expect_toast_contains("登录成功")
        store.expect_logged_in(mall_settings.buyer1_user)

        store.logout()
        store.expect_toast_contains("已退出登录")
        expect(ui_page.get_by_test_id("login-btn")).to_be_visible()

    @allure.story("登录失败提示")
    def test_ui_login_wrong_password(self, ui_page: Page):
        store = MallStorePage(ui_page, mall_settings.base_url)
        store.open("/")
        store.login(mall_settings.buyer1_user, "WrongPassword")
        store.expect_toast_contains("用户名或密码错误")

    @allure.story("商品搜索与分类筛选")
    def test_ui_search_and_category_filter(self, ui_page: Page):
        store = MallStorePage(ui_page, mall_settings.base_url)
        store.open("/")
        store.search_products(keyword="机械键盘", category="electronics")
        expect(ui_page.get_by_test_id("product-card-2")).to_be_visible()
        expect(ui_page.get_by_test_id("product-card-4")).to_have_count(0)

        store.search_products(keyword="绝对查不到的关键词999", category="")
        expect(ui_page.get_by_test_id("empty-products")).to_be_visible()

    @allure.story("未登录加购拦截")
    def test_ui_guest_add_to_cart_prompt_login(self, ui_page: Page):
        store = MallStorePage(ui_page, mall_settings.base_url)
        store.open("/")
        store.add_product_to_cart(product_id=2, quantity=1)
        store.expect_toast_contains("请先登录")

    @allure.story("购物车数量递增与删除")
    def test_ui_cart_increment_and_remove(self, ui_page: Page, clean_buyer1_cart):
        store = MallStorePage(ui_page, mall_settings.base_url)
        store.open("/")
        store.login(mall_settings.buyer1_user, mall_settings.buyer1_pass)
        store.expect_logged_in(mall_settings.buyer1_user)

        store.add_product_to_cart(product_id=2, quantity=1)
        expect(ui_page.get_by_test_id("cart-qty-2")).to_have_text("1")
        assert store.get_cart_total_text() == "¥399.50"

        store.increment_cart_item(2)
        expect(ui_page.get_by_test_id("cart-qty-2")).to_have_text("2")
        assert store.get_cart_total_text() == "¥799.00"

        store.remove_cart_item(2)
        expect(ui_page.get_by_test_id("empty-cart")).to_be_visible()

    @pytest.mark.smoke
    @allure.story("端到端完整下单 + 模拟支付 + SQL 落库核验")
    def test_ui_e2e_checkout_pay_and_sql_verify(
        self, ui_page: Page, mall_db: MallDB, clean_buyer1_cart, restore_product_stocks
    ):
        before_stock = mall_db.query_one("SELECT stock FROM mall_products WHERE id=3")["stock"]
        store = MallStorePage(ui_page, mall_settings.base_url)
        store.open("/")
        store.login(mall_settings.buyer1_user, mall_settings.buyer1_pass)
        store.expect_logged_in(mall_settings.buyer1_user)

        store.add_product_to_cart(product_id=3, quantity=2)
        expect(ui_page.get_by_test_id("cart-item-3")).to_be_visible()
        store.checkout()
        store.expect_toast_contains("下单成功")

        order_no = store.latest_order_no()
        store.expect_order_status(order_no, "PENDING_PAY")
        # DB 校验库存精准扣减 2 件
        assert mall_db.query_one("SELECT stock FROM mall_products WHERE id=3")["stock"] == before_stock - 2

        store.pay_order(order_no)
        store.expect_order_status(order_no, "PAID")
        assert mall_db.query_one("SELECT status FROM mall_orders WHERE order_no=%s", (order_no,))["status"] == "PAID"

    @pytest.mark.smoke
    @allure.story("API 造数 + UI 取消订单 + SQL 库存回滚（混合流程）")
    def test_hybrid_api_seed_ui_cancel_and_sql_rollback(
        self, ui_page: Page, buyer1_client: MallApiClient, mall_db: MallDB, clean_buyer1_cart, restore_product_stocks
    ):
        """演示高效混合模式：通过 API 秒级造购物车与待支付订单，通过 UI 完成取消操作，再用 SQL 核验库存回滚。"""
        before_stock = mall_db.query_one("SELECT stock FROM mall_products WHERE id=2")["stock"]
        assert buyer1_client.add_to_cart(2, 2).json()["code"] == 200
        order_no = buyer1_client.create_order().json()["data"]["order_no"]
        assert mall_db.query_one("SELECT stock FROM mall_products WHERE id=2")["stock"] == before_stock - 2

        # 通过浏览器登录态直接校验并取消订单
        store = MallStorePage(ui_page, mall_settings.base_url)
        store.open("/")
        store.login(mall_settings.buyer1_user, mall_settings.buyer1_pass)
        store.expect_order_status(order_no, "PENDING_PAY")

        store.cancel_order(order_no)
        store.expect_toast_contains("回滚库存")
        store.expect_order_status(order_no, "CANCELLED")
        assert mall_db.query_one("SELECT stock FROM mall_products WHERE id=2")["stock"] == before_stock

    @allure.story("UI 超库存加购拦截提示")
    def test_ui_exceed_stock_shows_error_toast(self, ui_page: Page, clean_buyer1_cart):
        store = MallStorePage(ui_page, mall_settings.base_url)
        store.open("/")
        store.login(mall_settings.buyer1_user, mall_settings.buyer1_pass)
        store.expect_logged_in(mall_settings.buyer1_user)

        # 商品 5 仅剩 5 件库存，尝试在 UI 加购 10 件
        store.add_product_to_cart(product_id=5, quantity=10)
        store.expect_toast_contains("库存不足")
