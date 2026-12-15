from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from jsonschema import validate

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def load_yaml(filename: str) -> Any:
    with open(DATA_DIR / filename, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def assert_schema(instance: dict[str, Any], schema: dict[str, Any]) -> None:
    validate(instance=instance, schema=schema)


USER_LIST_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["code", "msg", "rows", "total"],
    "properties": {
        "code": {"type": "integer", "const": 200},
        "msg": {"type": "string"},
        "total": {"type": "integer", "minimum": 0},
        "rows": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["user_id", "user_name", "nick_name", "status"],
                "properties": {
                    "user_id": {"type": "integer"},
                    "user_name": {"type": "string"},
                    "nick_name": {"type": "string"},
                    "status": {"type": "string", "enum": ["0", "1"]},
                },
            },
        },
    },
}

ROLE_LIST_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["code", "msg", "rows", "total"],
    "properties": {
        "code": {"type": "integer", "const": 200},
        "msg": {"type": "string"},
        "total": {"type": "integer", "minimum": 0},
        "rows": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["role_id", "role_name", "role_key", "permissions", "status"],
                "properties": {
                    "role_id": {"type": "integer"},
                    "role_name": {"type": "string"},
                    "role_key": {"type": "string"},
                    "permissions": {"type": "array", "items": {"type": "string"}},
                    "status": {"type": "string", "enum": ["0", "1"]},
                },
            },
        },
    },
}
