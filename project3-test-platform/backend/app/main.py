from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from sqlalchemy.orm import Session

from app.config import PLATFORM_ROOT, REGISTERED_SUITES
from app.database import SessionLocal, get_db, init_db
from app.models import AuditLog, Environment, Project, TaskRun, TestPlan, User
from app.schemas import (
    AuditLogOut,
    EnvironmentCreate,
    EnvironmentOut,
    LoginRequest,
    PlanCreate,
    PlanOut,
    ProjectCreate,
    ProjectOut,
    TaskOut,
)
from app.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    validate_base_url,
    validate_marker_expr,
    validate_suite_key,
    verify_password,
)
from app.task_manager import task_manager

FRONTEND_FILE = PLATFORM_ROOT / "frontend" / "index.html"


def _seed_initial_data() -> None:
    db = SessionLocal()
    try:
        if not db.query(User).filter(User.username == "admin").first():
            db.add_all(
                [
                    User(username="admin", password_hash=hash_password("Admin@123"), role="admin"),
                    User(username="qa_engineer", password_hash=hash_password("Qa@123456"), role="qa"),
                    User(username="viewer", password_hash=hash_password("Viewer@123"), role="viewer"),
                ]
            )
            db.commit()

        if db.query(Project).count() == 0:
            p1 = Project(name="企业权限系统 (RuoYi RBAC)", description="项目一：登录、用户 CRUD、角色权限与越权接口回归")
            p2 = Project(name="电商全链路系统 (QA Mall)", description="项目二：商品/购物车/下单/库存一致性 API + Playwright UI 回归")
            p3 = Project(name="AI 应用质量评测 (RAG & Agent)", description="差异化专项：RAG 召回/抗幻觉、Agent 工具调用与 Prompt 注入防护")
            db.add_all([p1, p2, p3])
            db.flush()

            e1 = Environment(project_id=p1.id, name="本地 Docker RBAC 环境", base_url="http://127.0.0.1:8081", secret_ref="ENV:RUOYI_ADMIN_PASS")
            e2 = Environment(project_id=p2.id, name="本地 Docker 电商环境", base_url="http://127.0.0.1:8082", secret_ref="ENV:MALL_BUYER1_PASS")
            e3 = Environment(project_id=p3.id, name="本地 AI 评测沙箱", base_url="http://127.0.0.1:8083", secret_ref="ENV:LOCAL_EVAL")
            db.add_all([e1, e2, e3])
            db.flush()

            db.add_all(
                [
                    TestPlan(project_id=p1.id, environment_id=e1.id, name="项目一 · 核心冒烟回归", suite_key="p1_ruoyi_smoke", marker_expr="smoke", timeout_seconds=120, max_retries=2),
                    TestPlan(project_id=p1.id, environment_id=e1.id, name="项目一 · 全量接口与 DB 回归", suite_key="p1_ruoyi_full", marker_expr="", timeout_seconds=180, max_retries=2),
                    TestPlan(project_id=p2.id, environment_id=e2.id, name="项目二 · 电商 API 回归套件", suite_key="p2_mall_api", marker_expr="", timeout_seconds=180, max_retries=2),
                    TestPlan(project_id=p2.id, environment_id=e2.id, name="项目二 · Playwright UI 回归套件", suite_key="p2_mall_ui", marker_expr="", timeout_seconds=180, max_retries=2),
                    TestPlan(project_id=p3.id, environment_id=e3.id, name="AI 评测 · RAG 与 Agent 质量门禁", suite_key="ai_rag_agent_eval", marker_expr="", timeout_seconds=60, max_retries=1),
                ]
            )
            db.commit()

        # 增量注册项目四（兼容已有 platform.db 无需删库）
        if not db.query(TestPlan).filter(TestPlan.suite_key == "p4_agent_eval").first():
            p4 = db.query(Project).filter(Project.name == "GitHub 开源 AI Agent 测试 (agent-service-toolkit)").first()
            if not p4:
                p4 = Project(
                    name="GitHub 开源 AI Agent 测试 (agent-service-toolkit)",
                    description="项目四：针对真实开源 LangGraph + FastAPI Agent 的 5 层自动化与红队安全评测",
                )
                db.add(p4)
                db.flush()
            e4 = db.query(Environment).filter(Environment.project_id == p4.id).first()
            if not e4:
                e4 = Environment(
                    project_id=p4.id,
                    name="本地开源 Agent 环境 (:8084)",
                    base_url="http://127.0.0.1:8084",
                    secret_ref="ENV:AGENT_AUTH_SECRET",
                )
                db.add(e4)
                db.flush()
            db.add(
                TestPlan(
                    project_id=p4.id,
                    environment_id=e4.id,
                    name="项目四 · GitHub 开源 Agent 5 层全量评测",
                    suite_key="p4_agent_eval",
                    marker_expr="",
                    timeout_seconds=180,
                    max_retries=1,
                )
            )
            db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    _seed_initial_data()
    task_manager.recover_orphaned_tasks()
    yield


app = FastAPI(title="轻量级自动化测试管理平台 (QA-Hub)", version="1.0.0", lifespan=lifespan)


def get_current_user(authorization: Optional[str] = Header(default=None), db: Session = Depends(get_db)) -> User:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="缺少 Bearer 认证令牌")
    claims = decode_access_token(authorization.split(" ", 1)[1].strip())
    user = db.get(User, int(claims["uid"]))
    if not user:
        raise HTTPException(status_code=401, detail="用户不存在")
    return user


def require_writer(user: User = Depends(get_current_user)) -> User:
    if user.role not in ("admin", "qa"):
        raise HTTPException(status_code=403, detail="只读角色禁止执行写操作或触发测试任务")
    return user


def write_audit(db: Session, actor: str, action: str, resource: str, detail: str = "") -> None:
    db.add(AuditLog(actor=actor, action=action, resource=resource, detail=detail[:500]))
    db.commit()


@app.get("/")
def serve_console():
    return FileResponse(FRONTEND_FILE)


@app.get("/health")
def health():
    return {"status": "ok", "service": "qa-test-platform", "registered_suites": list(REGISTERED_SUITES.keys())}


@app.post("/api/auth/login")
def login(req: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == req.username.strip()).first()
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    token = create_access_token(user.id, user.username, user.role)
    return {"token": token, "user": {"id": user.id, "username": user.username, "role": user.role}}


@app.get("/api/suites")
def list_registered_suites(_: User = Depends(get_current_user)):
    return [
        {
            "suite_key": s.suite_key,
            "name": s.name,
            "description": s.description,
            "target_path": s.target_path,
            "default_markers": s.default_markers,
        }
        for s in REGISTERED_SUITES.values()
    ]


@app.get("/api/projects", response_model=list[ProjectOut])
def list_projects(_: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Project).order_by(Project.id.asc()).all()


@app.post("/api/projects", response_model=ProjectOut)
def create_project(req: ProjectCreate, user: User = Depends(require_writer), db: Session = Depends(get_db)):
    if db.query(Project).filter(Project.name == req.name.strip()).first():
        raise HTTPException(status_code=409, detail="项目名称已存在")
    proj = Project(name=req.name.strip(), description=req.description.strip())
    db.add(proj)
    db.commit()
    db.refresh(proj)
    write_audit(db, user.username, "CREATE_PROJECT", f"project:{proj.id}", proj.name)
    return proj


@app.get("/api/environments", response_model=list[EnvironmentOut])
def list_environments(project_id: Optional[int] = None, _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = db.query(Environment)
    if project_id is not None:
        q = q.filter(Environment.project_id == project_id)
    return q.order_by(Environment.id.asc()).all()


@app.post("/api/environments", response_model=EnvironmentOut)
def create_environment(req: EnvironmentCreate, user: User = Depends(require_writer), db: Session = Depends(get_db)):
    if not db.get(Project, req.project_id):
        raise HTTPException(status_code=404, detail="所属项目不存在")
    safe_url = validate_base_url(req.base_url)
    env = Environment(
        project_id=req.project_id,
        name=req.name.strip(),
        base_url=safe_url,
        secret_ref=req.secret_ref.strip(),
    )
    db.add(env)
    db.commit()
    db.refresh(env)
    write_audit(db, user.username, "CREATE_ENV", f"env:{env.id}", f"{env.name} -> {env.base_url}")
    return env


@app.get("/api/plans", response_model=list[PlanOut])
def list_plans(project_id: Optional[int] = None, _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = db.query(TestPlan)
    if project_id is not None:
        q = q.filter(TestPlan.project_id == project_id)
    return q.order_by(TestPlan.id.asc()).all()


@app.post("/api/plans", response_model=PlanOut)
def create_plan(req: PlanCreate, user: User = Depends(require_writer), db: Session = Depends(get_db)):
    if not db.get(Project, req.project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    if not db.get(Environment, req.environment_id):
        raise HTTPException(status_code=404, detail="环境不存在")
    validate_suite_key(req.suite_key)
    safe_marker = validate_marker_expr(req.marker_expr)
    plan = TestPlan(
        project_id=req.project_id,
        environment_id=req.environment_id,
        name=req.name.strip(),
        suite_key=req.suite_key,
        marker_expr=safe_marker,
        timeout_seconds=req.timeout_seconds,
        max_retries=req.max_retries,
    )
    db.add(plan)
    db.commit()
    db.refresh(plan)
    write_audit(db, user.username, "CREATE_PLAN", f"plan:{plan.id}", f"{plan.name} [{plan.suite_key}]")
    return plan


@app.post("/api/plans/{plan_id}/run", response_model=TaskOut)
def run_plan(plan_id: int, user: User = Depends(require_writer), db: Session = Depends(get_db)):
    plan = db.get(TestPlan, plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="测试计划不存在")
    env = db.get(Environment, plan.environment_id)
    if not env:
        raise HTTPException(status_code=404, detail="关联环境不存在")
    task = task_manager.submit_plan(plan=plan, env=env, triggered_by=user.username, run_mode="normal", attempt=1)
    write_audit(db, user.username, "RUN_PLAN", f"task:{task.id}", f"plan={plan.id} suite={plan.suite_key}")
    return task


@app.get("/api/tasks", response_model=list[TaskOut])
def list_tasks(plan_id: Optional[int] = None, _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = db.query(TaskRun)
    if plan_id is not None:
        q = q.filter(TaskRun.plan_id == plan_id)
    return q.order_by(TaskRun.id.desc()).limit(50).all()


@app.get("/api/tasks/{task_id}", response_model=TaskOut)
def get_task(task_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    task = db.get(TaskRun, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    return task


@app.get("/api/tasks/{task_id}/log", response_class=PlainTextResponse)
def get_task_log(task_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    task = db.get(TaskRun, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    if not task.log_path or not Path(task.log_path).exists():
        return "[LOG] 日志尚未生成或任务正在初始化..."
    return Path(task.log_path).read_text(encoding="utf-8", errors="replace")


@app.post("/api/tasks/{task_id}/cancel")
def cancel_task(task_id: int, user: User = Depends(require_writer), db: Session = Depends(get_db)):
    task = db.get(TaskRun, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    if task.status not in ("PENDING", "RUNNING"):
        raise HTTPException(status_code=400, detail=f"当前状态 [{task.status}] 无法取消")
    signaled = task_manager.cancel_task(task_id)
    write_audit(db, user.username, "CANCEL_TASK", f"task:{task_id}", f"signaled={signaled}")
    return {"task_id": task_id, "cancel_requested": True}


@app.post("/api/tasks/{task_id}/retry", response_model=TaskOut)
def retry_task(task_id: int, user: User = Depends(require_writer), db: Session = Depends(get_db)):
    """重试 (Retry)：仅针对已失败/超时任务，沿用原任务快照参数与父任务链，受 max_retries 限制。"""
    origin = db.get(TaskRun, task_id)
    if not origin:
        raise HTTPException(status_code=404, detail="原任务不存在")
    if origin.status not in ("FAILED", "TIMEOUT"):
        raise HTTPException(status_code=400, detail=f"仅 FAILED/TIMEOUT 任务允许重试，当前状态为 {origin.status}")
    plan = db.get(TestPlan, origin.plan_id)
    env = db.get(Environment, plan.environment_id)
    if origin.attempt > plan.max_retries:
        raise HTTPException(status_code=400, detail=f"已达到最大重试次数限制 ({plan.max_retries})")

    task = task_manager.submit_plan(
        plan=plan,
        env=env,
        triggered_by=user.username,
        run_mode="retry",
        parent_task_id=origin.id,
        attempt=origin.attempt + 1,
        snapshot_suite_key=origin.snapshot_suite_key,
        snapshot_marker=origin.snapshot_marker,
        snapshot_base_url=origin.snapshot_base_url,
        retry_last_failed=True,
    )
    write_audit(db, user.username, "RETRY_TASK", f"task:{task.id}", f"parent={origin.id} attempt={task.attempt}")
    return task


@app.post("/api/tasks/{task_id}/rerun", response_model=TaskOut)
def rerun_task(task_id: int, user: User = Depends(require_writer), db: Session = Depends(get_db)):
    """重新运行 (Rerun)：基于当前测试计划最新配置开启全新独立执行，attempt 重置为 1。"""
    origin = db.get(TaskRun, task_id)
    if not origin:
        raise HTTPException(status_code=404, detail="原任务不存在")
    plan = db.get(TestPlan, origin.plan_id)
    env = db.get(Environment, plan.environment_id)
    task = task_manager.submit_plan(
        plan=plan,
        env=env,
        triggered_by=user.username,
        run_mode="rerun",
        parent_task_id=None,
        attempt=1,
        retry_last_failed=False,
    )
    write_audit(db, user.username, "RERUN_PLAN", f"task:{task.id}", f"from_task={origin.id} latest_plan={plan.id}")
    return task


@app.get("/api/audit-logs", response_model=list[AuditLogOut])
def list_audit_logs(_: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(AuditLog).order_by(AuditLog.id.desc()).limit(50).all()
