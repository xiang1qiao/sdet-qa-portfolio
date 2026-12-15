from __future__ import annotations

import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from app.config import RUNS_DIR, SuiteSpec


@dataclass
class RunResult:
    status: str  # SUCCESS / FAILED / TIMEOUT / CANCELLED
    total_cases: int = 0
    passed_cases: int = 0
    failed_cases: int = 0
    error_message: str = ""
    log_path: str = ""
    report_path: str = ""


def _parse_junit_xml(xml_path: Path) -> tuple[int, int, int]:
    if not xml_path.exists():
        return 0, 0, 0
    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()
        suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
        total = sum(int(s.attrib.get("tests", 0)) for s in suites)
        failures = sum(int(s.attrib.get("failures", 0)) for s in suites)
        errors = sum(int(s.attrib.get("errors", 0)) for s in suites)
        skipped = sum(int(s.attrib.get("skipped", 0)) for s in suites)
        failed = failures + errors
        passed = max(total - failed - skipped, 0)
        return total, passed, failed
    except Exception:
        return 0, 0, 0


def run_pytest_suite(
    *,
    task_id: int,
    spec: SuiteSpec,
    marker_expr: str,
    base_url: str,
    timeout_seconds: int,
    retry_last_failed: bool = False,
    on_process_started: Optional[Callable[[subprocess.Popen], None]] = None,
    is_cancel_requested: Optional[Callable[[], bool]] = None,
) -> RunResult:
    """受控 Pytest 执行器：强制列表传参禁 shell=True、超时强杀、支持取消、落盘日志与 JUnit 报告。"""
    run_dir = RUNS_DIR / f"task_{task_id}"
    run_dir.mkdir(parents=True, exist_ok=True)
    log_file = run_dir / "execution.log"
    junit_file = run_dir / "junit.xml"
    allure_dir = run_dir / "allure-results"

    cmd: list[str] = [
        sys.executable,
        "-m",
        "pytest",
        spec.target_path,
        "-v",
        f"--junitxml={junit_file}",
        f"--alluredir={allure_dir}",
    ]
    effective_marker = marker_expr.strip() or spec.default_markers.strip()
    if effective_marker:
        cmd.extend(["-m", effective_marker])
    if retry_last_failed:
        cmd.append("--lf")

    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    if base_url:
        env["RUOYI_BASE_URL"] = base_url
        env["MALL_BASE_URL"] = base_url

    with open(log_file, "w", encoding="utf-8") as lf:
        lf.write(f"[RUNNER] workdir={spec.workdir}\n")
        lf.write(f"[RUNNER] cmd={' '.join(cmd)}\n")
        lf.write(f"[RUNNER] target_base_url={base_url}\n")
        lf.flush()

        proc = subprocess.Popen(
            cmd,
            cwd=str(spec.workdir),
            stdout=lf,
            stderr=subprocess.STDOUT,
            env=env,
            shell=False,  # 严禁 shell=True，杜绝命令注入
        )
        if on_process_started:
            on_process_started(proc)

        try:
            exit_code = proc.wait(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            lf.write(f"\n[RUNNER] TIMEOUT after {timeout_seconds}s -> process terminated.\n")
            return RunResult(
                status="TIMEOUT",
                error_message=f"执行超过超时阈值 {timeout_seconds}s，已强制终止进程",
                log_path=str(log_file),
                report_path=str(junit_file),
            )

    if is_cancel_requested and is_cancel_requested():
        return RunResult(
            status="CANCELLED",
            error_message="任务被用户手动取消",
            log_path=str(log_file),
            report_path=str(junit_file),
        )

    total, passed, failed = _parse_junit_xml(junit_file)
    if exit_code == 0:
        status = "SUCCESS"
        err_msg = ""
    else:
        status = "FAILED"
        err_msg = f"Pytest 退出码 {exit_code}（失败 {failed} 条）"

    return RunResult(
        status=status,
        total_cases=total,
        passed_cases=passed,
        failed_cases=failed,
        error_message=err_msg,
        log_path=str(log_file),
        report_path=str(junit_file),
    )
