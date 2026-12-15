from __future__ import annotations

import statistics
import sys
import time
import uuid
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from clients.agent_client import AgentServiceClient  # noqa: E402


def main() -> None:
    # 1. Measure real SSE TTFT across 10 runs on live open-source agent-service-toolkit
    client = AgentServiceClient("http://127.0.0.1:8084", auth_secret="agent-qa-bearer-secret-2026")
    ttfts: list[float] = []
    for i in range(10):
        res = client.stream(
            f"TTFT 采样测试第 {i + 1} 轮：请验证流式输出首字响应时间",
            agent_id="chatbot",
            thread_id=f"ttft-{uuid.uuid4().hex[:6]}",
        )
        assert res.saw_done and res.ttft_ms is not None
        ttfts.append(res.ttft_ms)

    ttfts.sort()
    p50 = statistics.median(ttfts)
    p95 = ttfts[min(len(ttfts) - 1, int(len(ttfts) * 0.95))]
    avg = statistics.mean(ttfts)
    print(f"TTFT_SAMPLES={ttfts}")
    print(f"TTFT_P50={p50:.2f}ms | TTFT_P95={p95:.2f}ms | TTFT_AVG={avg:.2f}ms")

    # 2. End-to-end verification: trigger p4_agent_eval from QA-Hub (:8083)
    tok = requests.post(
        "http://127.0.0.1:8083/api/auth/login",
        json={"username": "admin", "password": "Admin@123"},
        timeout=5,
    ).json()["token"]
    hdr = {"Authorization": f"Bearer {tok}"}
    plans = requests.get("http://127.0.0.1:8083/api/plans", headers=hdr, timeout=5).json()
    p4_plan = next(p for p in plans if p["suite_key"] == "p4_agent_eval")
    run_resp = requests.post(
        f"http://127.0.0.1:8083/api/plans/{p4_plan['id']}/run",
        headers=hdr,
        timeout=5,
    ).json()
    task_id = run_resp["id"]
    for _ in range(60):
        st = requests.get(f"http://127.0.0.1:8083/api/tasks/{task_id}", headers=hdr, timeout=5).json()
        if st["status"] in ("SUCCESS", "FAILED", "TIMEOUT", "CANCELLED"):
            print(f"QAHUB_P4_RESULT=task#{st['id']} status={st['status']} passed={st['passed_cases']}/{st['total_cases']}")
            assert st["status"] == "SUCCESS" and st["passed_cases"] == 24
            break
        time.sleep(0.5)


if __name__ == "__main__":
    main()
