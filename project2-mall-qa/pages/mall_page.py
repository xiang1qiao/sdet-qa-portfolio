from __future__ import annotations

from playwright.sync_api import expect

from pages.base_page import BasePage


class MallStorePage(BasePage):
    """商城首页、搜索、购物车与订单全链路 Page Object。"""

    def login(self, username: str, password: str) -> None:
        self.page.get_by_test_id("login-username").fill(username)
        self.page.get_by_test_id("login-password").fill(password)
        self.page.get_by_test_id("login-btn").click()

    def logout(self) -> None:
        self.page.get_by_test_id("logout-btn").click()

    def expect_logged_in(self, username: str) -> None:
        expect(self.page.get_by_test_id("current-user")).to_contain_text(username)

    def search_products(self, keyword: str = "", category: str = "") -> None:
        self.page.get_by_test_id("search-input").fill(keyword)
        self.page.get_by_test_id("category-select").select_option(category)
        self.page.get_by_test_id("search-btn").click()

    def add_product_to_cart(self, product_id: int, quantity: int = 1) -> None:
        qty_input = self.page.get_by_test_id(f"qty-input-{product_id}")
        expect(qty_input).to_be_visible()
        qty_input.fill(str(quantity))
        self.page.get_by_test_id(f"add-cart-{product_id}").click()

    def increment_cart_item(self, product_id: int) -> None:
        self.page.get_by_test_id(f"cart-inc-{product_id}").click()

    def remove_cart_item(self, product_id: int) -> None:
        self.page.get_by_test_id(f"cart-del-{product_id}").click()

    def get_cart_total_text(self) -> str:
        return self.page.get_by_test_id("cart-total").inner_text().strip()

    def checkout(self) -> None:
        self.page.get_by_test_id("checkout-btn").click()

    def latest_order_no(self) -> str:
        locator = self.page.get_by_test_id("order-no").first
        expect(locator).to_be_visible(timeout=5000)
        return locator.inner_text().strip()

    def pay_order(self, order_no: str) -> None:
        self.page.get_by_test_id(f"pay-order-{order_no}").click()

    def cancel_order(self, order_no: str) -> None:
        self.page.get_by_test_id(f"cancel-order-{order_no}").click()

    def expect_order_status(self, order_no: str, status: str) -> None:
        expect(self.page.get_by_test_id(f"order-status-{order_no}")).to_have_text(status, timeout=5000)
