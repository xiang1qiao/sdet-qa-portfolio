from __future__ import annotations

import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException

from app.config import MAX_CONCURRENT_WORKERS
from app.database import SessionLocal
from app.models import Environment, TaskRun, TestPlan
from app.runner import run_pytest_suite
from app.security import validate_marker_expr, validate_suite_key


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TaskManager:
    """异步任务调度中心：维护线程池、同计划互斥锁、取消句柄、retry/rerun 区分与僵尸任务恢复。"""

    def __init__(self, max_workers: int = MAX_CONCURRENT_WORKERS) -> None:
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="qa-worker")
        self._lock = threading.Lock()
        self._active_plans: set[int] = set()
        self._processes: dict[int, subprocess.Popen] = {}
        self._cancelled_tasks: set[int] = set()

    def recover_orphaned_tasks(self) -> int:
        """平台启动时扫描上次异常宕机遗留的 PENDING/RUNNING 僵尸任务，标记 FAILED 避免永久卡死。"""
        db = SessionLocal()
        try:
            orphans = db.query(TaskRun).filter(TaskRun.status.in_(["PENDING", "RUNNING"])).all()
            for task in orphans:
                task.status = "FAILED"
                task.error_message = "Worker 意外重启，任务状态已由自愈机制回收"
                task.finished_at = _utcnow()
            db.commit()
            return len(orphans)
        finally:
            db.close()

    def submit_plan(
        self,
        *,
        plan: TestPlan,
        env: Environment,
        triggered_by: str,
        run_mode: str = "normal",
        parent_task_id: Optional[int] = None,
        attempt: int = 1,
        snapshot_suite_key: Optional[str] = None,
        snapshot_marker: Optional[str] = None,
        snapshot_base_url: Optional[str] = None,
        retry_last_failed: bool = False,
    ) -> TaskRun:
        suite_key = snapshot_suite_key or plan.suite_key
        marker_expr = validate_marker_expr(snapshot_marker if snapshot_marker is not None else plan.marker_expr)
        validate_suite_key(suite_key)

        with self._lock:
            if plan.id in self._active_plans:
                raise HTTPException(status_code=409, detail=f"测试计划 [{plan.name}] 正在执行中，请勿重复并发触发")
            self._active_plans.add(plan.id)

        db = SessionLocal()
        try:
            task = TaskRun(
                plan_id=plan.id,
                parent_task_id=parent_task_id,
                run_mode=run_mode,
                attempt=attempt,
                status="PENDING",
                triggered_by=triggered_by,
                snapshot_suite_key=suite_key,
                snapshot_marker=marker_expr,
                snapshot_base_url=snapshot_base_url or env.base_url,
            )
            db.add(task)
            db.commit()
            db.refresh(task)
            task_id = task.id
        except Exception:
            with self._lock:
                self._active_plans.discard(plan.id)
            raise
        finally:
            db.close()

        self._executor.submit(
            self._execute_task,
            task_id,
            plan.id,
            plan.timeout_seconds,
            retry_last_failed,
        )
        return task

    def _execute_task(self, task_id: int, plan_id: int, timeout_seconds: int, retry_last_failed: bool) -> None:
        db = SessionLocal()
        try:
            task = db.get(TaskRun, task_id)
            if not task:
                return
            if task_id in self._cancelled_tasks:
                task.status = "CANCELLED"
                task.error_message = "任务在排队阶段被取消"
                task.finished_at = _utcnow()
                db.commit()
                return

            task.status = "RUNNING"
            task.started_at = _utcnow()
            db.commit()

            spec = validate_suite_key(task.snapshot_suite_key)

            def _register_proc(proc: subprocess.Popen) -> None:
                with self._lock:
                    self._processes[task_id] = proc

            result = run_pytest_suite(
                task_id=task_id,
                spec=spec,
                marker_expr=task.snapshot_marker,
                base_url=task.snapshot_base_url,
                timeout_seconds=timeout_seconds,
                retry_last_failed=retry_last_failed,
                on_process_started=_register_proc,
                is_cancel_requested=lambda: task_id in self._cancelled_tasks,
            )

            task.status = result.status
            task.total_cases = result.total_cases
            task.passed_cases = result.passed_cases
            task.failed_cases = result.failed_cases
            task.error_message = result.error_message
            task.log_path = result.log_path
            task.report_path = result.report_path
            task.finished_at = _utcnow()
            db.commit()
        except Exception as exc:
            task = db.get(TaskRun, task_id)
            if task:
                task.status = "FAILED"
                task.error_message = f"执行器异常: {exc}"
                task.finished_at = _utcnow()
                db.commit()
        finally:
            with self._lock:
                self._processes.pop(task_id, None)
                self._cancelled_tasks.discard(task_id)
                self._active_plans.discard(plan_id)
            db.close()

    def cancel_task(self, task_id: int) -> bool:
        with self._lock:
            self._cancelled_tasks.add(task_id)
            proc = self._processes.get(task_id)
            if proc and proc.poll() is None:
                proc.terminate()
                return True
        return False


task_manager = TaskManager()
