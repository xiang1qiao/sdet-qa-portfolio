from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

WORKSPACE_ROOT = Path(__file__).resolve().parents[3]
PLATFORM_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class SuiteSpec:
    suite_key: str
    name: str
    description: str
    workdir: Path
    target_path: str
    default_markers: str = ""


# 严格白名单测试套件注册表：平台绝不允许用户上传或执行任意 Python / Shell 代码
REGISTERED_SUITES: dict[str, SuiteSpec] = {
    "p1_ruoyi_smoke": SuiteSpec(
        suite_key="p1_ruoyi_smoke",
        name="项目一：RuoYi RBAC 冒烟套件",
        description="执行项目一核心登录、用户 CRUD 与越权拦截冒烟用例",
        workdir=WORKSPACE_ROOT / "project1-ruoyi-qa",
        target_path="tests/api",
        default_markers="smoke",
    ),
    "p1_ruoyi_full": SuiteSpec(
        suite_key="p1_ruoyi_full",
        name="项目一：RuoYi RBAC 全量回归",
        description="执行项目一全部接口自动化与数据库一致性用例",
        workdir=WORKSPACE_ROOT / "project1-ruoyi-qa",
        target_path="tests/api",
    ),
    "p2_mall_api": SuiteSpec(
        suite_key="p2_mall_api",
        name="项目二：电商全链路 API 回归",
        description="执行项目二购物车、下单、状态机、幂等与并发防超卖用例",
        workdir=WORKSPACE_ROOT / "project2-mall-qa",
        target_path="tests/api",
    ),
    "p2_mall_ui": SuiteSpec(
        suite_key="p2_mall_ui",
        name="项目二：电商核心 UI 回归 (Playwright)",
        description="执行项目二 Playwright POM 核心端到端与混合流程用例",
        workdir=WORKSPACE_ROOT / "project2-mall-qa",
        target_path="tests/ui",
    ),
    "ai_rag_agent_eval": SuiteSpec(
        suite_key="ai_rag_agent_eval",
        name="AI 应用质量评测套件 (离线 RAG + Agent)",
        description="验证检索 Recall@k、回答忠实度/拒答、工具参数 Schema 与 Prompt 注入防护",
        workdir=PLATFORM_ROOT,
        target_path="ai_eval_suite/test_rag_agent_eval.py",
    ),
    "p4_agent_eval": SuiteSpec(
        suite_key="p4_agent_eval",
        name="项目四：GitHub 开源 AI Agent 全链路与红队评测",
        description="针对开源 JoshuaC215/agent-service-toolkit 的 5 层接口/SSE/工具/故障注入/安全评测",
        workdir=WORKSPACE_ROOT / "project4-agent-eval",
        target_path="tests",
    ),
}


DATABASE_URL = os.getenv("PLATFORM_DB_URL", f"sqlite:///{(PLATFORM_ROOT / 'platform.db').as_posix()}")
JWT_SECRET = os.getenv("PLATFORM_JWT_SECRET", "test-platform-jwt-secret-key-2026-secure")
JWT_ALGORITHM = "HS256"
TOKEN_EXPIRE_SECONDS = 86400
MAX_TASK_TIMEOUT_SECONDS = int(os.getenv("PLATFORM_MAX_TIMEOUT", "300"))
MAX_CONCURRENT_WORKERS = int(os.getenv("PLATFORM_MAX_WORKERS", "3"))
RUNS_DIR = PLATFORM_ROOT / "runs"
RUNS_DIR.mkdir(parents=True, exist_ok=True)
