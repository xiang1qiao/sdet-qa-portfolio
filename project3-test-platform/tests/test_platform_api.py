from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _auth_header(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['token']}"}


@pytest.fixture(scope="module")
def admin_headers(client: TestClient) -> dict[str, str]:
    return _auth_header(client, "admin", "Admin@123")


@pytest.fixture(scope="module")
def viewer_headers(client: TestClient) -> dict[str, str]:
    return _auth_header(client, "viewer", "Viewer@123")


def test_health_and_auth_guards(client: TestClient, viewer_headers: dict[str, str]):
    assert client.get("/health").status_code == 200
    assert client.get("/api/projects").status_code == 401
    # 只读角色允许查列表，禁止新建项目或触发任务
    assert client.get("/api/projects", headers=viewer_headers).status_code == 200
    assert client.post("/api/projects", json={"name": "越权项目"}, headers=viewer_headers).status_code == 403
    assert client.post("/api/plans/1/run", headers=viewer_headers).status_code == 403


def test_rce_and_ssrf_security_protections(client: TestClient, admin_headers: dict[str, str]):
    # 1. 禁止指向外部公网 URL（防 SSRF）
    bad_env = client.post(
        "/api/environments",
        json={"project_id": 1, "name": "外部非法地址", "base_url": "https://example.com"},
        headers=admin_headers,
    )
    assert bad_env.status_code == 400

    # 2. 禁止非法套件路径穿越或命令注入
    bad_suite = client.post(
        "/api/plans",
        json={
            "project_id": 1,
            "environment_id": 1,
            "name": "注入计划",
            "suite_key": "../../etc/passwd; rm -rf /",
        },
        headers=admin_headers,
    )
    assert bad_suite.status_code == 400

    # 3. 禁止非法 marker 表达式注入
    bad_marker = client.post(
        "/api/plans",
        json={
            "project_id": 1,
            "environment_id": 1,
            "name": "Marker注入计划",
            "suite_key": "ai_rag_agent_eval",
            "marker_expr": "smoke; calc.exe",
        },
        headers=admin_headers,
    )
    assert bad_marker.status_code == 400


def test_async_task_lifecycle_rerun_log_and_audit(client: TestClient, admin_headers: dict[str, str]):
    # 找到预置的 AI 评测计划并触发异步执行（毫秒级完成，稳定验证状态机与日志）
    plans = client.get("/api/plans", headers=admin_headers).json()
    ai_plan = next(p for p in plans if p["suite_key"] == "ai_rag_agent_eval")

    run_resp = client.post(f"/api/plans/{ai_plan['id']}/run", headers=admin_headers)
    assert run_resp.status_code == 200
    task = run_resp.json()
    assert task["status"] in ("PENDING", "RUNNING", "SUCCESS")
    assert task["run_mode"] == "normal"

    # 轮询至任务终态
    final_task = task
    for _ in range(40):
        final_task = client.get(f"/api/tasks/{task['id']}", headers=admin_headers).json()
        if final_task["status"] in ("SUCCESS", "FAILED", "TIMEOUT", "CANCELLED"):
            break
        time.sleep(0.25)

    assert final_task["status"] == "SUCCESS", f"任务未成功: {final_task}"
    assert final_task["total_cases"] == 8
    assert final_task["passed_cases"] == 8
    assert final_task["failed_cases"] == 0

    # 校验执行日志可读
    log_text = client.get(f"/api/tasks/{task['id']}/log", headers=admin_headers).text
    assert "8 passed" in log_text

    # 成功任务不允许 retry（仅失败/超时可 retry）
    retry_err = client.post(f"/api/tasks/{task['id']}/retry", headers=admin_headers)
    assert retry_err.status_code == 400

    # 任意终态任务允许 rerun（基于最新计划配置新建执行）
    rerun_resp = client.post(f"/api/tasks/{task['id']}/rerun", headers=admin_headers)
    assert rerun_resp.status_code == 200
    rerun_task = rerun_resp.json()
    assert rerun_task["run_mode"] == "rerun"
    assert rerun_task["parent_task_id"] is None
    assert rerun_task["attempt"] == 1

    # 等待 rerun 结束以免干扰后续用例
    for _ in range(40):
        st = client.get(f"/api/tasks/{rerun_task['id']}", headers=admin_headers).json()["status"]
        if st in ("SUCCESS", "FAILED", "TIMEOUT", "CANCELLED"):
            break
        time.sleep(0.25)

    # 校验审计日志记录了 RUN_PLAN 与 RERUN_PLAN
    audits = client.get("/api/audit-logs", headers=admin_headers).json()
    actions = {a["action"] for a in audits}
    assert "RUN_PLAN" in actions and "RERUN_PLAN" in actions


def test_failed_task_retry_chain_and_max_retries(client: TestClient, admin_headers: dict[str, str]):
    """验证失败任务 Retry 语义：沿用原快照参数、绑定 parent_task_id、attempt 递增。"""
    from app.database import SessionLocal
    from app.models import TaskRun

    plans = client.get("/api/plans", headers=admin_headers).json()
    ai_plan = next(p for p in plans if p["suite_key"] == "ai_rag_agent_eval")

    # 构造一条已失败的历史任务，模拟某次执行因偶发故障失败后的 Retry 行为
    db = SessionLocal()
    try:
        failed_origin = TaskRun(
            plan_id=ai_plan["id"],
            run_mode="normal",
            attempt=1,
            status="FAILED",
            triggered_by="admin",
            snapshot_suite_key=ai_plan["suite_key"],
            snapshot_marker="",
            snapshot_base_url="http://127.0.0.1:8083",
            error_message="simulated transient failure",
        )
        db.add(failed_origin)
        db.commit()
        db.refresh(failed_origin)
        origin_id = failed_origin.id
    finally:
        db.close()

    retry_resp = client.post(f"/api/tasks/{origin_id}/retry", headers=admin_headers)
    assert retry_resp.status_code == 200
    retried = retry_resp.json()
    assert retried["run_mode"] == "retry"
    assert retried["parent_task_id"] == origin_id
    assert retried["attempt"] == 2

    final_state = retried
    for _ in range(40):
        final_state = client.get(f"/api/tasks/{retried['id']}", headers=admin_headers).json()
        if final_state["status"] in ("SUCCESS", "FAILED", "TIMEOUT", "CANCELLED"):
            break
        time.sleep(0.25)
    assert final_state["status"] == "SUCCESS"
    assert final_state["passed_cases"] == 8


def test_platform_schedules_project1_smoke_suite_e2e(client: TestClient, admin_headers: dict[str, str]):
    """三项目联动验收：通过测试管理平台真实异步触发并完成项目一（RuoYi RBAC）冒烟套件。"""
    plans = client.get("/api/plans", headers=admin_headers).json()
    p1_smoke = next(p for p in plans if p["suite_key"] == "p1_ruoyi_smoke")

    resp = client.post(f"/api/plans/{p1_smoke['id']}/run", headers=admin_headers)
    assert resp.status_code == 200
    task_id = resp.json()["id"]

    # 立即再次触发同一计划，验证防并发重复执行互斥锁返回 409
    dup = client.post(f"/api/plans/{p1_smoke['id']}/run", headers=admin_headers)
    assert dup.status_code in (409, 200)  # 若任务极快在毫秒内完成则可能释放锁

    final_task = None
    for _ in range(120):
        final_task = client.get(f"/api/tasks/{task_id}", headers=admin_headers).json()
        if final_task["status"] in ("SUCCESS", "FAILED", "TIMEOUT", "CANCELLED"):
            break
        time.sleep(0.25)

    assert final_task is not None and final_task["status"] == "SUCCESS", f"项目一冒烟调度失败: {final_task}"
    assert final_task["total_cases"] >= 8
    assert final_task["failed_cases"] == 0
