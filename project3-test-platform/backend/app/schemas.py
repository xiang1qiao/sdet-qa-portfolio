from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    username: str
    password: str


class ProjectCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    description: str = Field(default="", max_length=500)


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    description: str
    created_at: datetime


class EnvironmentCreate(BaseModel):
    project_id: int
    name: str = Field(min_length=2, max_length=80)
    base_url: str = Field(min_length=8, max_length=255)
    secret_ref: str = Field(default="", max_length=120)


class EnvironmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    project_id: int
    name: str
    base_url: str
    secret_ref: str
    created_at: datetime


class PlanCreate(BaseModel):
    project_id: int
    environment_id: int
    name: str = Field(min_length=2, max_length=120)
    suite_key: str = Field(min_length=2, max_length=64)
    marker_expr: str = Field(default="", max_length=100)
    timeout_seconds: int = Field(default=120, ge=5, le=300)
    max_retries: int = Field(default=2, ge=0, le=5)


class PlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    project_id: int
    environment_id: int
    name: str
    suite_key: str
    marker_expr: str
    timeout_seconds: int
    max_retries: int
    created_at: datetime


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    plan_id: int
    parent_task_id: Optional[int]
    run_mode: str
    attempt: int
    status: str
    triggered_by: str
    snapshot_suite_key: str
    snapshot_marker: str
    snapshot_base_url: str
    total_cases: int
    passed_cases: int
    failed_cases: int
    error_message: str
    log_path: str
    report_path: str
    created_at: datetime
    started_at: Optional[datetime]
    finished_at: Optional[datetime]


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    actor: str
    action: str
    resource: str
    detail: str
    created_at: datetime
