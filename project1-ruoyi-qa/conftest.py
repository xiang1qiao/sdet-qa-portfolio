from __future__ import annotations

import uuid
from typing import Any, Callable, Generator

import pytest

from clients.ruoyi_client import RuoYiApiClient
from config.settings import settings
from utils.db_client import MySQLClient


def _login_and_get_token(username: str, password: str) -> str:
    client = RuoYiApiClient(base_url=settings.base_url, timeout=settings.timeout)
    resp = client.login(username, password)
    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == 200 and body.get("token"), f"登录失败: {body}"
    return body["token"]


@pytest.fixture(scope="session")
def db() -> MySQLClient:
    return MySQLClient(
        host=settings.db_host,
        port=settings.db_port,
        user=settings.db_user,
        password=settings.db_password,
        database=settings.db_name,
    )


@pytest.fixture(scope="session")
def admin_client() -> RuoYiApiClient:
    token = _login_and_get_token(settings.admin_user, settings.admin_pass)
    return RuoYiApiClient(base_url=settings.base_url, token=token, timeout=settings.timeout)


@pytest.fixture(scope="session")
def viewer_client() -> RuoYiApiClient:
    token = _login_and_get_token(settings.viewer_user, settings.viewer_pass)
    return RuoYiApiClient(base_url=settings.base_url, token=token, timeout=settings.timeout)


@pytest.fixture(scope="session")
def common_client() -> RuoYiApiClient:
    token = _login_and_get_token(settings.common_user, settings.common_pass)
    return RuoYiApiClient(base_url=settings.base_url, token=token, timeout=settings.timeout)


@pytest.fixture(scope="function")
def anon_client() -> RuoYiApiClient:
    return RuoYiApiClient(base_url=settings.base_url, token=None, timeout=settings.timeout)


@pytest.fixture(scope="function")
def user_factory(
    admin_client: RuoYiApiClient, db: MySQLClient
) -> Generator[Callable[..., dict[str, Any]], None, None]:
    """function 级测试用户工厂：动态创建带唯一后缀的用户，用例结束后无论成败自动物理清理脏数据。"""
    created_ids: list[int] = []

    def _create(**overrides: Any) -> dict[str, Any]:
        suffix = uuid.uuid4().hex[:8]
        payload = {
            "userName": f"qa_u_{suffix}",
            "nickName": f"测试用户_{suffix}",
            "password": "QaUser@123",
            "email": f"qa_{suffix}@test.local",
            "phonenumber": f"138{int(suffix[:6], 16) % 100000000:08d}",
            "deptId": 102,
            "status": "0",
            "roleIds": [3],
            "remark": "automated test user",
        }
        payload.update(overrides)
        resp = admin_client.create_user(payload)
        body = resp.json()
        assert body["code"] == 200, f"前置创建测试用户失败: {body}"
        uid = body["data"]["userId"]
        created_ids.append(uid)
        return {"userId": uid, **payload}

    yield _create

    for uid in reversed(created_ids):
        db.execute("DELETE FROM sys_user_role WHERE user_id=%s", (uid,))
        db.execute("DELETE FROM sys_user WHERE user_id=%s", (uid,))


@pytest.fixture(scope="function")
def role_factory(
    admin_client: RuoYiApiClient, db: MySQLClient
) -> Generator[Callable[..., dict[str, Any]], None, None]:
    """function 级测试角色工厂：自动创建并在 teardown 清理。"""
    created_ids: list[int] = []

    def _create(**overrides: Any) -> dict[str, Any]:
        suffix = uuid.uuid4().hex[:8]
        payload = {
            "roleName": f"测试角色_{suffix}",
            "roleKey": f"qa_role_{suffix}",
            "roleSort": 20,
            "permissions": ["system:user:list"],
            "status": "0",
            "remark": "automated test role",
        }
        payload.update(overrides)
        resp = admin_client.create_role(payload)
        body = resp.json()
        assert body["code"] == 200, f"前置创建测试角色失败: {body}"
        rid = body["data"]["roleId"]
        created_ids.append(rid)
        return {"roleId": rid, **payload}

    yield _create

    for rid in reversed(created_ids):
        db.execute("DELETE FROM sys_user_role WHERE role_id=%s", (rid,))
        db.execute("DELETE FROM sys_role WHERE role_id=%s", (rid,))
