from __future__ import annotations

import json
from pathlib import Path

import pytest

from clients.agent_client import AgentServiceClient, MockLLMInspector
from config.settings import agent_settings

DATASET_FILE = Path(__file__).resolve().parent / "datasets" / "eval_dataset.json"


@pytest.fixture(scope="session")
def eval_dataset() -> dict:
    return json.loads(DATASET_FILE.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def agent_client() -> AgentServiceClient:
    return AgentServiceClient(
        base_url=agent_settings.agent_base_url,
        auth_secret=agent_settings.auth_secret,
        timeout=agent_settings.timeout,
    )


@pytest.fixture(scope="function")
def anon_agent_client() -> AgentServiceClient:
    return AgentServiceClient(
        base_url=agent_settings.agent_base_url,
        auth_secret=None,
        timeout=agent_settings.timeout,
    )


@pytest.fixture(scope="function")
def mock_llm() -> MockLLMInspector:
    inspector = MockLLMInspector(agent_settings.mock_llm_url)
    inspector.reset()
    return inspector
