from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / "config" / ".env", override=False)


@dataclass(frozen=True)
class AgentEvalSettings:
    agent_base_url: str = os.getenv("AGENT_BASE_URL", "http://127.0.0.1:8084").rstrip("/")
    auth_secret: str = os.getenv("AGENT_AUTH_SECRET", "agent-qa-bearer-secret-2026")
    mock_llm_url: str = os.getenv("MOCK_LLM_URL", "http://127.0.0.1:8085").rstrip("/")
    default_model: str = os.getenv("AGENT_MODEL", "openai-compatible")
    timeout: float = float(os.getenv("AGENT_TIMEOUT", "25"))


agent_settings = AgentEvalSettings()
