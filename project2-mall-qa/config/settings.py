from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class MallSettings:
    base_url: str = os.getenv("MALL_BASE_URL", "http://127.0.0.1:8082").rstrip("/")
    db_host: str = os.getenv("MALL_DB_HOST", "127.0.0.1")
    db_port: int = int(os.getenv("MALL_DB_PORT", "23306"))
    db_user: str = os.getenv("MALL_DB_USER", "root")
    db_password: str = os.getenv("MALL_DB_PASSWORD", "root123456")
    db_name: str = os.getenv("MALL_DB_NAME", "mall_qa")
    buyer1_user: str = os.getenv("MALL_BUYER1_USER", "buyer1")
    buyer1_pass: str = os.getenv("MALL_BUYER1_PASS", "Buyer@123")
    buyer2_user: str = os.getenv("MALL_BUYER2_USER", "buyer2")
    buyer2_pass: str = os.getenv("MALL_BUYER2_PASS", "Buyer@123")


mall_settings = MallSettings()
