from __future__ import annotations

import uuid

import allure
import pytest

from clients.ruoyi_client import RuoYiApiClient
from config.settings import settings
from utils.db_client import MySQLClient
from utils.helpers import USER_LIST_SCHEMA, assert_schema, load_yaml

INVALID_USERS = load_yaml("user_cases.yaml")["invalid_user_payloads"]


@allure.epic("企业权限管理系统 (RuoYi RBAC)")
@allure.feature("用户管理与数据库一致性")
class TestUserManagement:
    @pytest.mark.smoke
    @allure.story("用户 CRUD 与 DB 一致性")
    @allure.title("TC-USER-001: 新增用户并校验 MySQL sys_user / sys_user_role 落库与密码加密")
    def test_create_user_and_verify_db(self, user_factory, db: MySQLClient):
        created = user_factory(roleIds=[2, 3])
        uid = created["userId"]

        row = db.query_one("SELECT * FROM sys_user WHERE user_id=%s", (uid,))
        assert row is not None
        assert row["user_name"] == created["userName"]
        assert row["nick_name"] == created["nickName"]
        assert row["status"] == "0"
        assert row["del_flag"] == "0"
        assert row["password_hash"] != created["password"], "密码严禁明文落库"
        assert row["password_hash"].startswith("pbkdf2_sha256$")

        role_rows = db.query_all("SELECT role_id FROM sys_user_role WHERE user_id=%s ORDER BY role_id", (uid,))
        assert [r["role_id"] for r in role_rows] == [2, 3]

    @allure.story("唯一性校验")
    @allure.title("TC-USER-002: 重复用户名新增被拒绝且数据库无重复行")
    def test_duplicate_username_rejected(self, admin_client: RuoYiApiClient, user_factory, db: MySQLClient):
        created = user_factory()
        dup_resp = admin_client.create_user(
            {
                "userName": created["userName"],
                "nickName": "重复账号",
                "password": "Password123",
            }
        ).json()
        assert dup_resp["code"] == 500
        cnt = db.query_one("SELECT COUNT(*) AS cnt FROM sys_user WHERE user_name=%s", (created["userName"],))["cnt"]
        assert cnt == 1

    @pytest.mark.parametrize("case", INVALID_USERS, ids=[c["case_id"] for c in INVALID_USERS])
    @allure.story("参数等价类与边界值")
    def test_invalid_user_payloads(self, admin_client: RuoYiApiClient, case: dict):
        allure.dynamic.title(f"{case['case_id']}: {case['title']}")
        payload = {k: v for k, v in case.items() if k not in ("case_id", "title", "expected_code")}
        body = admin_client.create_user(payload).json()
        assert body["code"] == case["expected_code"]

    @allure.story("边界值正向")
    @allure.title("TC-USER-003/004-OK: 用户名合法边界长度 2 位与 30 位允许创建")
    @pytest.mark.parametrize("length", [2, 30])
    def test_username_valid_boundaries(self, user_factory, length: int):
        raw = f"u{uuid.uuid4().hex}"[:length]
        created = user_factory(userName=raw)
        assert created["userName"] == raw

    @allure.story("防重复提交幂等性")
    @allure.title("TC-USER-008: 相同 X-Idempotency-Key 重复提交新增用户触发 409 幂等拦截")
    def test_create_user_idempotency(self, admin_client: RuoYiApiClient, db: MySQLClient):
        idem_key = f"idem-{uuid.uuid4().hex}"
        uname = f"qa_idem_{uuid.uuid4().hex[:8]}"
        payload = {"userName": uname, "nickName": "幂等测试", "password": "Password123"}
        first = admin_client.create_user(payload, idempotency_key=idem_key).json()
        second = admin_client.create_user(payload, idempotency_key=idem_key).json()
        try:
            assert first["code"] == 200
            assert second["code"] == 409
            cnt = db.query_one("SELECT COUNT(*) AS cnt FROM sys_user WHERE user_name=%s", (uname,))["cnt"]
            assert cnt == 1
        finally:
            if first.get("data", {}).get("userId"):
                db.execute("DELETE FROM sys_user WHERE user_id=%s", (first["data"]["userId"],))

    @pytest.mark.smoke
    @allure.story("分页查询与契约校验")
    @allure.title("TC-USER-009: 用户列表分页、Schema 校验及总数与 DB 一致性")
    def test_list_users_schema_and_db_count(self, admin_client: RuoYiApiClient, db: MySQLClient):
        body = admin_client.list_users(pageNum=1, pageSize=5).json()
        assert_schema(body, USER_LIST_SCHEMA)
        assert len(body["rows"]) <= 5
        db_total = db.query_one("SELECT COUNT(*) AS cnt FROM sys_user WHERE del_flag='0'")["cnt"]
        assert body["total"] == db_total

    @allure.story("筛选与越界分页")
    @allure.title("TC-USER-010/011: 按用户名模糊筛选与超大页码返回空列表")
    def test_list_users_filter_and_overflow_page(self, admin_client: RuoYiApiClient, user_factory):
        created = user_factory()
        filtered = admin_client.list_users(userName=created["userName"], status="0").json()
        assert filtered["code"] == 200
        assert filtered["total"] == 1
        assert filtered["rows"][0]["user_name"] == created["userName"]

        overflow = admin_client.list_users(pageNum=9999, pageSize=10).json()
        assert overflow["code"] == 200
        assert overflow["rows"] == []

    @allure.story("详情与编辑")
    @allure.title("TC-USER-012/013/014: 查询用户详情、查询不存在用户 404 及更新信息落库验证")
    def test_get_and_update_user(self, admin_client: RuoYiApiClient, user_factory, db: MySQLClient):
        created = user_factory(roleIds=[3])
        uid = created["userId"]

        detail = admin_client.get_user(uid).json()
        assert detail["code"] == 200
        assert "password_hash" not in detail["data"], "接口不得泄露密码哈希"
        assert detail["data"]["roleIds"] == [3]

        missing = admin_client.get_user(999999).json()
        assert missing["code"] == 404

        upd = admin_client.update_user(
            {"userId": uid, "nickName": "更新后昵称", "phonenumber": "13911112222", "roleIds": [2]}
        ).json()
        assert upd["code"] == 200

        row = db.query_one("SELECT nick_name, phonenumber FROM sys_user WHERE user_id=%s", (uid,))
        assert row["nick_name"] == "更新后昵称"
        assert row["phonenumber"] == "13911112222"
        roles = [r["role_id"] for r in db.query_all("SELECT role_id FROM sys_user_role WHERE user_id=%s", (uid,))]
        assert roles == [2]

    @allure.story("状态迁移与实时会话失效")
    @allure.title("TC-USER-015/016: 停用用户使已有 Token 立即失效并禁止登录，重新启用后恢复")
    def test_user_status_transition_and_token_revocation(self, admin_client: RuoYiApiClient, user_factory, db: MySQLClient):
        created = user_factory()
        uid = created["userId"]
        temp_anon = RuoYiApiClient(base_url=settings.base_url)

        login_ok = temp_anon.login(created["userName"], created["password"]).json()
        assert login_ok["code"] == 200
        user_session = RuoYiApiClient(base_url=settings.base_url, token=login_ok["token"])
        assert user_session.get_info().json()["code"] == 200

        # 停用用户
        assert admin_client.change_user_status(uid, "1").json()["code"] == 200
        assert db.query_one("SELECT status FROM sys_user WHERE user_id=%s", (uid,))["status"] == "1"
        assert user_session.get_info().json()["code"] == 401, "账号停用后旧 Token 必须立即失效"
        assert temp_anon.login(created["userName"], created["password"]).json()["code"] == 500

        # 重新启用
        assert admin_client.change_user_status(uid, "0").json()["code"] == 200
        assert temp_anon.login(created["userName"], created["password"]).json()["code"] == 200

    @allure.story("逻辑删除与超管保护")
    @allure.title("TC-USER-017/018/019: 禁止停用/删除超级管理员，普通用户逻辑删除标记 del_flag='2'")
    def test_delete_user_and_superadmin_protection(self, admin_client: RuoYiApiClient, user_factory, db: MySQLClient):
        assert admin_client.change_user_status(1, "1").json()["code"] == 500
        assert admin_client.delete_user(1).json()["code"] == 500

        created = user_factory()
        uid = created["userId"]
        assert admin_client.delete_user(uid).json()["code"] == 200
        row = db.query_one("SELECT del_flag FROM sys_user WHERE user_id=%s", (uid,))
        assert row["del_flag"] == "2"
        assert admin_client.get_user(uid).json()["code"] == 404
