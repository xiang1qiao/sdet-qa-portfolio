"""
RuoYi-Vue 协议兼容的企业 RBAC 权限管理被测服务（MySQL 8 + Redis 7）

说明：
- 严格复刻 RuoYi-Vue 的核心数据库表结构（sys_user / sys_role / sys_user_role）与统一 JSON 包装响应风格
  （HTTP 200 + 业务 code: 200 / 400 / 401 / 403 / 404 / 500）。
- 如后续需要切换到开源 Java 版 yangzongzhuan/RuoYi-Vue，仅需修改 project1-ruoyi-qa/.env 中的 BASE_URL 与数据库配置。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import queue
import re
import secrets
import time
from contextlib import contextmanager
from typing import Any, Optional

import jwt
import pymysql
import redis
from fastapi import FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

DB_HOST = os.getenv("RUOYI_DB_HOST", "127.0.0.1")
DB_PORT = int(os.getenv("RUOYI_DB_PORT", "13306"))
DB_USER = os.getenv("RUOYI_DB_USER", "root")
DB_PASSWORD = os.getenv("RUOYI_DB_PASSWORD", "root123456")
DB_NAME = os.getenv("RUOYI_DB_NAME", "ry_vue")

REDIS_HOST = os.getenv("RUOYI_REDIS_HOST", "127.0.0.1")
REDIS_PORT = int(os.getenv("RUOYI_REDIS_PORT", "16379"))

JWT_SECRET = os.getenv("RUOYI_JWT_SECRET", "ruoyi-qa-local-secret-key-2026-secure-32b")
JWT_ALGORITHM = "HS256"
TOKEN_EXPIRE_SECONDS = int(os.getenv("RUOYI_TOKEN_EXPIRE", "7200"))

app = FastAPI(title="RuoYi-Protocol RBAC SUT", version="1.0.0")
rds = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)

PHONE_RE = re.compile(r"^1[3-9]\d{9}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def ok(msg: str = "操作成功", data: Any = None, **extra: Any) -> JSONResponse:
    payload: dict[str, Any] = {"code": 200, "msg": msg}
    if data is not None:
        payload["data"] = data
    payload.update(extra)
    return JSONResponse(status_code=200, content=payload)


def fail(code: int, msg: str) -> JSONResponse:
    # RuoYi-Vue 典型契约：HTTP 200 包装业务错误码
    return JSONResponse(status_code=200, content={"code": code, "msg": msg, "data": None})


def hash_password(raw: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", raw.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return f"pbkdf2_sha256${salt}${dk.hex()}"


def verify_password(raw: str, stored: str) -> bool:
    if stored.startswith("seed_plain:"):
        return hmac.compare_digest(raw, stored.split("seed_plain:", 1)[1])
    if stored.startswith("pbkdf2_sha256$"):
        _, salt, expected_hex = stored.split("$", 2)
        dk = hashlib.pbkdf2_hmac("sha256", raw.encode("utf-8"), salt.encode("utf-8"), 100_000)
        return hmac.compare_digest(dk.hex(), expected_hex)
    return False


_DB_POOL: queue.LifoQueue = queue.LifoQueue(maxsize=24)


def _new_db_conn():
    return pymysql.connect(
        host=DB_HOST,
        port=DB_PORT,
        user=DB_USER,
        password=DB_PASSWORD,
        database=DB_NAME,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False,
    )


@contextmanager
def db_cursor():
    try:
        conn = _DB_POOL.get_nowait()
        conn.ping(reconnect=True)
    except Exception:
        conn = _new_db_conn()
    try:
        with conn.cursor() as cur:
            yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        try:
            _DB_POOL.put_nowait(conn)
        except queue.Full:
            conn.close()


def _load_user_context(user_id: int) -> Optional[dict[str, Any]]:
    with db_cursor() as cur:
        cur.execute(
            "SELECT user_id, dept_id, user_name, nick_name, email, phonenumber, status, del_flag "
            "FROM sys_user WHERE user_id=%s AND del_flag='0'",
            (user_id,),
        )
        user = cur.fetchone()
        if not user:
            return None
        cur.execute(
            """
            SELECT r.role_id, r.role_key, r.role_name, r.permissions, r.status
            FROM sys_role r
            INNER JOIN sys_user_role ur ON r.role_id = ur.role_id
            WHERE ur.user_id = %s AND r.del_flag = '0' AND r.status = '0'
            """,
            (user_id,),
        )
        roles = cur.fetchall()

    role_keys = [r["role_key"] for r in roles]
    perms: set[str] = set()
    for r in roles:
        try:
            perms.update(json.loads(r["permissions"]))
        except Exception:
            pass
    return {
        "user": user,
        "roles": role_keys,
        "permissions": sorted(perms),
    }


def _authenticate(authorization: Optional[str]) -> tuple[Optional[dict[str, Any]], Optional[JSONResponse]]:
    if not authorization or not authorization.startswith("Bearer "):
        return None, fail(401, "认证失败，无法访问系统资源")
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        return None, fail(401, "认证失败，令牌为空")
    try:
        if rds.get(f"ry:blacklist:{token}"):
            return None, fail(401, "登录状态已失效，请重新登录")
    except Exception:
        pass
    try:
        claims = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        return None, fail(401, "认证令牌已过期，请重新登录")
    except jwt.InvalidTokenError:
        return None, fail(401, "无效的认证令牌")

    ctx = _load_user_context(int(claims["uid"]))
    if not ctx:
        return None, fail(401, "用户不存在或已删除")
    if ctx["user"]["status"] != "0":
        return None, fail(401, "账号已被停用，令牌失效")
    ctx["token"] = token
    return ctx, None


def _has_perm(ctx: dict[str, Any], required: str) -> bool:
    perms = ctx["permissions"]
    return "*:*:*" in perms or required in perms


class LoginReq(BaseModel):
    username: str = ""
    password: str = ""


class UserCreateReq(BaseModel):
    userName: str = ""
    nickName: str = ""
    password: str = ""
    email: str = ""
    phonenumber: str = ""
    deptId: int = 100
    status: str = "0"
    roleIds: list[int] = []
    remark: str = ""


class UserUpdateReq(BaseModel):
    userId: int
    nickName: Optional[str] = None
    email: Optional[str] = None
    phonenumber: Optional[str] = None
    deptId: Optional[int] = None
    roleIds: Optional[list[int]] = None
    remark: Optional[str] = None


class UserStatusReq(BaseModel):
    userId: int
    status: str


class RoleCreateReq(BaseModel):
    roleName: str = ""
    roleKey: str = ""
    roleSort: int = 10
    permissions: list[str] = []
    status: str = "0"
    remark: str = ""


class RoleUpdateReq(BaseModel):
    roleId: int
    roleName: Optional[str] = None
    roleKey: Optional[str] = None
    permissions: Optional[list[str]] = None
    status: Optional[str] = None
    remark: Optional[str] = None


class RoleStatusReq(BaseModel):
    roleId: int
    status: str


@app.get("/health")
def health():
    with db_cursor() as cur:
        cur.execute("SELECT 1 AS ok")
        cur.fetchone()
    rds.ping()
    return {"status": "ok", "service": "ruoyi-rbac-sut"}


@app.post("/login")
def login(body: LoginReq):
    if not body.username.strip() or not body.password:
        return fail(400, "用户名和密码不能为空")
    with db_cursor() as cur:
        cur.execute(
            "SELECT user_id, user_name, password_hash, status FROM sys_user "
            "WHERE user_name=%s AND del_flag='0'",
            (body.username.strip(),),
        )
        user = cur.fetchone()
    if not user or not verify_password(body.password, user["password_hash"]):
        return fail(500, "用户不存在/密码错误")
    if user["status"] != "0":
        return fail(500, "对不起，您的账号已停用")

    now = int(time.time())
    token = jwt.encode(
        {
            "uid": user["user_id"],
            "sub": user["user_name"],
            "iat": now,
            "exp": now + TOKEN_EXPIRE_SECONDS,
            "jti": secrets.token_hex(8),
        },
        JWT_SECRET,
        algorithm=JWT_ALGORITHM,
    )
    return ok("登录成功", token=token)


@app.post("/logout")
def logout(authorization: Optional[str] = Header(default=None)):
    ctx, err = _authenticate(authorization)
    if err:
        return err
    rds.setex(f"ry:blacklist:{ctx['token']}", TOKEN_EXPIRE_SECONDS, "1")
    return ok("退出成功")


@app.get("/getInfo")
def get_info(authorization: Optional[str] = Header(default=None)):
    ctx, err = _authenticate(authorization)
    if err:
        return err
    return ok(
        "查询成功",
        user=ctx["user"],
        roles=ctx["roles"],
        permissions=ctx["permissions"],
    )


@app.get("/system/user/list")
def list_users(
    pageNum: int = Query(default=1, ge=1),
    pageSize: int = Query(default=10, ge=1, le=100),
    userName: Optional[str] = None,
    status: Optional[str] = None,
    authorization: Optional[str] = Header(default=None),
):
    ctx, err = _authenticate(authorization)
    if err:
        return err
    if not _has_perm(ctx, "system:user:list"):
        return fail(403, "没有权限，请联系管理员授权")

    clauses = ["del_flag = '0'"]
    params: list[Any] = []
    if userName:
        clauses.append("user_name LIKE %s")
        params.append(f"%{userName}%")
    if status in ("0", "1"):
        clauses.append("status = %s")
        params.append(status)
    where_sql = " AND ".join(clauses)
    offset = (pageNum - 1) * pageSize

    with db_cursor() as cur:
        cur.execute(f"SELECT COUNT(*) AS cnt FROM sys_user WHERE {where_sql}", params)
        total = int(cur.fetchone()["cnt"])
        cur.execute(
            f"SELECT user_id, dept_id, user_name, nick_name, email, phonenumber, status, remark "
            f"FROM sys_user WHERE {where_sql} ORDER BY user_id ASC LIMIT %s OFFSET %s",
            params + [pageSize, offset],
        )
        rows = cur.fetchall()
    return ok("查询成功", rows=rows, total=total)


@app.get("/system/user/{user_id}")
def get_user(user_id: int, authorization: Optional[str] = Header(default=None)):
    ctx, err = _authenticate(authorization)
    if err:
        return err
    is_self = ctx["user"]["user_id"] == user_id
    if not is_self and not _has_perm(ctx, "system:user:query"):
        return fail(403, "没有权限查看其他用户信息")

    with db_cursor() as cur:
        cur.execute(
            "SELECT user_id, dept_id, user_name, nick_name, email, phonenumber, status, remark "
            "FROM sys_user WHERE user_id=%s AND del_flag='0'",
            (user_id,),
        )
        user = cur.fetchone()
        if not user:
            return fail(404, "用户不存在")
        cur.execute("SELECT role_id FROM sys_user_role WHERE user_id=%s", (user_id,))
        role_ids = [r["role_id"] for r in cur.fetchall()]
    user["roleIds"] = role_ids
    return ok("查询成功", data=user)


@app.post("/system/user")
def create_user(
    body: UserCreateReq,
    authorization: Optional[str] = Header(default=None),
    x_idempotency_key: Optional[str] = Header(default=None, alias="X-Idempotency-Key"),
):
    ctx, err = _authenticate(authorization)
    if err:
        return err
    if not _has_perm(ctx, "system:user:add"):
        return fail(403, "没有权限，请联系管理员授权")

    if x_idempotency_key:
        idem_key = f"ry:idem:user:{x_idempotency_key}"
        if not rds.set(idem_key, "1", nx=True, ex=60):
            return fail(409, "请勿重复提交相同请求")

    uname = body.userName.strip()
    if len(uname) < 2 or len(uname) > 30:
        return fail(400, "用户名长度必须介于 2 和 30 之间")
    if not body.nickName.strip():
        return fail(400, "用户昵称不能为空")
    if len(body.password) < 6 or len(body.password) > 32:
        return fail(400, "密码长度必须介于 6 和 32 之间")
    if body.phonenumber and not PHONE_RE.match(body.phonenumber):
        return fail(400, "手机号码格式不正确")
    if body.email and not EMAIL_RE.match(body.email):
        return fail(400, "邮箱格式不正确")
    if body.status not in ("0", "1"):
        return fail(400, "用户状态非法")

    with db_cursor() as cur:
        cur.execute("SELECT user_id FROM sys_user WHERE user_name=%s AND del_flag='0'", (uname,))
        if cur.fetchone():
            return fail(500, f"新增用户'{uname}'失败，登录账号已存在")
        cur.execute(
            """
            INSERT INTO sys_user (dept_id, user_name, nick_name, email, phonenumber, password_hash, status, remark)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                body.deptId,
                uname,
                body.nickName.strip(),
                body.email.strip(),
                body.phonenumber.strip(),
                hash_password(body.password),
                body.status,
                body.remark,
            ),
        )
        new_id = cur.lastrowid
        for rid in set(body.roleIds):
            cur.execute("INSERT INTO sys_user_role (user_id, role_id) VALUES (%s, %s)", (new_id, rid))
    return ok("新增成功", data={"userId": new_id, "userName": uname})


@app.put("/system/user")
def update_user(body: UserUpdateReq, authorization: Optional[str] = Header(default=None)):
    ctx, err = _authenticate(authorization)
    if err:
        return err
    is_self = ctx["user"]["user_id"] == body.userId
    if not _has_perm(ctx, "system:user:edit"):
        # 允许普通用户修改自己的昵称/邮箱/手机号，禁止水平越权修改他人
        if not is_self or body.roleIds is not None:
            return fail(403, "没有权限修改该用户信息")

    if body.phonenumber and not PHONE_RE.match(body.phonenumber):
        return fail(400, "手机号码格式不正确")
    if body.email and not EMAIL_RE.match(body.email):
        return fail(400, "邮箱格式不正确")

    with db_cursor() as cur:
        cur.execute("SELECT user_id FROM sys_user WHERE user_id=%s AND del_flag='0'", (body.userId,))
        if not cur.fetchone():
            return fail(404, "用户不存在")
        updates = []
        params: list[Any] = []
        if body.nickName is not None:
            updates.append("nick_name=%s")
            params.append(body.nickName.strip())
        if body.email is not None:
            updates.append("email=%s")
            params.append(body.email.strip())
        if body.phonenumber is not None:
            updates.append("phonenumber=%s")
            params.append(body.phonenumber.strip())
        if body.deptId is not None:
            updates.append("dept_id=%s")
            params.append(body.deptId)
        if body.remark is not None:
            updates.append("remark=%s")
            params.append(body.remark)
        if updates:
            params.append(body.userId)
            cur.execute(f"UPDATE sys_user SET {', '.join(updates)} WHERE user_id=%s", params)
        if body.roleIds is not None:
            cur.execute("DELETE FROM sys_user_role WHERE user_id=%s", (body.userId,))
            for rid in set(body.roleIds):
                cur.execute("INSERT INTO sys_user_role (user_id, role_id) VALUES (%s, %s)", (body.userId, rid))
    return ok("修改成功")


@app.put("/system/user/changeStatus")
def change_user_status(body: UserStatusReq, authorization: Optional[str] = Header(default=None)):
    ctx, err = _authenticate(authorization)
    if err:
        return err
    if not _has_perm(ctx, "system:user:edit"):
        return fail(403, "没有权限，请联系管理员授权")
    if body.userId == 1:
        return fail(500, "不允许操作超级管理员用户")
    if body.status not in ("0", "1"):
        return fail(400, "状态值必须为 0 或 1")
    with db_cursor() as cur:
        cur.execute(
            "UPDATE sys_user SET status=%s WHERE user_id=%s AND del_flag='0'",
            (body.status, body.userId),
        )
        if cur.rowcount == 0:
            return fail(404, "用户不存在")
    return ok("状态更新成功")


@app.delete("/system/user/{user_id}")
def delete_user(user_id: int, authorization: Optional[str] = Header(default=None)):
    ctx, err = _authenticate(authorization)
    if err:
        return err
    if not _has_perm(ctx, "system:user:remove"):
        return fail(403, "没有权限，请联系管理员授权")
    if user_id == 1:
        return fail(500, "不允许删除超级管理员用户")
    with db_cursor() as cur:
        cur.execute("UPDATE sys_user SET del_flag='2' WHERE user_id=%s AND del_flag='0'", (user_id,))
        if cur.rowcount == 0:
            return fail(404, "用户不存在")
        cur.execute("DELETE FROM sys_user_role WHERE user_id=%s", (user_id,))
    return ok("删除成功")


@app.get("/system/role/list")
def list_roles(
    pageNum: int = Query(default=1, ge=1),
    pageSize: int = Query(default=10, ge=1, le=100),
    roleName: Optional[str] = None,
    status: Optional[str] = None,
    authorization: Optional[str] = Header(default=None),
):
    ctx, err = _authenticate(authorization)
    if err:
        return err
    if not _has_perm(ctx, "system:role:list"):
        return fail(403, "没有权限，请联系管理员授权")

    clauses = ["del_flag = '0'"]
    params: list[Any] = []
    if roleName:
        clauses.append("role_name LIKE %s")
        params.append(f"%{roleName}%")
    if status in ("0", "1"):
        clauses.append("status = %s")
        params.append(status)
    where_sql = " AND ".join(clauses)
    offset = (pageNum - 1) * pageSize

    with db_cursor() as cur:
        cur.execute(f"SELECT COUNT(*) AS cnt FROM sys_role WHERE {where_sql}", params)
        total = int(cur.fetchone()["cnt"])
        cur.execute(
            f"SELECT role_id, role_name, role_key, role_sort, permissions, status, remark "
            f"FROM sys_role WHERE {where_sql} ORDER BY role_sort ASC, role_id ASC LIMIT %s OFFSET %s",
            params + [pageSize, offset],
        )
        rows = cur.fetchall()
    for row in rows:
        row["permissions"] = json.loads(row["permissions"])
    return ok("查询成功", rows=rows, total=total)


@app.post("/system/role")
def create_role(body: RoleCreateReq, authorization: Optional[str] = Header(default=None)):
    ctx, err = _authenticate(authorization)
    if err:
        return err
    if not _has_perm(ctx, "system:role:add"):
        return fail(403, "没有权限，请联系管理员授权")
    if not body.roleName.strip() or not body.roleKey.strip():
        return fail(400, "角色名称和权限字符不能为空")

    with db_cursor() as cur:
        cur.execute("SELECT role_id FROM sys_role WHERE role_key=%s AND del_flag='0'", (body.roleKey.strip(),))
        if cur.fetchone():
            return fail(500, f"新增角色'{body.roleName}'失败，角色权限已存在")
        cur.execute(
            """
            INSERT INTO sys_role (role_name, role_key, role_sort, permissions, status, remark)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                body.roleName.strip(),
                body.roleKey.strip(),
                body.roleSort,
                json.dumps(body.permissions, ensure_ascii=False),
                body.status,
                body.remark,
            ),
        )
        role_id = cur.lastrowid
    return ok("新增角色成功", data={"roleId": role_id, "roleKey": body.roleKey.strip()})


@app.put("/system/role")
def update_role(body: RoleUpdateReq, authorization: Optional[str] = Header(default=None)):
    ctx, err = _authenticate(authorization)
    if err:
        return err
    if not _has_perm(ctx, "system:role:edit"):
        return fail(403, "没有权限，请联系管理员授权")
    if body.roleId == 1:
        return fail(500, "不允许操作超级管理员角色")

    with db_cursor() as cur:
        cur.execute("SELECT role_id FROM sys_role WHERE role_id=%s AND del_flag='0'", (body.roleId,))
        if not cur.fetchone():
            return fail(404, "角色不存在")
        updates = []
        params: list[Any] = []
        if body.roleName is not None:
            updates.append("role_name=%s")
            params.append(body.roleName.strip())
        if body.permissions is not None:
            updates.append("permissions=%s")
            params.append(json.dumps(body.permissions, ensure_ascii=False))
        if body.status is not None:
            updates.append("status=%s")
            params.append(body.status)
        if body.remark is not None:
            updates.append("remark=%s")
            params.append(body.remark)
        if updates:
            params.append(body.roleId)
            cur.execute(f"UPDATE sys_role SET {', '.join(updates)} WHERE role_id=%s", params)
    return ok("修改角色成功")


@app.put("/system/role/changeStatus")
def change_role_status(body: RoleStatusReq, authorization: Optional[str] = Header(default=None)):
    ctx, err = _authenticate(authorization)
    if err:
        return err
    if not _has_perm(ctx, "system:role:edit"):
        return fail(403, "没有权限，请联系管理员授权")
    if body.roleId == 1:
        return fail(500, "不允许停用超级管理员角色")
    if body.status not in ("0", "1"):
        return fail(400, "状态值非法")
    with db_cursor() as cur:
        cur.execute("UPDATE sys_role SET status=%s WHERE role_id=%s AND del_flag='0'", (body.status, body.roleId))
        if cur.rowcount == 0:
            return fail(404, "角色不存在")
    return ok("角色状态更新成功")


@app.delete("/system/role/{role_id}")
def delete_role(role_id: int, authorization: Optional[str] = Header(default=None)):
    ctx, err = _authenticate(authorization)
    if err:
        return err
    if not _has_perm(ctx, "system:role:remove"):
        return fail(403, "没有权限，请联系管理员授权")
    if role_id == 1:
        return fail(500, "不允许删除超级管理员角色")
    with db_cursor() as cur:
        cur.execute("SELECT COUNT(*) AS cnt FROM sys_user_role WHERE role_id=%s", (role_id,))
        if int(cur.fetchone()["cnt"]) > 0:
            return fail(500, "角色已分配用户，不能删除")
        cur.execute("UPDATE sys_role SET del_flag='2' WHERE role_id=%s AND del_flag='0'", (role_id,))
        if cur.rowcount == 0:
            return fail(404, "角色不存在")
    return ok("删除角色成功")
