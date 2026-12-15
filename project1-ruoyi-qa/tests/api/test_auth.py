from __future__ import annotations

import time

import allure
import jwt
import pytest

from clients.ruoyi_client import RuoYiApiClient
from config.settings import settings
from utils.helpers import load_yaml

INVALID_LOGINS = load_yaml("login_cases.yaml")["invalid_logins"]


@allure.epic("企业权限管理系统 (RuoYi RBAC)")
@allure.feature("登录与 Token 鉴权模块")
class TestAuth:
    @pytest.mark.smoke
    @allure.story("正向登录")
    @allure.title("TC-AUTH-001: 管理员正确账号密码登录并获取权限信息")
    def test_admin_login_and_get_info(self, anon_client: RuoYiApiClient):
        resp = anon_client.login(settings.admin_user, settings.admin_pass)
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 200
        token = body["token"]
        assert isinstance(token, str) and len(token) > 20

        authed = RuoYiApiClient(base_url=settings.base_url, token=token)
        info = authed.get_info().json()
        assert info["code"] == 200
        assert "admin" in info["roles"]
        assert "*:*:*" in info["permissions"]

    @pytest.mark.smoke
    @allure.story("正向登录")
    @allure.title("TC-AUTH-002: 只读用户正确登录且仅具备只读权限")
    def test_viewer_login_and_permissions(self, viewer_client: RuoYiApiClient):
        info = viewer_client.get_info().json()
        assert info["code"] == 200
        assert "viewer" in info["roles"]
        assert "system:user:list" in info["permissions"]
        assert "system:user:add" not in info["permissions"]

    @pytest.mark.parametrize("case", INVALID_LOGINS, ids=[c["case_id"] for c in INVALID_LOGINS])
    @allure.story("异常与安全登录拦截")
    def test_invalid_login_cases(self, anon_client: RuoYiApiClient, case: dict):
        allure.dynamic.title(f"{case['case_id']}: {case['title']}")
        resp = anon_client.login(case["username"], case["password"])
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == case["expected_code"]
        assert not body.get("token"), "异常登录绝不能签发 Token"

    @pytest.mark.smoke
    @allure.story("Token 鉴权安全")
    @allure.title("TC-AUTH-010: 未携带 Authorization 访问受保护接口返回业务码 401")
    def test_missing_token_rejected(self, anon_client: RuoYiApiClient):
        body = anon_client.get_info().json()
        assert body["code"] == 401

    @allure.story("Token 鉴权安全")
    @allure.title("TC-AUTH-011: 篡改签名的伪造 Token 被拦截返回 401")
    def test_tampered_token_rejected(self, anon_client: RuoYiApiClient):
        fake_client = RuoYiApiClient(base_url=settings.base_url, token="eyJhbGciOiJIUzI1NiJ9.eyJ1aWQiOjF9.tampered_sig")
        body = fake_client.get_info().json()
        assert body["code"] == 401

    @allure.story("Token 鉴权安全")
    @allure.title("TC-AUTH-012: 已过期 JWT Token 访问受保护接口返回 401")
    def test_expired_token_rejected(self):
        expired_token = jwt.encode(
            {"uid": 1, "sub": "admin", "iat": int(time.time()) - 3600, "exp": int(time.time()) - 10},
            settings.jwt_secret,
            algorithm="HS256",
        )
        expired_client = RuoYiApiClient(base_url=settings.base_url, token=expired_token)
        body = expired_client.get_info().json()
        assert body["code"] == 401

    @allure.story("登出黑名单机制")
    @allure.title("TC-AUTH-013: 登出后原 Token 写入 Redis 黑名单立即失效")
    def test_logout_invalidates_token(self, anon_client: RuoYiApiClient):
        login_body = anon_client.login(settings.common_user, settings.common_pass).json()
        assert login_body["code"] == 200
        temp_client = RuoYiApiClient(base_url=settings.base_url, token=login_body["token"])

        assert temp_client.get_info().json()["code"] == 200
        assert temp_client.logout().json()["code"] == 200
        assert temp_client.get_info().json()["code"] == 401, "登出后旧 Token 必须立即失效"
