from __future__ import annotations

from playwright.sync_api import Locator, Page, expect


class BasePage:
    """POM 基类：统一封装导航、语义化定位器与 Web-First 断言，彻底杜绝 time.sleep。"""

    def __init__(self, page: Page, base_url: str) -> None:
        self.page = page
        self.base_url = base_url.rstrip("/")

    def open(self, path: str = "/") -> None:
        self.page.goto(f"{self.base_url}/{path.lstrip('/')}", wait_until="networkidle")

    @property
    def toast(self) -> Locator:
        return self.page.get_by_test_id("toast-msg")

    def expect_toast_contains(self, text: str) -> None:
        expect(self.toast).to_be_visible(timeout=5000)
        expect(self.toast).to_contain_text(text, timeout=5000)
