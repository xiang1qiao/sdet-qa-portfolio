from __future__ import annotations

import os
from pathlib import Path
from typing import Generator

import allure
import pytest
from playwright.sync_api import BrowserContext, Page

from api_clients.mall_client import MallApiClient, MallDB
from config.settings import mall_settings


@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args: dict) -> dict:
    """优先复用本机已缓存的 Playwright Chromium 二进制，避免因小版本差异重复下载大体积浏览器。"""
    args = dict(browser_type_launch_args)
    if not args.get("executable_path"):
        local_app = os.getenv("LOCALAPPDATA")
        if local_app:
            cache_root = Path(local_app) / "ms-playwright"
            candidates = sorted(cache_root.glob("chromium-*/chrome-win64/chrome.exe"), reverse=True)
            if candidates:
                args["executable_path"] = str(candidates[0])
    return args


def _get_token(username: str, password: str) -> str:
    client = MallApiClient(mall_settings.base_url)
    resp = client.login(username, password)
    body = resp.json()
    assert body["code"] == 200, f"登录失败: {body}"
    return body["data"]["token"]


@pytest.fixture(scope="session")
def mall_db() -> MallDB:
    return MallDB(
        host=mall_settings.db_host,
        port=mall_settings.db_port,
        user=mall_settings.db_user,
        password=mall_settings.db_password,
        database=mall_settings.db_name,
    )


@pytest.fixture(scope="session")
def buyer1_client() -> MallApiClient:
    return MallApiClient(
        mall_settings.base_url,
        token=_get_token(mall_settings.buyer1_user, mall_settings.buyer1_pass),
    )


@pytest.fixture(scope="session")
def buyer2_client() -> MallApiClient:
    return MallApiClient(
        mall_settings.base_url,
        token=_get_token(mall_settings.buyer2_user, mall_settings.buyer2_pass),
    )


@pytest.fixture(scope="function")
def anon_mall_client() -> MallApiClient:
    return MallApiClient(mall_settings.base_url)


@pytest.fixture(scope="function")
def clean_buyer1_cart(mall_db: MallDB) -> Generator[None, None, None]:
    """每个用例前后清空 buyer1 购物车，保证零脏数据污染。"""
    mall_db.execute("DELETE FROM mall_cart_items WHERE user_id=1")
    yield
    mall_db.execute("DELETE FROM mall_cart_items WHERE user_id=1")


@pytest.fixture(scope="function")
def restore_product_stocks(mall_db: MallDB) -> Generator[None, None, None]:
    """恢复核心测试商品初始库存，防止反复回归耗尽库存。"""
    yield
    mall_db.execute("UPDATE mall_products SET stock=100, status='ON_SALE' WHERE id=1")
    mall_db.execute("UPDATE mall_products SET stock=50, status='ON_SALE' WHERE id=2")
    mall_db.execute("UPDATE mall_products SET stock=80, status='ON_SALE' WHERE id=3")
    mall_db.execute("UPDATE mall_products SET stock=200, status='ON_SALE' WHERE id=4")
    mall_db.execute("UPDATE mall_products SET stock=5, status='ON_SALE' WHERE id=5")


@pytest.hookimpl(tryfirst=True, hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    setattr(item, f"rep_{rep.when}", rep)


@pytest.fixture(scope="function")
def ui_page(request, browser) -> Generator[Page, None, None]:
    """独立 BrowserContext + 自动开启 Playwright Trace；用例失败时自动挂载截图与 Trace 到 Allure。"""
    context: BrowserContext = browser.new_context(viewport={"width": 1366, "height": 860})
    context.tracing.start(screenshots=True, snapshots=True, sources=True)
    page = context.new_page()
    yield page

    failed = hasattr(request.node, "rep_call") and request.node.rep_call.failed
    trace_dir = Path("reports/traces")
    trace_dir.mkdir(parents=True, exist_ok=True)
    if failed:
        png = page.screenshot(full_page=True)
        allure.attach(png, name="failure_screenshot", attachment_type=allure.attachment_type.PNG)
        trace_path = trace_dir / f"{request.node.name}.zip"
        context.tracing.stop(path=str(trace_path))
        allure.attach.file(str(trace_path), name="playwright_trace.zip", attachment_type=allure.attachment_type.ZIP)
    else:
        context.tracing.stop()
    context.close()
