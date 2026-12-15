from __future__ import annotations

import uuid

import allure
import pytest

from clients.ruoyi_client import RuoYiApiClient
from config.settings import settings
from utils.db_client import MySQLClient
from utils.helpers import ROLE_LIST_SCHEMA, assert_schema


@allure.epic("企业权限管理系统 (RuoYi RBAC)")
@allure.feature("角色管理与 RBAC 越权防护")
class TestRoleAndRbac:
    @pytest.mark.smoke
    @allure.story("角色列表契约")
    @allure.title("TC-ROLE-004: 分页查询角色列表并通过 JSONSchema 契约校验")
    def test_list_roles_schema(self, admin_client: RuoYiApiClient):
        body = admin_client.list_roles(pageNum=1, pageSize=10).json()
        assert_schema(body, ROLE_LIST_SCHEMA)
        assert body["total"] >= 3

    @allure.story("角色 CRUD 与唯一性校验")
    @allure.title("TC-ROLE-001/002/003: 新增角色、重复 roleKey 拦截、空名称拦截")
    def test_create_role_and_validation(self, admin_client: RuoYiApiClient, role_factory, db: MySQLClient):
        created = role_factory(permissions=["system:user:list", "system:role:list"])
        row = db.query_one("SELECT * FROM sys_role WHERE role_id=%s", (created["roleId"],))
        assert row is not None and row["role_key"] == created["roleKey"]

        dup = admin_client.create_role({"roleName": "重复角色", "roleKey": created["roleKey"]}).json()
        assert dup["code"] == 500

        empty = admin_client.create_role({"roleName": "", "roleKey": ""}).json()
        assert empty["code"] == 400

    @allure.story("角色动态授权与停用回收")
    @allure.title("TC-ROLE-005/006: 修改角色权限即时生效，停用角色立即回收接口访问权限")
    def test_role_permission_update_and_disable_revocation(
        self, admin_client: RuoYiApiClient, role_factory, user_factory
    ):
        role = role_factory(permissions=["system:user:list"])
        user = user_factory(roleIds=[role["roleId"]])

        token = RuoYiApiClient(settings.base_url).login(user["userName"], user["password"]).json()["token"]
        u_client = RuoYiApiClient(settings.base_url, token=token)

        # 初始允许查用户列表，禁止查角色列表
        assert u_client.list_users().json()["code"] == 200
        assert u_client.list_roles().json()["code"] == 403

        # 扩容权限：增加 system:role:list
        assert admin_client.update_role(
            {"roleId": role["roleId"], "permissions": ["system:user:list", "system:role:list"]}
        ).json()["code"] == 200
        assert u_client.list_roles().json()["code"] == 200

        # 停用该角色：权限立即被回收
        assert admin_client.change_role_status(role["roleId"], "1").json()["code"] == 200
        assert u_client.list_users().json()["code"] == 403
        assert u_client.list_roles().json()["code"] == 403

    @allure.story("角色删除引用完整性")
    @allure.title("TC-ROLE-007/008/009: 空闲角色可删、已分配用户的角色与超管角色禁止删除")
    def test_delete_role_constraints(self, admin_client: RuoYiApiClient, role_factory, user_factory, db: MySQLClient):
        # 超管角色禁止删除
        assert admin_client.delete_role(1).json()["code"] == 500

        # 已绑定用户的角色禁止删除
        bound_role = role_factory()
        user_factory(roleIds=[bound_role["roleId"]])
        assert admin_client.delete_role(bound_role["roleId"]).json()["code"] == 500

        # 空闲角色允许逻辑删除
        free_role = role_factory()
        assert admin_client.delete_role(free_role["roleId"]).json()["code"] == 200
        row = db.query_one("SELECT del_flag FROM sys_role WHERE role_id=%s", (free_role["roleId"],))
        assert row["del_flag"] == "2"

    @pytest.mark.smoke
    @allure.story("垂直越权安全防护")
    @allure.title("TC-RBAC-010/011/012: 只读角色越权执行增删用户/角色全部返回 403 且 DB 未被篡改")
    def test_vertical_privilege_escalation_blocked_for_viewer(
        self, viewer_client: RuoYiApiClient, user_factory, db: MySQLClient
    ):
        target = user_factory()
        illegal_uname = f"illegal_{uuid.uuid4().hex[:6]}"

        assert viewer_client.create_user(
            {"userName": illegal_uname, "nickName": "越权创建", "password": "Password123"}
        ).json()["code"] == 403
        assert db.query_one("SELECT user_id FROM sys_user WHERE user_name=%s", (illegal_uname,)) is None

        assert viewer_client.delete_user(target["userId"]).json()["code"] == 403
        assert db.query_one("SELECT del_flag FROM sys_user WHERE user_id=%s", (target["userId"],))["del_flag"] == "0"

        assert viewer_client.create_role({"roleName": "越权角色", "roleKey": f"bad_{uuid.uuid4().hex[:6]}"}).json()["code"] == 403

    @pytest.mark.smoke
    @allure.story("垂直越权安全防护")
    @allure.title("TC-RBAC-013: 无后台管理权限的普通员工访问用户列表返回 403")
    def test_common_user_blocked_from_user_list(self, common_client: RuoYiApiClient):
        assert common_client.list_users().json()["code"] == 403
        assert common_client.list_roles().json()["code"] == 403

    @pytest.mark.smoke
    @allure.story("水平越权安全防护")
    @allure.title("TC-RBAC-014: 普通员工 A 尝试修改普通员工 B 资料返回 403 且 B 数据未被篡改")
    def test_horizontal_privilege_escalation_blocked(self, common_client: RuoYiApiClient, db: MySQLClient):
        user_b = db.query_one("SELECT user_id, nick_name FROM sys_user WHERE user_name=%s", (settings.common_b_user,))
        assert user_b is not None

        # 尝试水平越权修改他人昵称
        resp = common_client.update_user({"userId": user_b["user_id"], "nickName": "被越权篡改"}).json()
        assert resp["code"] == 403

        # 尝试查看他人详情同样拒绝
        assert common_client.get_user(user_b["user_id"]).json()["code"] == 403

        # 核验数据库未被修改
        after = db.query_one("SELECT nick_name FROM sys_user WHERE user_id=%s", (user_b["user_id"],))
        assert after["nick_name"] == user_b["nick_name"]

    @allure.story("角色筛选查询")
    @allure.title("TC-RBAC-015: 按角色名称与状态组合筛选角色列表")
    def test_role_list_filters(self, admin_client: RuoYiApiClient):
        body = admin_client.list_roles(roleName="只读", status="0").json()
        assert body["code"] == 200
        assert body["total"] >= 1
        assert all("只读" in r["role_name"] and r["status"] == "0" for r in body["rows"])
