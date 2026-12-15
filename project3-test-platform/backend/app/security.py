from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from urllib.parse import urlparse

import jwt
from fastapi import HTTPException

from app.config import JWT_ALGORITHM, JWT_SECRET, REGISTERED_SUITES, TOKEN_EXPIRE_SECONDS, SuiteSpec

# 仅允许安全的 pytest -m 标记表达式，杜绝命令/表达式注入
SAFE_MARKER_RE = re.compile(r"^[a-zA-Z0-9_\s\(\)\-]+$")
ALLOWED_SCHEMES = {"http", "https"}
# 安全限制：只允许压测/执行本地回环或明确受控内网地址，防 SSRF 扫描公网目标
ALLOWED_HOSTS = {"127.0.0.1", "localhost", "host.docker.internal"}


def hash_password(raw: str) -> str:
    salt = secrets.token_hex(12)
    dk = hashlib.pbkdf2_hmac("sha256", raw.encode("utf-8"), salt.encode("utf-8"), 80_000)
    return f"pbkdf2${salt}${dk.hex()}"


def verify_password(raw: str, stored: str) -> bool:
    if not stored.startswith("pbkdf2$"):
        return False
    _, salt, expected = stored.split("$", 2)
    dk = hashlib.pbkdf2_hmac("sha256", raw.encode("utf-8"), salt.encode("utf-8"), 80_000)
    return hmac.compare_digest(dk.hex(), expected)


def create_access_token(user_id: int, username: str, role: str) -> str:
    now = int(time.time())
    return jwt.encode(
        {"uid": user_id, "sub": username, "role": role, "iat": now, "exp": now + TOKEN_EXPIRE_SECONDS},
        JWT_SECRET,
        algorithm=JWT_ALGORITHM,
    )


def decode_access_token(token: str) -> dict:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="认证令牌已过期")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="认证令牌无效")


def validate_suite_key(suite_key: str) -> SuiteSpec:
    """防任意代码执行核心闸门 1：仅允许运行预先注册在白名单中的可信测试套件。"""
    if ".." in suite_key or "/" in suite_key or "\\" in suite_key or ";" in suite_key:
        raise HTTPException(status_code=400, detail="检测到非法路径或命令注入字符，已拒绝执行")
    spec = REGISTERED_SUITES.get(suite_key)
    if not spec:
        raise HTTPException(status_code=400, detail=f"未注册的测试套件: {suite_key}")
    resolved_target = (spec.workdir / spec.target_path).resolve()
    if not str(resolved_target).startswith(str(spec.workdir.resolve())):
        raise HTTPException(status_code=400, detail="目标路径越界，已拦截")
    return spec


def validate_marker_expr(marker_expr: str) -> str:
    """防任意代码执行核心闸门 2：校验 pytest -m 标记表达式白名单字符集。"""
    cleaned = marker_expr.strip()
    if not cleaned:
        return ""
    if not SAFE_MARKER_RE.match(cleaned):
        raise HTTPException(status_code=400, detail="marker 表达式包含非法字符，仅允许字母、数字、下划线及逻辑关键词")
    return cleaned


def validate_base_url(base_url: str) -> str:
    """防 SSRF 核心闸门 3：限制被测目标必须为本地受控测试环境。"""
    parsed = urlparse(base_url.strip())
    if parsed.scheme not in ALLOWED_SCHEMES or not parsed.hostname:
        raise HTTPException(status_code=400, detail="环境 URL 必须以 http:// 或 https:// 开头")
    if parsed.hostname not in ALLOWED_HOSTS:
        raise HTTPException(
            status_code=400,
            detail=f"安全策略限制仅允许测试受控本地主机 {sorted(ALLOWED_HOSTS)}，禁止指向外部地址",
        )
    return base_url.strip().rstrip("/")
