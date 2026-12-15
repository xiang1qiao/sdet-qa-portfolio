from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / "config" / ".env", override=False)


@dataclass(frozen=True)
class Settings:
    base_url: str = os.getenv("RUOYI_BASE_URL", "http://127.0.0.1:8081").rstrip("/")
    timeout: float = float(os.getenv("RUOYI_TIMEOUT", "10"))
    db_host: str = os.getenv("RUOYI_DB_HOST", "127.0.0.1")
    db_port: int = int(os.getenv("RUOYI_DB_PORT", "13306"))
    db_user: str = os.getenv("RUOYI_DB_USER", "root")
    db_password: str = os.getenv("RUOYI_DB_PASSWORD", "root123456")
    db_name: str = os.getenv("RUOYI_DB_NAME", "ry_vue")
    jwt_secret: str = os.getenv("RUOYI_JWT_SECRET", "ruoyi-qa-local-secret-key-2026-secure-32b")

    admin_user: str = os.getenv("RUOYI_ADMIN_USER", "admin")
    admin_pass: str = os.getenv("RUOYI_ADMIN_PASS", "admin123")
    viewer_user: str = os.getenv("RUOYI_VIEWER_USER", "viewer")
    viewer_pass: str = os.getenv("RUOYI_VIEWER_PASS", "viewer123")
    common_user: str = os.getenv("RUOYI_COMMON_USER", "common")
    common_pass: str = os.getenv("RUOYI_COMMON_PASS", "common123")
    common_b_user: str = os.getenv("RUOYI_COMMON_B_USER", "common_b")
    common_b_pass: str = os.getenv("RUOYI_COMMON_B_PASS", "common123")
    disabled_user: str = os.getenv("RUOYI_DISABLED_USER", "disabled_user")
    disabled_pass: str = os.getenv("RUOYI_DISABLED_PASS", "disabled123")


settings = Settings()
